"""Phase 1 data cleaning pipeline for Zippto Night Owl Analytics.

Read-only on ``data/raw``.  Writes only derived artefacts to
``data/processed`` and ``reports``.

Run from the project root:

    python src/data_cleaning.py
"""
from __future__ import annotations

import hashlib
import json
import logging
from datetime import date, datetime
from pathlib import Path

import numpy as np
import pandas as pd

try:  # running as ``python src/data_cleaning.py``
    from validation import (
        all_passed,
        validate_city_and_keys,
        validate_duplicate_removal,
        validate_experiment,
        validate_outputs,
        validate_raw_untouched,
        validate_refund_linkage,
        validate_rider_cost_hours,
        validate_store_night_cost,
        validate_timestamp_conversion,
        validation_summary,
    )
except ImportError:  # running as ``python -m src.data_cleaning``
    from src.validation import (
        all_passed,
        validate_city_and_keys,
        validate_duplicate_removal,
        validate_experiment,
        validate_outputs,
        validate_raw_untouched,
        validate_refund_linkage,
        validate_rider_cost_hours,
        validate_store_night_cost,
        validate_timestamp_conversion,
        validation_summary,
    )

PROJECT_ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = PROJECT_ROOT / "data" / "raw"
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
REPORTS_DIR = PROJECT_ROOT / "reports"

LAUNCH_DATE = pd.Timestamp("2026-09-28 00:00:00")
NIGHT_END_HOUR = 4  # night = 00:00 <= hour < 04:00 IST
CITY_ALIASES = {
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "blr": "Bengaluru",
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "gurugram": "Gurugram",
    "gurgaon": "Gurugram",
    "hyderabad": "Hyderabad",
    "hyd": "Hyderabad",
}
CANONICAL_CITIES = ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]

LOGGER = logging.getLogger("zippto.cleaning")


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------
def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def rel(path: Path) -> str:
    return path.relative_to(PROJECT_ROOT).as_posix()


def read_raw_csv(name: str) -> pd.DataFrame:
    return pd.read_csv(RAW_DIR / name, dtype=str)


def normalize_city(series: pd.Series) -> pd.Series:
    return series.fillna("").astype(str).str.strip().str.lower().map(CITY_ALIASES)


def parse_bool(series: pd.Series) -> pd.Series:
    mapped = series.astype(str).str.strip().str.lower().map({"true": True, "false": False})
    if mapped.isna().any():
        raise ValueError(f"unexpected boolean values: {sorted(series[mapped.isna()].unique())}")
    return mapped.astype(bool)


def parse_orders_timestamps(frame: pd.DataFrame) -> pd.Series:
    """app values are IST; legacy_pos values are UTC (Z) -> Asia/Kolkata."""
    result = pd.Series(pd.NaT, index=frame.index, dtype="datetime64[ns]")
    source = frame["source_system"].astype(str)
    app = source.eq("app")
    legacy = source.eq("legacy_pos")
    unknown = ~(app | legacy)
    if unknown.any():
        raise ValueError(f"unknown source_system values: {sorted(source[unknown].unique())}")

    result.loc[app] = pd.to_datetime(
        frame.loc[app, "created_at"], format="%Y-%m-%d %H:%M:%S", errors="coerce"
    )
    legacy_utc = pd.to_datetime(
        frame.loc[legacy, "created_at"], format="%Y-%m-%dT%H:%M:%SZ", utc=True, errors="coerce"
    )
    result.loc[legacy] = legacy_utc.dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
    return result


def add_time_fields(frame: pd.DataFrame) -> pd.DataFrame:
    frame = frame.copy()
    frame["date_ist"] = frame["ts_ist"].dt.strftime("%Y-%m-%d")
    frame["hour_ist"] = frame["ts_ist"].dt.hour.astype(int)
    frame["is_night"] = frame["hour_ist"] < NIGHT_END_HOUR
    frame["is_post_launch"] = frame["ts_ist"] >= LAUNCH_DATE
    monday = frame["ts_ist"] - pd.to_timedelta(frame["ts_ist"].dt.dayofweek, unit="D")
    frame["week_start"] = monday.dt.strftime("%Y-%m-%d")
    return frame


def format_ts(series: pd.Series) -> pd.Series:
    return series.dt.strftime("%Y-%m-%d %H:%M:%S")


def on_time_series(frame: pd.DataFrame) -> pd.Series:
    result = pd.Series([None] * len(frame), index=frame.index, dtype=object)
    mask = frame["delivered_minutes"].notna() & frame["promised_minutes"].notna()
    result.loc[mask] = (
        frame.loc[mask, "delivered_minutes"] <= frame.loc[mask, "promised_minutes"]
    ).astype(bool)
    return result


