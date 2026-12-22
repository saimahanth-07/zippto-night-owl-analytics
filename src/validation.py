"""Validation checks for the Zippto Night Owl cleaning pipeline.

The ``validate_*`` functions are pure checks: they receive dataframes and append
structured results to a list.  They never modify data.

Running ``python src/validation.py`` performs an independent post-run audit of
the artefacts written by ``src/data_cleaning.py``: it re-hashes the raw inputs
and the processed outputs, re-checks the output invariants and confirms that
every validation recorded in the data-quality report passed.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

IST = timezone(timedelta(hours=5, minutes=30))
CANONICAL_CITIES = {"Bengaluru", "Mumbai", "Gurugram", "Hyderabad"}
LAUNCH_DATE = pd.Timestamp("2026-09-28 00:00:00")


# ---------------------------------------------------------------------------
# result helpers
# ---------------------------------------------------------------------------
def _native(value):
    """Convert numpy / pandas values into JSON-friendly Python values."""
    if isinstance(value, dict):
        return {str(k): _native(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_native(v) for v in value]
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        return float(value)
    if isinstance(value, (np.bool_,)):
        return bool(value)
    if isinstance(value, pd.Timestamp):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, pd.Timedelta):
        return str(value)
    if value is pd.NaT:
        return None
    return value


def check(validations, name, passed, expected=None, actual=None, details=None):
    """Append one validation result and return the boolean outcome."""
    result = {
        "name": name,
        "passed": bool(passed),
        "expected": _native(expected),
        "actual": _native(actual),
        "details": _native(details or {}),
    }
    validations.append(result)
    return result["passed"]


def validation_summary(validations):
    total = len(validations)
    passed = sum(1 for v in validations if v["passed"])
    return {"total": total, "passed": passed, "failed": total - passed}


def all_passed(validations):
    return all(v["passed"] for v in validations)


# ---------------------------------------------------------------------------
# raw-input checks
# ---------------------------------------------------------------------------
def _legacy_to_ist(value: str) -> datetime:
    """Independently convert a legacy UTC string to IST (fixed +05:30)."""
    dt = datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    return dt.astimezone(IST).replace(tzinfo=None)


def validate_timestamp_conversion(raw, normalized, validations):
    """Validate app=IST, legacy_pos=UTC->IST and cross-source agreement."""
    source = raw["source_system"].astype(str)
    app_mask = source.eq("app")
    legacy_mask = source.eq("legacy_pos")

    check(
        validations,
        "timestamp_source_system_values",
        set(source.unique()) <= {"app", "legacy_pos"},
        ["app", "legacy_pos"],
        sorted(source.unique()),
    )
    check(
        validations,
        "timestamp_no_unparsed_values",
        int(normalized["ts_ist"].isna().sum()) == 0,
        0,
        int(normalized["ts_ist"].isna().sum()),
    )

    app_expected = pd.to_datetime(raw.loc[app_mask, "created_at"], format="%Y-%m-%d %H:%M:%S")
    app_mismatch = int((app_expected != normalized.loc[app_mask, "ts_ist"]).sum())
    check(
        validations,
        "app_timestamps_used_as_ist",
        app_mismatch == 0,
        0,
        app_mismatch,
        {"app_rows": int(app_mask.sum())},
    )

    legacy_expected = pd.Series(
        [_legacy_to_ist(v) for v in raw.loc[legacy_mask, "created_at"]],
        index=raw.index[legacy_mask],
    )
    legacy_mismatch = int(
        (pd.to_datetime(legacy_expected) != normalized.loc[legacy_mask, "ts_ist"]).sum()
    )
    check(
        validations,
        "legacy_pos_utc_converted_to_ist",
        legacy_mismatch == 0,
        0,
        legacy_mismatch,
        {"legacy_rows": int(legacy_mask.sum()), "conversion": "UTC -> Asia/Kolkata (+05:30)"},
    )

    sources_per_id = raw.groupby("order_id")["source_system"].nunique()
    cross_ids = sources_per_id[sources_per_id > 1].index
    cross_ts = (
        raw.loc[raw["order_id"].isin(cross_ids)]
        .assign(_ts=normalized["ts_ist"])
        .groupby("order_id")["_ts"]
        .nunique()
    )
    check(
        validations,
        "cross_source_duplicate_timestamps_match_after_conversion",
        int((cross_ts > 1).sum()) == 0,
        0,
        int((cross_ts > 1).sum()),
        {"cross_source_order_ids": int(len(cross_ts))},
    )

    min_ts = normalized["ts_ist"].min()
    max_ts = normalized["ts_ist"].max()
    plausible = (
        pd.notna(min_ts)
        and pd.notna(max_ts)
        and min_ts >= pd.Timestamp("2026-08-01")
        and max_ts <= pd.Timestamp("2026-12-01")
    )
    check(
        validations,
        "timestamp_range_plausible",
        bool(plausible),
        "2026-08-01 <= ts_ist <= 2026-12-01",
        {"min": min_ts, "max": max_ts},
    )


# ---------------------------------------------------------------------------
# duplicate checks
# ---------------------------------------------------------------------------
IDENTITY_COLUMNS = [
    "customer_id",
    "store_id",
    "rider_id",
    "status",
    "gmv",
    "discount",
    "delivery_fee",
    "promo_code",
    "promised_minutes",
    "delivered_minutes",
    "is_test",
    "ts_ist",
    "city",
]


def validate_duplicate_removal(raw, deduplicated, group_types, validations):
    raw_rows = len(raw)
    unique_ids = int(raw["order_id"].nunique())
    extra_rows = raw_rows - unique_ids
    removed = raw_rows - len(deduplicated)

    check(
        validations,
        "duplicate_removed_equals_extra_rows",
        removed == extra_rows,
        extra_rows,
        removed,
        {"raw_rows": raw_rows, "unique_order_ids": unique_ids},
    )
    check(
        validations,
        "duplicate_removed_approved_count_3702",
        removed == 3702,
        3702,
        removed,
    )
    check(
        validations,
        "deduplicated_has_no_duplicate_order_ids",
        int(deduplicated["order_id"].duplicated().sum()) == 0,
        0,
        int(deduplicated["order_id"].duplicated().sum()),
    )
    check(
        validations,
        "deduplicated_row_count_equals_unique_ids",
        len(deduplicated) == unique_ids,
        unique_ids,
        len(deduplicated),
    )

    duplicated = raw[raw["order_id"].duplicated(keep=False)]
    conflicting_groups = 0
    for _, group in duplicated.groupby("order_id", sort=False):
        if len(group.drop_duplicates(subset=IDENTITY_COLUMNS)) > 1:
            conflicting_groups += 1
    check(
        validations,
        "duplicate_groups_identical_after_normalization",
        conflicting_groups == 0,
        0,
        conflicting_groups,
        {"duplicate_groups": int(duplicated["order_id"].nunique())},
    )
    check(
        validations,
        "duplicate_group_types_sum_to_removed",
        sum(group_types.values()) == removed,
        removed,
        sum(group_types.values()),
        group_types,
    )


# ---------------------------------------------------------------------------
# refund checks
# ---------------------------------------------------------------------------
def validate_refund_linkage(refunds, delivered_orders, validations):
    delivered_ids = set(delivered_orders["order_id"])
    linked = refunds["base_order_id"].isin(delivered_ids)

    check(
        validations,
        "refund_order_ids_end_with_R",
        bool(refunds["order_id"].astype(str).str.endswith("-R").all()),
        True,
        bool(refunds["order_id"].astype(str).str.endswith("-R").all()),
    )
    check(
        validations,
        "refund_base_order_id_present",
        int(refunds["base_order_id"].isna().sum()) == 0,
        0,
        int(refunds["base_order_id"].isna().sum()),
    )
    check(
        validations,
        "refund_all_link_to_delivered_orders",
        int((~linked).sum()) == 0,
        0,
        int((~linked).sum()),
        {"refund_rows": len(refunds), "linked": int(linked.sum())},
    )
    check(
        validations,
        "refund_city_matches_original",
        int((refunds["city"] != refunds["original_city"]).sum()) == 0,
        0,
        int((refunds["city"] != refunds["original_city"]).sum()),
    )
    check(
        validations,
        "refund_customer_matches_original",
        int((refunds["customer_id"] != refunds["original_customer_id"]).sum()) == 0,
        0,
        int((refunds["customer_id"] != refunds["original_customer_id"]).sum()),
    )
    max_delay_error = float((refunds["refund_delay_hours"] - 6.0).abs().max())
    check(
        validations,
        "refund_timestamp_is_original_plus_6h",
        max_delay_error < 1e-9,
        6.0,
        round(6.0 + max_delay_error, 12),
    )
    check(
        validations,
        "refund_gmv_negative",
        bool((pd.to_numeric(refunds["gmv"], errors="coerce") < 0).all()),
        True,
        bool((pd.to_numeric(refunds["gmv"], errors="coerce") < 0).all()),
    )
    check(
        validations,
        "refund_rows_are_not_test_orders",
        int(refunds["is_test"].astype(str).str.lower().eq("true").sum()) == 0,
        0,
        int(refunds["is_test"].astype(str).str.lower().eq("true").sum()),
    )

    original = delivered_orders.drop_duplicates("order_id").set_index("order_id")
    attributed_ts = refunds["base_order_id"].map(original["ts_ist"])
    attributed_date = refunds["base_order_id"].map(original["date_ist"])
    check(
        validations,
        "refund_attributed_to_original_timestamp",
        bool((attributed_ts == refunds["ts_ist"]).all()),
        True,
        bool((attributed_ts == refunds["ts_ist"]).all()),
    )
    check(
        validations,
        "refund_attributed_to_original_date",
        bool((attributed_date == refunds["date_ist"]).all()),
        True,
        bool((attributed_date == refunds["date_ist"]).all()),
    )


# ---------------------------------------------------------------------------
# city / foreign-key checks
# ---------------------------------------------------------------------------
def validate_city_and_keys(orders, stores, riders, customers, validations):
    check(
        validations,
        "city_all_values_resolved",
        int(orders["city"].isna().sum()) == 0,
        0,
        int(orders["city"].isna().sum()),
    )
    check(
        validations,
        "city_exactly_four_canonical_values",
        set(orders["city"].dropna().unique()) == CANONICAL_CITIES,
        sorted(CANONICAL_CITIES),
        sorted(orders["city"].dropna().unique()),
    )
    for dimension, frame in (("stores", stores), ("riders", riders), ("customers", customers)):
        check(
            validations,
            f"city_{dimension}_canonical",
            set(frame["city"].dropna().unique()) <= CANONICAL_CITIES,
            sorted(CANONICAL_CITIES),
            sorted(frame["city"].dropna().unique()),
        )

    check(
        validations,
        "fk_store_ids_all_valid",
        int((~orders["store_id"].isin(stores["store_id"])).sum()) == 0,
        0,
        int((~orders["store_id"].isin(stores["store_id"])).sum()),
    )
    check(
        validations,
        "fk_rider_ids_all_valid",
        int((~orders["rider_id"].isin(riders["rider_id"])).sum()) == 0,
        0,
        int((~orders["rider_id"].isin(riders["rider_id"])).sum()),
    )

    is_test = orders["is_test"].astype(str).str.lower().eq("true")
    missing_non_test = int(
        (~orders.loc[~is_test, "customer_id"].isin(customers["customer_id"])).sum()
    )
    check(
        validations,
        "fk_customer_ids_valid_for_non_test",
        missing_non_test == 0,
        0,
        missing_non_test,
    )
    test_missing = ~orders.loc[is_test, "customer_id"].isin(customers["customer_id"])
    check(
        validations,
        "test_customer_ids_absent_from_customer_dimension",
        bool(test_missing.all()),
        True,
        {"test_rows": int(is_test.sum()), "missing": int(test_missing.sum())},
    )

    check(
        validations,
        "city_order_equals_store_city",
        int((orders["city"] != orders["store_city"]).sum()) == 0,
        0,
        int((orders["city"] != orders["store_city"]).sum()),
    )
    check(
        validations,
        "city_rider_equals_order_city",
        int((orders["city"] != orders["rider_city"]).sum()) == 0,
        0,
        int((orders["city"] != orders["rider_city"]).sum()),
    )
    non_test = orders.loc[~is_test]
    check(
        validations,
        "city_customer_equals_order_city",
        int((non_test["city"] != non_test["customer_city"]).sum()) == 0,
        0,
        int((non_test["city"] != non_test["customer_city"]).sum()),
    )


# ---------------------------------------------------------------------------
# cost / experiment checks
# ---------------------------------------------------------------------------
def validate_rider_cost_hours(cost_hours, validations):
    hours = sorted(pd.to_numeric(cost_hours["hour"], errors="coerce").dropna().astype(int).tolist())
    costs = pd.to_numeric(cost_hours["rider_cost_per_order"], errors="coerce")
    check(validations, "rider_cost_has_24_rows", len(cost_hours) == 24, 24, len(cost_hours))
    check(
        validations,
        "rider_cost_hours_complete_0_to_23",
        hours == list(range(24)),
        list(range(24)),
        hours,
    )
    check(
        validations,
        "rider_cost_no_duplicate_hours",
        int(cost_hours["hour"].duplicated().sum()) == 0,
        0,
        int(cost_hours["hour"].duplicated().sum()),
    )
    check(
        validations,
        "rider_cost_values_numeric_non_negative",
        bool(costs.notna().all()) and bool((costs >= 0).all()),
        "24 numeric, non-negative values",
        {"missing": int(costs.isna().sum()), "min": float(costs.min()), "max": float(costs.max())},
    )


def validate_store_night_cost(
    store_summary, allocated_total, total_pool, store_nights_total, validations
):
    nights = sorted(store_summary["nights"].unique().tolist())
    check(
        validations,
        "store_cost_16_night_enabled_stores",
        len(store_summary) == 16,
        16,
        len(store_summary),
    )
    check(
        validations,
        "store_cost_57_nights_per_store",
        nights == [57],
        [57],
        nights,
    )
    check(
        validations,
        "store_cost_912_store_nights",
        store_nights_total == 912,
        912,
        store_nights_total,
        {"night_enabled_stores": len(store_summary), "nights": nights},
    )
    check(
        validations,
        "store_cost_allocation_denominators_positive",
        bool((store_summary["night_orders_delivered"] > 0).all()),
        "all > 0",
        int((store_summary["night_orders_delivered"] <= 0).sum()),
    )
    per_store_ok = bool(
        np.allclose(
            store_summary["allocated_total_inr"].astype(float),
            2300.0 * 57,
            atol=1e-6,
        )
    )
    check(
        validations,
        "store_cost_each_store_allocates_full_pool",
        per_store_ok,
        float(2300.0 * 57),
        {
            "min": float(store_summary["allocated_total_inr"].min()),
            "max": float(store_summary["allocated_total_inr"].max()),
        },
    )
    check(
        validations,
        "store_cost_total_allocated_equals_pool",
        abs(float(allocated_total) - float(total_pool)) <= 0.1,
        float(total_pool),
        float(allocated_total),
        {"tolerance_inr": 0.1},
    )
    check(
        validations,
        "store_cost_empty_nights_included",
        bool((store_summary["empty_store_nights"] >= 0).all()),
        ">= 0",
        {
            "empty_store_nights": int(store_summary["empty_store_nights"].sum()),
            "store_nights": store_nights_total,
        },
    )


def validate_experiment(assignment, customers, orders, validations):
    groups = set(assignment["experiment_group"].dropna().unique())
    check(
        validations,
        "experiment_one_row_per_customer",
        bool(assignment["customer_id"].is_unique)
        and len(assignment) == len(customers),
        len(customers),
        len(assignment),
    )
    check(
        validations,
        "experiment_all_customers_assigned",
        set(assignment["customer_id"]) == set(customers["customer_id"]),
        len(customers),
        assignment["customer_id"].nunique(),
    )
    check(
        validations,
        "experiment_groups_valid",
        groups <= {"control", "free_delivery"} and groups == {"control", "free_delivery"},
        ["control", "free_delivery"],
        sorted(groups),
    )
    check(
        validations,
        "experiment_assigned_at_launch_date",
        bool((assignment["assigned_at"].astype(str) == "2026-09-28").all()),
        "2026-09-28",
        sorted(assignment["assigned_at"].astype(str).unique()),
    )
    check(
        validations,
        "experiment_denominator_all_assigned_users",
        len(assignment) == 42000,
        42000,
        len(assignment),
        assignment["experiment_group"].value_counts().to_dict(),
    )

    is_test = orders["is_test"].astype(str).str.lower().eq("true")
    post = orders[(orders["ts_ist"] >= LAUNCH_DATE) & (~is_test)]
    unassigned = int((~post["customer_id"].isin(assignment["customer_id"])).sum())
    check(
        validations,
        "experiment_post_launch_orders_all_assigned",
        unassigned == 0,
        0,
        unassigned,
        {"post_launch_non_test_order_rows": len(post)},
    )


# ---------------------------------------------------------------------------
# raw preservation / output checks
# ---------------------------------------------------------------------------
def validate_raw_untouched(before_hashes, after_hashes, validations):
    differing = sorted(k for k, v in before_hashes.items() if after_hashes.get(k) != v)
    check(
        validations,
        "raw_files_unchanged",
        not differing,
        "all raw file hashes unchanged",
        differing or "all unchanged",
        {"files_hashed": len(before_hashes)},
    )


REQUIRED_OUTPUT_COLUMNS = {
    "delivered": {
        "record_type",
        "order_id",
        "customer_id",
        "store_id",
        "rider_id",
        "city",
        "gmv",
        "status",
        "ts_ist",
        "date_ist",
        "hour_ist",
        "is_night",
        "is_post_launch",
        "on_time",
        "night_store_cost_since_launch_inr",
    },
    "refund": {
        "record_type",
        "order_id",
        "base_order_id",
        "customer_id",
        "city",
        "gmv",
        "status",
        "ts_ist",
        "date_ist",
        "is_night",
        "refund_ts_ist",
        "refund_delay_hours",
        "original_city",
    },
    "cancelled": {
        "record_type",
        "order_id",
        "customer_id",
        "city",
        "status",
        "ts_ist",
        "date_ist",
        "is_night",
    },
}


def validate_outputs(orders_clean, refunds_clean, cancelled_clean, expected_total, validations):
    outputs = {
        "delivered": (orders_clean, "DELIVERED"),
        "refund": (refunds_clean, "REFUNDED"),
        "cancelled": (cancelled_clean, "CANCELLED"),
    }
    for name, (frame, status) in outputs.items():
        missing = sorted(REQUIRED_OUTPUT_COLUMNS[name] - set(frame.columns))
        check(
            validations,
            f"output_{name}_required_columns",
            not missing,
            sorted(REQUIRED_OUTPUT_COLUMNS[name]),
            {"missing": missing},
        )
        check(
            validations,
            f"output_{name}_status_only_{status}",
            set(frame["status"].astype(str).unique()) == {status},
            status,
            sorted(frame["status"].astype(str).unique()),
        )
        check(
            validations,
            f"output_{name}_no_test_orders",
            int(frame["is_test"].astype(str).str.lower().eq("true").sum()) == 0,
            0,
            int(frame["is_test"].astype(str).str.lower().eq("true").sum()),
        )
        check(
            validations,
            f"output_{name}_no_duplicate_order_ids",
            int(frame["order_id"].duplicated().sum()) == 0,
            0,
            int(frame["order_id"].duplicated().sum()),
        )
        check(
            validations,
            f"output_{name}_timestamps_present",
            int(frame["ts_ist"].isna().sum()) == 0,
            0,
            int(frame["ts_ist"].isna().sum()),
        )
        check(
            validations,
            f"output_{name}_city_canonical",
            set(frame["city"].unique()) <= CANONICAL_CITIES,
            sorted(CANONICAL_CITIES),
            sorted(frame["city"].unique()),
        )

    ids = [set(frame["order_id"]) for frame, _ in outputs.values()]
    overlap = (ids[0] & ids[1]) | (ids[0] & ids[2]) | (ids[1] & ids[2])
    check(validations, "output_files_order_ids_disjoint", not overlap, 0, len(overlap))

    total = len(orders_clean) + len(refunds_clean) + len(cancelled_clean)
    check(validations, "output_total_rows_match", total == expected_total, expected_total, total)

    base_ids = set(refunds_clean["base_order_id"].dropna())
    check(
        validations,
        "output_refund_base_ids_in_delivered",
        base_ids <= set(orders_clean["order_id"]),
        "all refund base ids in delivered",
        len(base_ids - set(orders_clean["order_id"])),
    )


# ---------------------------------------------------------------------------
# independent post-run audit
# ---------------------------------------------------------------------------
def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _load_csv(path: Path):
    return pd.read_csv(path, dtype=str, keep_default_na=False)


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    dq_path = root / "data" / "processed" / "data_quality_report.json"
    if not dq_path.exists():
        print(f"FAIL: missing {dq_path}")
        return 1

    dq = json.loads(dq_path.read_text(encoding="utf-8"))
    failures = []

    recorded = dq.get("validations", [])
    failed_recorded = [v["name"] for v in recorded if not v["passed"]]
    if failed_recorded:
        failures.append(f"recorded validations failed: {failed_recorded}")

    # 1. raw inputs must still have the hashes captured at pipeline start
    raw_dir = root / "data" / "raw"
    for item in dq.get("inputs", []):
        path = root / item["path"]
        if not path.exists():
            failures.append(f"missing raw input {item['path']}")
        elif _sha256(path) != item["sha256"]:
            failures.append(f"raw input changed: {item['path']}")

    # 2. processed outputs must exist with the recorded hash and row count
    processed = {}
    for item in dq.get("outputs", []):
        path = root / item["path"]
        if not path.exists():
            failures.append(f"missing output {item['path']}")
            continue
        if _sha256(path) != item["sha256"]:
            failures.append(f"output hash mismatch: {item['path']}")
        frame = _load_csv(path)
        processed[item["key"]] = frame
        if len(frame) != item["rows"]:
            failures.append(
                f"output row count mismatch: {item['path']} {len(frame)} != {item['rows']}"
            )

    # 3. re-check the main invariants directly from the written CSVs
    required = {"delivered", "refund", "cancelled"}
    if required <= set(processed):
        orders = processed["delivered"]
        refunds = processed["refund"]
        cancelled = processed["cancelled"]

        if not orders["status"].eq("DELIVERED").all():
            failures.append("delivered file contains non-DELIVERED rows")
        if not refunds["status"].eq("REFUNDED").all():
            failures.append("refund file contains non-REFUNDED rows")
        if not cancelled["status"].eq("CANCELLED").all():
            failures.append("cancelled file contains non-CANCELLED rows")
        for name, frame in (("delivered", orders), ("refund", refunds), ("cancelled", cancelled)):
            if frame["order_id"].duplicated().any():
                failures.append(f"{name} file has duplicate order_ids")
            if frame["is_test"].astype(str).str.lower().eq("true").any():
                failures.append(f"{name} file still contains test orders")
            if not set(frame["city"].unique()) <= CANONICAL_CITIES:
                failures.append(f"{name} file has non-canonical city values")

        ids = [set(orders["order_id"]), set(refunds["order_id"]), set(cancelled["order_id"])]
        if (ids[0] & ids[1]) or (ids[0] & ids[2]) or (ids[1] & ids[2]):
            failures.append("output order_id sets overlap")

        if not set(refunds["base_order_id"]) <= set(orders["order_id"]):
            failures.append("refund base ids missing from delivered orders")

        merged = refunds.merge(
            orders[["order_id", "ts_ist", "date_ist", "city"]],
            left_on="base_order_id",
            right_on="order_id",
            suffixes=("", "_original"),
        )
        if len(merged) != len(refunds):
            failures.append("refund-to-original merge lost rows")
        if not merged["ts_ist"].eq(merged["ts_ist_original"]).all():
            failures.append("refund not attributed to original timestamp")
        if not merged["date_ist"].eq(merged["date_ist_original"]).all():
            failures.append("refund not attributed to original date")
        if not merged["city"].eq(merged["city_original"]).all():
            failures.append("refund city does not match original")

        delay = (
            pd.to_datetime(refunds["refund_ts_ist"]) - pd.to_datetime(refunds["ts_ist"])
        ).dt.total_seconds() / 3600
        if not np.allclose(delay.astype(float), 6.0):
            failures.append("refund delay is not exactly 6 hours")

        total = len(orders) + len(refunds) + len(cancelled)
        expected_total = dq.get("counts", {}).get("business_records", {}).get("total")
        if expected_total is not None and total != expected_total:
            failures.append(f"business record total {total} != {expected_total}")

        allocation = pd.to_numeric(
            orders["night_store_cost_since_launch_inr"], errors="coerce"
        )
        if allocation.isna().any() or (allocation < 0).any():
            failures.append("night store cost allocation missing or negative")
        elif abs(float(allocation.sum()) - 2300.0 * 912) > 0.1:
            failures.append(
                f"night store cost allocation sums to {allocation.sum():.6f}, "
                f"expected {2300.0 * 912:.2f}"
            )

    # 4. rider cost hour grid
    hours = []
    cost_path = root / "data" / "raw" / "cost_rider_by_hour.csv"
    if cost_path.exists():
        cost = pd.read_csv(cost_path)
        hours = sorted(cost["hour"].astype(int).tolist())
        if hours != list(range(24)):
            failures.append(f"rider cost hours incomplete: {hours}")

    print("Independent validation of processed artefacts")
    print("=" * 60)
    print(f"recorded validations : {len(recorded) - len(failed_recorded)}/{len(recorded)} passed")
    print(f"raw input hashes     : {'PASS' if not [f for f in failures if 'raw input' in f] else 'FAIL'}")
    print(f"output hashes/counts : {'PASS' if not [f for f in failures if 'output' in f] else 'FAIL'}")
    print(f"output invariants    : {'PASS' if not [f for f in failures if 'file' in f or 'refund' in f] else 'FAIL'}")
    print(f"rider cost hour grid : {'PASS' if hours == list(range(24)) else 'FAIL'}")
    if failures:
        print("\nFAILURES:")
        for failure in failures:
            print(f" - {failure}")
        print("\nRESULT: FAIL")
        return 1
    print("\nRESULT: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