def log_operation(operations, operation, dataset, before, after, details=None):
    entry = {
        "step": len(operations) + 1,
        "operation": operation,
        "dataset": dataset,
        "rows_before": None if before is None else int(before),
        "rows_after": int(after),
        "rows_removed": 0 if before is None else int(before) - int(after),
        "details": details or {},
    }
    operations.append(entry)
    if before is None:
        LOGGER.info("%02d %-42s after=%d", entry["step"], operation, entry["rows_after"])
    else:
        LOGGER.info(
            "%02d %-42s before=%d after=%d removed=%d",
            entry["step"],
            operation,
            entry["rows_before"],
            entry["rows_after"],
            entry["rows_removed"],
        )
    return entry


def classify_duplicate_groups(raw: pd.DataFrame) -> dict:
    duplicated = raw[raw["order_id"].duplicated(keep=False)]
    counts: dict[str, int] = {}
    for _, group in duplicated.groupby("order_id", sort=False):
        differences = set()
        for column in ("city_raw", "created_at", "source_system"):
            if group[column].nunique(dropna=False) > 1:
                differences.add(column)
        if not differences:
            key = "exact_duplicate"
        elif differences == {"city_raw"}:
            key = "city_spelling_only"
        elif differences == {"created_at", "source_system"}:
            key = "cross_source_timestamp"
        elif differences == {"city_raw", "created_at", "source_system"}:
            key = "cross_source_and_city"
        else:
            key = "other:" + ",".join(sorted(differences))
        counts[key] = counts.get(key, 0) + 1
    return counts


def _json_default(value):
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        return float(value)
    if isinstance(value, (np.bool_,)):
        return bool(value)
    if isinstance(value, pd.Timestamp):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, set):
        return sorted(value)
    if value is pd.NA or value is pd.NaT:
        return None
    if isinstance(value, Path):
        return str(value)
    raise TypeError(f"not JSON serialisable: {type(value)!r}")


# ---------------------------------------------------------------------------
# pipeline
# ---------------------------------------------------------------------------
def run_pipeline() -> dict:
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)

    raw_files = sorted(p for p in RAW_DIR.iterdir() if p.is_file())
    before_hashes = {p.name: sha256_file(p) for p in raw_files}
    LOGGER.info("raw files hashed before run: %d", len(before_hashes))

    operations: list[dict] = []
    validations: list[dict] = []

    # ---- load ------------------------------------------------------------
    orders = read_raw_csv("orders.csv")
    customers = read_raw_csv("customers.csv")
    assignment = read_raw_csv("experiment_assignment.csv")
    stores = read_raw_csv("stores.csv")
    riders = read_raw_csv("riders.csv")
    cost_hours = pd.read_csv(RAW_DIR / "cost_rider_by_hour.csv")
    cost_sheet = json.loads((RAW_DIR / "cost_sheet.json").read_text(encoding="utf-8"))
    raw_columns = {
        "orders.csv": list(orders.columns),
        "customers.csv": list(customers.columns),
        "experiment_assignment.csv": list(assignment.columns),
        "stores.csv": list(stores.columns),
        "riders.csv": list(riders.columns),
        "cost_rider_by_hour.csv": list(cost_hours.columns),
    }
    log_operation(operations, "load_orders_raw", "orders", None, len(orders))

    # ---- normalise -------------------------------------------------------
    orders["city_raw"] = orders["city"]
    orders["city"] = normalize_city(orders["city"])
    orders["ts_ist"] = parse_orders_timestamps(orders)
    orders = add_time_fields(orders)

    log_operation(
        operations,
        "parse_timestamps_to_ist",
        "orders",
        len(orders),
        len(orders),
        {
            "app_rows_ist": int((orders["source_system"] == "app").sum()),
            "legacy_pos_rows_utc_converted": int((orders["source_system"] == "legacy_pos").sum()),
            "unparsed": int(orders["ts_ist"].isna().sum()),
            "ts_ist_min": orders["ts_ist"].min(),
            "ts_ist_max": orders["ts_ist"].max(),
        },
    )
    log_operation(
        operations,
        "normalize_city_spellings",
        "orders",
        len(orders),
        len(orders),
        {
            "raw_variants": int(orders["city_raw"].nunique()),
            "canonical_cities": int(orders["city"].nunique()),
            "counts": orders["city"].value_counts().sort_index().to_dict(),
        },
    )

    for column in ("gmv", "discount", "delivery_fee", "promised_minutes", "delivered_minutes"):
        orders[column] = pd.to_numeric(orders[column], errors="coerce")
    orders["is_test"] = parse_bool(orders["is_test"])
    log_operation(operations, "cast_numeric_and_boolean_types", "orders", len(orders), len(orders))

    stores["city"] = normalize_city(stores["city"])
    stores["night_enabled"] = parse_bool(stores["night_enabled"])
    riders["city"] = normalize_city(riders["city"])
    customers["city"] = normalize_city(customers["city"])

    orders = (
        orders.merge(
            stores[["store_id", "city"]].rename(columns={"city": "store_city"}),
            on="store_id",
            how="left",
        )
        .merge(
            riders[["rider_id", "city"]].rename(columns={"city": "rider_city"}),
            on="rider_id",
            how="left",
        )
        .merge(
            customers[["customer_id", "city"]].rename(columns={"city": "customer_city"}),
            on="customer_id",
            how="left",
        )
    )
    log_operation(
        operations,
        "join_dimensions",
        "orders",
        len(orders),
        len(orders),
        {
            "missing_store_city": int(orders["store_city"].isna().sum()),
            "missing_rider_city": int(orders["rider_city"].isna().sum()),
            "missing_customer_city": int(orders["customer_city"].isna().sum()),
            "missing_customer_city_is_test": int(
                orders.loc[orders["is_test"], "customer_city"].isna().sum()
            ),
        },
    )

    # ---- deduplicate -----------------------------------------------------
    group_types = classify_duplicate_groups(orders)
    deduplicated = orders.drop_duplicates(subset=["order_id"], keep="first").copy()
    log_operation(
        operations,
        "deduplicate_by_order_id",
        "orders",
        len(orders),
        len(deduplicated),
        {
            "unique_order_ids": int(deduplicated["order_id"].nunique()),
            "duplicate_groups_by_type": group_types,
            "order_ids_seen_in_two_sources": int(
                orders.groupby("order_id")["source_system"].nunique().gt(1).sum()
            ),
        },
    )

    # ---- split statuses --------------------------------------------------
    delivered_all = deduplicated[deduplicated["status"] == "DELIVERED"].copy()
    refunded_all = deduplicated[deduplicated["status"] == "REFUNDED"].copy()
    cancelled_all = deduplicated[deduplicated["status"] == "CANCELLED"].copy()
    log_operation(
        operations,
        "split_by_status",
        "orders",
        len(deduplicated),
        len(delivered_all) + len(refunded_all) + len(cancelled_all),
        {
            "DELIVERED": len(delivered_all),
            "REFUNDED": len(refunded_all),
            "CANCELLED": len(cancelled_all),
        },
    )

    # ---- test orders -----------------------------------------------------
    raw_test_rows = int(orders["is_test"].sum())
    unique_test_orders = int(deduplicated["is_test"].sum())

    delivered = delivered_all[~delivered_all["is_test"]].copy()
    log_operation(
        operations,
        "exclude_test_orders_delivered",
        "orders_delivered",
        len(delivered_all),
        len(delivered),
        {"test_rows_removed": int(delivered_all["is_test"].sum())},
    )
    cancelled = cancelled_all[~cancelled_all["is_test"]].copy()
    log_operation(
        operations,
        "exclude_test_orders_cancelled",
        "orders_cancelled",
        len(cancelled_all),
        len(cancelled),
        {"test_rows_removed": int(cancelled_all["is_test"].sum())},
    )
    refunds = refunded_all[~refunded_all["is_test"]].copy()
    log_operation(
        operations,
        "exclude_test_orders_refunded",
        "orders_refunded",
        len(refunded_all),
        len(refunds),
        {"test_rows_removed": int(refunded_all["is_test"].sum())},
    )

    # ---- refunds: link + attribute --------------------------------------
    refunds["base_order_id"] = refunds["order_id"].astype(str).str.replace(
        r"-R$", "", regex=True
    )
    original = delivered_all.drop_duplicates("order_id").set_index("order_id")
    original_fields = original[
        ["ts_ist", "date_ist", "hour_ist", "is_night", "is_post_launch", "city", "customer_id", "gmv"]
    ].rename(
        columns={
            "ts_ist": "orig_ts",
            "date_ist": "orig_date",
            "hour_ist": "orig_hour",
            "is_night": "orig_is_night",
            "is_post_launch": "orig_is_post_launch",
            "city": "original_city",
            "customer_id": "original_customer_id",
            "gmv": "original_gmv",
        }
    )
    refunds = refunds.rename(
        columns={
            "ts_ist": "refund_ts_ist",
            "date_ist": "refund_date_ist",
            "hour_ist": "refund_hour_ist",
            "is_night": "refund_is_night",
            "is_post_launch": "refund_is_post_launch",
        }
    )
    refunds = refunds.join(original_fields, on="base_order_id")
    refunds["ts_ist"] = refunds["orig_ts"]
    refunds["date_ist"] = refunds["orig_date"]
    refunds["hour_ist"] = refunds["orig_hour"]
    refunds["is_night"] = refunds["orig_is_night"]
    refunds["is_post_launch"] = refunds["orig_is_post_launch"]
    refunds["week_start"] = (
        refunds["ts_ist"] - pd.to_timedelta(refunds["ts_ist"].dt.dayofweek, unit="D")
    ).dt.strftime("%Y-%m-%d")
    refunds["refund_delay_hours"] = (
        refunds["refund_ts_ist"] - refunds["ts_ist"]
    ).dt.total_seconds() / 3600
    refunds["city_matches_original"] = refunds["city"].eq(refunds["original_city"])

    linked = int(refunds["base_order_id"].isin(original.index).sum())
    log_operation(
        operations,
        "link_refunds_to_original_delivered_orders",
        "orders_refunded",
        len(refunds),
        len(refunds),
        {"linked": linked, "unlinked": len(refunds) - linked},
    )
    log_operation(
        operations,
        "attribute_refunds_to_original_timestamp_and_date",
        "orders_refunded",
        len(refunds),
        len(refunds),
        {
            "attributed_rows": int(refunds["ts_ist"].notna().sum()),
            "refund_rows_after_launch_by_refund_ts": int(refunds["refund_is_post_launch"].sum()),
            "refund_rows_after_launch_by_original_ts": int(refunds["is_post_launch"].sum()),
        },
    )

    # ---- store-night fixed cost -----------------------------------------
    cost_per_store_night = float(cost_sheet["night_store_cost_per_store_per_night_inr"])
    night_stores = stores[stores["night_enabled"]].copy()
    max_date = deduplicated["ts_ist"].max().normalize()
    nights = pd.date_range(LAUNCH_DATE.normalize(), max_date, freq="D")
    night_strings = [d.strftime("%Y-%m-%d") for d in nights]
    store_nights_total = len(night_stores) * len(nights)
    total_pool = cost_per_store_night * store_nights_total

    post_launch_night = delivered[delivered["is_post_launch"] & delivered["is_night"]]
    delivered_night_counts = post_launch_night.groupby("store_id").size()
    non_test_universe = deduplicated[~deduplicated["is_test"]]
    universe_night_counts = non_test_universe[
        non_test_universe["is_post_launch"] & non_test_universe["is_night"]
    ].groupby("store_id").size()

    store_rows = []
    allocation_map = {}
    for store_id in night_stores["store_id"]:
        denominator = int(delivered_night_counts.get(store_id, 0))
        pool = cost_per_store_night * len(nights)
        allocation = pool / denominator if denominator else float("nan")
        allocation_map[store_id] = allocation
        store_counts = post_launch_night.loc[
            post_launch_night["store_id"] == store_id
        ].groupby("date_ist").size()
        empty_nights = sum(1 for night in night_strings if store_counts.get(night, 0) == 0)
        store_rows.append(
            {
                "store_id": store_id,
                "city": night_stores.loc[night_stores["store_id"] == store_id, "city"].iloc[0],
                "nights": len(nights),
                "fixed_cost_per_night_inr": cost_per_store_night,
                "total_fixed_cost_inr": pool,
                "night_orders_delivered": denominator,
                "night_orders_all_status": int(universe_night_counts.get(store_id, 0)),
                "allocation_per_delivered_night_order_inr": allocation,
                "empty_store_nights": int(empty_nights),
                "allocated_total_inr": pool,
            }
        )
    store_summary = pd.DataFrame(store_rows)

    delivered["night_store_cost_since_launch_inr"] = 0.0
    allocation_mask = (
        delivered["is_post_launch"]
        & delivered["is_night"]
        & delivered["store_id"].isin(set(night_stores["store_id"]))
    )
    delivered.loc[allocation_mask, "night_store_cost_since_launch_inr"] = delivered.loc[
        allocation_mask, "store_id"
    ].map(allocation_map)
    allocated_total = float(delivered["night_store_cost_since_launch_inr"].sum())

    log_operation(
        operations,
        "allocate_night_store_fixed_cost",
        "orders_delivered",
        len(delivered),
        len(delivered),
        {
            "night_enabled_stores": len(night_stores),
            "nights": len(nights),
            "store_nights": store_nights_total,
            "total_cost_pool_inr": total_pool,
            "night_orders_used_as_denominator": int(delivered_night_counts.reindex(night_stores["store_id"]).fillna(0).sum()),
            "empty_store_nights": int(store_summary["empty_store_nights"].sum()),
            "allocated_total_inr": allocated_total,
        },
    )

    # ---- experiment ------------------------------------------------------
    log_operation(
        operations,
        "set_experiment_denominator_to_all_assigned_users",
        "experiment_assignment",
        len(assignment),
        len(assignment),
        {
            "assigned_users": len(assignment),
            "groups": assignment["experiment_group"].value_counts().to_dict(),
            "assigned_at_values": sorted(assignment["assigned_at"].unique()),
        },
    )

    # ---- output frames ---------------------------------------------------
    delivered_out = pd.DataFrame(
        {
            "record_type": "delivered",
            "order_id": delivered["order_id"],
            "customer_id": delivered["customer_id"],
            "store_id": delivered["store_id"],
            "rider_id": delivered["rider_id"],
            "city": delivered["city"],
            "city_raw": delivered["city_raw"],
            "store_city": delivered["store_city"],
            "rider_city": delivered["rider_city"],
            "customer_city": delivered["customer_city"],
            "created_at_raw": delivered["created_at"],
            "source_system": delivered["source_system"],
            "status": delivered["status"],
            "gmv": delivered["gmv"].round(2),
            "discount": delivered["discount"].round(2),
            "delivery_fee": delivered["delivery_fee"].round(2),
            "promo_code": delivered["promo_code"],
            "promised_minutes": delivered["promised_minutes"],
            "delivered_minutes": delivered["delivered_minutes"].round(1),
            "is_test": delivered["is_test"],
            "on_time": on_time_series(delivered),
            "ts_ist": format_ts(delivered["ts_ist"]),
            "date_ist": delivered["date_ist"],
            "hour_ist": delivered["hour_ist"],
            "is_night": delivered["is_night"],
            "is_post_launch": delivered["is_post_launch"],
            "week_start": delivered["week_start"],
            "night_store_cost_since_launch_inr": delivered[
                "night_store_cost_since_launch_inr"
            ].round(6),
        }
    )

    refunds_out = pd.DataFrame(
        {
            "record_type": "refund",
            "order_id": refunds["order_id"],
            "base_order_id": refunds["base_order_id"],
            "customer_id": refunds["customer_id"],
            "store_id": refunds["store_id"],
            "rider_id": refunds["rider_id"],
            "city": refunds["city"],
            "city_raw": refunds["city_raw"],
            "original_city": refunds["original_city"],
            "city_matches_original": refunds["city_matches_original"],
            "store_city": refunds["store_city"],
            "rider_city": refunds["rider_city"],
            "customer_city": refunds["customer_city"],
            "created_at_raw": refunds["created_at"],
            "source_system": refunds["source_system"],
            "status": refunds["status"],
            "gmv": refunds["gmv"].round(2),
            "original_gmv": refunds["original_gmv"].round(2),
            "discount": refunds["discount"].round(2),
            "delivery_fee": refunds["delivery_fee"].round(2),
            "promo_code": refunds["promo_code"],
            "promised_minutes": refunds["promised_minutes"],
            "delivered_minutes": refunds["delivered_minutes"],
            "is_test": refunds["is_test"],
            "on_time": None,
            "ts_ist": format_ts(refunds["ts_ist"]),
            "date_ist": refunds["date_ist"],
            "hour_ist": refunds["hour_ist"],
            "is_night": refunds["is_night"],
            "is_post_launch": refunds["is_post_launch"],
            "week_start": refunds["week_start"],
            "refund_ts_ist": format_ts(refunds["refund_ts_ist"]),
            "refund_date_ist": refunds["refund_date_ist"],
            "refund_hour_ist": refunds["refund_hour_ist"],
            "refund_is_night": refunds["refund_is_night"],
            "refund_is_post_launch": refunds["refund_is_post_launch"],
            "refund_delay_hours": refunds["refund_delay_hours"].round(6),
        }
    )

    cancelled_out = pd.DataFrame(
        {
            "record_type": "cancelled",
            "order_id": cancelled["order_id"],
            "customer_id": cancelled["customer_id"],
            "store_id": cancelled["store_id"],
            "rider_id": cancelled["rider_id"],
            "city": cancelled["city"],
            "city_raw": cancelled["city_raw"],
            "store_city": cancelled["store_city"],
            "rider_city": cancelled["rider_city"],
            "customer_city": cancelled["customer_city"],
            "created_at_raw": cancelled["created_at"],
            "source_system": cancelled["source_system"],
            "status": cancelled["status"],
            "gmv": cancelled["gmv"].round(2),
            "discount": cancelled["discount"].round(2),
            "delivery_fee": cancelled["delivery_fee"].round(2),
            "promo_code": cancelled["promo_code"],
            "promised_minutes": cancelled["promised_minutes"],
            "delivered_minutes": cancelled["delivered_minutes"],
            "is_test": cancelled["is_test"],
            "on_time": None,
            "ts_ist": format_ts(cancelled["ts_ist"]),
            "date_ist": cancelled["date_ist"],
            "hour_ist": cancelled["hour_ist"],
            "is_night": cancelled["is_night"],
            "is_post_launch": cancelled["is_post_launch"],
            "week_start": cancelled["week_start"],
        }
    )

    delivered_out = delivered_out.sort_values(["ts_ist", "order_id"]).reset_index(drop=True)
    refunds_out = refunds_out.sort_values(["ts_ist", "order_id"]).reset_index(drop=True)
    cancelled_out = cancelled_out.sort_values(["ts_ist", "order_id"]).reset_index(drop=True)

    outputs = {
        "delivered": (PROCESSED_DIR / "orders_clean.csv", delivered_out),
        "refund": (PROCESSED_DIR / "refunds_clean.csv", refunds_out),
        "cancelled": (PROCESSED_DIR / "cancelled_clean.csv", cancelled_out),
    }
    output_records = []
    for key, (path, frame) in outputs.items():
        frame.to_csv(path, index=False, encoding="utf-8", lineterminator="\n")
        output_records.append(
            {
                "key": key,
                "path": rel(path),
                "rows": len(frame),
                "columns": list(frame.columns),
                "sha256": sha256_file(path),
            }
        )
    business_total = sum(len(frame) for _, frame in outputs.values())
    log_operation(
        operations,
        "write_processed_outputs",
        "processed_files",
        None,
        business_total,
        {key: len(frame) for key, (_, frame) in outputs.items()},
    )

    # ---- validations -----------------------------------------------------
    validate_timestamp_conversion(orders, orders, validations)
    validate_duplicate_removal(orders, deduplicated, group_types, validations)
    validate_refund_linkage(refunds, delivered_all, validations)
    validate_city_and_keys(deduplicated, stores, riders, customers, validations)
    validate_rider_cost_hours(cost_hours, validations)
    validate_store_night_cost(
        store_summary, allocated_total, total_pool, store_nights_total, validations
    )
    validate_experiment(assignment, customers, deduplicated, validations)

    after_hashes = {p.name: sha256_file(p) for p in raw_files}
    validate_raw_untouched(before_hashes, after_hashes, validations)

    expected_business_total = len(deduplicated) - int(deduplicated["is_test"].sum())
    validate_outputs(
        delivered_out, refunds_out, cancelled_out, expected_business_total, validations
    )

    # ---- data-quality document ------------------------------------------
    tabular_inputs = {
        "orders.csv": orders,
        "customers.csv": customers,
        "experiment_assignment.csv": assignment,
        "stores.csv": stores,
        "riders.csv": riders,
        "cost_rider_by_hour.csv": cost_hours,
    }
    inputs = []
    for path in raw_files:
        item = {
            "path": rel(path),
            "sha256": before_hashes[path.name],
            "size_bytes": path.stat().st_size,
        }
        frame = tabular_inputs.get(path.name)
        if frame is not None:
            item["rows"] = len(frame)
            item["columns"] = [str(c) for c in raw_columns[path.name]]
        inputs.append(item)

    summary = validation_summary(validations)
    dq = {
        "pipeline": {
            "name": "Zippto Night Owl - Phase 1 data cleaning",
            "version": "1.0.0",
            "entrypoint": "src/data_cleaning.py",
            "deterministic": True,
        },
        "definitions": {
            "night": "00:00 <= order timestamp < 04:00 IST",
            "timestamp_conversion": "legacy_pos UTC (Z) -> Asia/Kolkata; app timestamps are already IST",
            "city_canonical": CANONICAL_CITIES,
            "deduplication": "order_id after timestamp and city normalisation",
            "test_orders": (
                f"excluded from business metrics ({raw_test_rows} raw rows = "
                f"{unique_test_orders} unique orders after dedupe)"
            ),
            "refunds": "order_id ends with -R; attributed to the original delivered order timestamp and date",
            "analysis_period": "2026-09-28 00:00 IST onwards",
            "store_night_cost": (
                f"{cost_sheet['night_store_cost_per_store_per_night_inr']:.0f} INR per "
                "night-enabled store per night; allocated over the store's delivered night "
                "orders across the period, so empty nights are included in the numerator"
            ),
            "experiment_denominator": f"all assigned users ({len(assignment):,})",
        },
        "inputs": inputs,
        "operations": operations,
        "counts": {
            "orders_raw": len(orders),
            "orders_after_dedup": len(deduplicated),
            "duplicate_extra_rows_removed": len(orders) - len(deduplicated),
            "duplicate_groups_by_type": group_types,
            "order_ids_seen_in_two_sources": int(
                orders.groupby("order_id")["source_system"].nunique().gt(1).sum()
            ),
            "status_counts_raw": orders["status"].value_counts().to_dict(),
            "status_counts_after_dedup": deduplicated["status"].value_counts().to_dict(),
            "test_rows_raw": raw_test_rows,
            "test_unique_orders_after_dedup": unique_test_orders,
            "test_orders_excluded_from_business_metrics": unique_test_orders,
            "business_records": {
                "delivered": len(delivered_out),
                "refunded": len(refunds_out),
                "cancelled": len(cancelled_out),
                "total": business_total,
            },
        },
        "store_night_cost": {
            "night_enabled_stores": len(night_stores),
            "nights": len(nights),
            "first_night": night_strings[0],
            "last_night": night_strings[-1],
            "store_nights": store_nights_total,
            "cost_per_store_night_inr": cost_per_store_night,
            "total_cost_pool_inr": total_pool,
            "allocated_total_inr": allocated_total,
            "allocation_difference_inr": allocated_total - total_pool,
            "empty_store_nights": int(store_summary["empty_store_nights"].sum()),
            "store_nights_with_orders": store_nights_total
            - int(store_summary["empty_store_nights"].sum()),
            "per_store": store_summary.round(6).to_dict(orient="records"),
        },
        "experiment": {
            "assigned_users": len(assignment),
            "groups": assignment["experiment_group"].value_counts().to_dict(),
            "assigned_at": sorted(assignment["assigned_at"].unique()),
            "denominator_used": len(assignment),
        },
        "rider_cost_hours": cost_hours.assign(
            rider_cost_per_order=cost_hours["rider_cost_per_order"].astype(float)
        ).to_dict(orient="records"),
        "validations": validations,
        "validation_summary": summary,
        "outputs": output_records,
        "report_files": [
            "data/processed/data_quality_report.json",
            "reports/data_quality_report.md",
        ],
    }

    dq_path = PROCESSED_DIR / "data_quality_report.json"
    dq_path.write_text(
        json.dumps(dq, indent=2, default=_json_default, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (REPORTS_DIR / "data_quality_report.md").write_text(
        render_markdown(dq), encoding="utf-8"
    )

    LOGGER.info(
        "validations: %d/%d passed (%d failed)",
        summary["passed"],
        summary["total"],
        summary["failed"],
    )
    if not all_passed(validations):
        failed = [v["name"] for v in validations if not v["passed"]]
        LOGGER.error("failed validations: %s", failed)
        raise SystemExit(1)
    return dq


# ---------------------------------------------------------------------------
# markdown report
# ---------------------------------------------------------------------------
def render_markdown(dq: dict) -> str:
    lines: list[str] = []
    add = lines.append
    add("# Zippto Night Owl Analytics - Phase 1 Data Quality Report")
    add("")
    add(
        "Generated by `src/data_cleaning.py`. The pipeline is deterministic: there are no "
        "wall-clock fields, and outputs are sorted before writing."
    )
    add("")

    add("## Definitions applied")
    add("")
    for key, value in dq["definitions"].items():
        add(f"- **{key}**: {value}")
    add("")

    add("## Input files (read-only)")
    add("")
    add("| File | Rows | Columns | SHA256 |")
    add("|---|---:|---:|---|")
    for item in dq["inputs"]:
        rows = item.get("rows", "-")
        cols = len(item.get("columns", [])) if item.get("columns") else "-"
        add(f"| `{item['path']}` | {rows} | {cols} | `{item['sha256'][:16]}...` |")
    add("")

    add("## Cleaning operations (counts before / after)")
    add("")
    add("| # | Operation | Dataset | Before | After | Removed |")
    add("|---:|---|---|---:|---:|---:|")
    for op in dq["operations"]:
        before = "-" if op["rows_before"] is None else op["rows_before"]
        add(
            f"| {op['step']} | {op['operation']} | {op['dataset']} | {before} | "
            f"{op['rows_after']} | {op['rows_removed']} |"
        )
    add("")
    for op in dq["operations"]:
        if op["details"]:
            add(f"- **{op['operation']}**: `{json.dumps(op['details'], default=_json_default)}`")
    add("")

    counts = dq["counts"]
    add("## Key counts")
    add("")
    add(f"- Raw order rows: **{counts['orders_raw']}**")
    add(f"- Unique order IDs / rows after dedupe: **{counts['orders_after_dedup']}**")
    add(f"- Duplicate extra rows removed: **{counts['duplicate_extra_rows_removed']}**")
    add(f"- Order IDs recorded by both source systems: **{counts['order_ids_seen_in_two_sources']}**")
    add(f"- Test rows in raw data: **{counts['test_rows_raw']}**")
    add(f"- Unique test orders after dedupe (excluded from business metrics): **{counts['test_unique_orders_after_dedup']}**")
    add("")
    add("### Duplicate group types")
    add("")
    add("| Type | Groups |")
    add("|---|---:|")
    for key, value in counts["duplicate_groups_by_type"].items():
        add(f"| {key} | {value} |")
    add("")
    add("### Status counts")
    add("")
    add("| Status | Raw rows | Rows after dedupe |")
    add("|---|---:|---:|")
    for status in sorted(counts["status_counts_raw"]):
        add(
            f"| {status} | {counts['status_counts_raw'][status]} | "
            f"{counts['status_counts_after_dedup'].get(status, 0)} |"
        )
    add("")
    business = counts["business_records"]
    add("### Business datasets (test orders excluded)")
    add("")
    add("| Dataset | Rows |")
    add("|---|---:|")
    add(f"| Delivered (`orders_clean.csv`) | {business['delivered']} |")
    add(f"| Refunded (`refunds_clean.csv`) | {business['refunded']} |")
    add(f"| Cancelled (`cancelled_clean.csv`) | {business['cancelled']} |")
    add(f"| **Total** | **{business['total']}** |")
    add("")

    store_cost = dq["store_night_cost"]
    add("## Store-night fixed cost")
    add("")
    add(
        f"- Night-enabled stores: **{store_cost['night_enabled_stores']}**; nights: "
        f"**{store_cost['nights']}** ({store_cost['first_night']} to {store_cost['last_night']}); "
        f"store-nights: **{store_cost['store_nights']}**"
    )
    add(
        f"- Cost per store-night: **INR {store_cost['cost_per_store_night_inr']:.2f}**; "
        f"total pool: **INR {store_cost['total_cost_pool_inr']:.2f}**"
    )
    add(
        f"- Allocated to delivered night orders: **INR {store_cost['allocated_total_inr']:.2f}** "
        f"(difference {store_cost['allocation_difference_inr']:.6f})"
    )
    add(
        f"- Empty store-nights included in the numerator: **{store_cost['empty_store_nights']}** "
        f"of {store_cost['store_nights']} (store-nights with orders: {store_cost['store_nights_with_orders']})"
    )
    add("")
    add("| Store | City | Delivered night orders | Allocation / order (INR) | Empty nights |")
    add("|---|---|---:|---:|---:|")
    for row in store_cost["per_store"]:
        add(
            f"| {row['store_id']} | {row['city']} | {row['night_orders_delivered']} | "
            f"{row['allocation_per_delivered_night_order_inr']:.6f} | {row['empty_store_nights']} |"
        )
    add("")

    exp = dq["experiment"]
    add("## Experiment")
    add("")
    add(f"- Assigned users (denominator): **{exp['assigned_users']}**")
    for group, count in sorted(exp["groups"].items()):
        add(f"- {group}: **{count}**")
    add(f"- `assigned_at` values: {', '.join(exp['assigned_at'])}")
    add("")

    add("## Rider cost hours")
    add("")
    add("| Hour | Cost per order (INR) |")
    add("|---:|---:|")
    for row in dq["rider_cost_hours"]:
        add(f"| {int(row['hour'])} | {float(row['rider_cost_per_order']):.2f} |")
    add("")

    summary = dq["validation_summary"]
    add("## Validations")
    add("")
    add(
        f"**{summary['passed']}/{summary['total']} passed, {summary['failed']} failed.**"
    )
    add("")
    add("| Check | Result | Expected | Actual |")
    add("|---|---|---|---|")
    for item in dq["validations"]:
        result = "PASS" if item["passed"] else "**FAIL**"
        expected = json.dumps(item["expected"], default=_json_default)
        actual = json.dumps(item["actual"], default=_json_default)
        if len(expected) > 70:
            expected = expected[:67] + "..."
        if len(actual) > 70:
            actual = actual[:67] + "..."
        add(f"| {item['name']} | {result} | `{expected}` | `{actual}` |")
    add("")

    failed = [v for v in dq["validations"] if not v["passed"]]
    add("## Failed checks")
    add("")
    if failed:
        for item in failed:
            add(f"- **{item['name']}**: expected `{item['expected']}`, actual `{item['actual']}`")
    else:
        add("None.")
    add("")

    add("## Output files")
    add("")
    add("| File | Rows | Columns | SHA256 |")
    add("|---|---:|---:|---|")
    for item in dq["outputs"]:
        add(
            f"| `{item['path']}` | {item['rows']} | {len(item['columns'])} | "
            f"`{item['sha256'][:16]}...` |"
        )
    add("")
    add("Report files: `data/processed/data_quality_report.json`, `reports/data_quality_report.md`.")
    add("")
    return "\n".join(lines)


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(levelname)s | %(message)s",
    )
    dq = run_pipeline()
    summary = dq["validation_summary"]
    print()
    print("Pipeline complete")
    print(f"  duplicate rows removed : {dq['counts']['duplicate_extra_rows_removed']}")
    print(f"  delivered rows         : {dq['counts']['business_records']['delivered']}")
    print(f"  refund rows            : {dq['counts']['business_records']['refunded']}")
    print(f"  cancelled rows         : {dq['counts']['business_records']['cancelled']}")
    print(f"  validations            : {summary['passed']}/{summary['total']} passed")
    print("  outputs                : data/processed/*.csv, data/processed/data_quality_report.json,")
    print("                           reports/data_quality_report.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
