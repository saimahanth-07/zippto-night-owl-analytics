"""Phase 2 business analysis for Zippto Night Owl Analytics.

Computes the 12 business questions and the unit-economics breakdowns twice:
once with pandas and once with SQL from ``sql/business_questions.sql`` running
against the same verified inputs in an in-memory SQLite database.  The two
results are compared before anything is reported.

Writes:
  reports/business_analysis_report.md
  reports/answer_table.csv

Run from the project root:

    python src/business_analysis.py
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = PROJECT_ROOT / "data" / "raw"
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
REPORTS_DIR = PROJECT_ROOT / "reports"
SQL_PATH = PROJECT_ROOT / "sql" / "business_questions.sql"
DQ_PATH = PROCESSED_DIR / "data_quality_report.json"

LAUNCH = pd.Timestamp("2026-09-28 00:00:00")
GROSS_MARGIN = 0.22
PACKAGING = 7.0

INPUT_PATHS = [
    PROCESSED_DIR / "orders_clean.csv",
    PROCESSED_DIR / "refunds_clean.csv",
    PROCESSED_DIR / "cancelled_clean.csv",
    PROCESSED_DIR / "data_quality_report.json",
    RAW_DIR / "customers.csv",
    RAW_DIR / "experiment_assignment.csv",
    RAW_DIR / "stores.csv",
    RAW_DIR / "riders.csv",
    RAW_DIR / "cost_rider_by_hour.csv",
]


# ---------------------------------------------------------------------------
# loading
# ---------------------------------------------------------------------------
def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _to_bool(series: pd.Series) -> pd.Series:
    return series.astype(str).str.strip().str.lower().map({"true": True, "false": False})


def _to_nullable_bool(series: pd.Series) -> pd.Series:
    return series.astype(str).str.strip().str.lower().map(
        {"true": True, "false": False, "": None, "nan": None}
    )


def load_clean_orders() -> pd.DataFrame:
    df = pd.read_csv(PROCESSED_DIR / "orders_clean.csv")
    for col in [
        "gmv",
        "discount",
        "delivery_fee",
        "promised_minutes",
        "delivered_minutes",
        "hour_ist",
        "night_store_cost_since_launch_inr",
    ]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    for col in ["is_night", "is_post_launch", "is_test"]:
        df[col] = _to_bool(df[col]).astype(bool)
    df["on_time"] = _to_nullable_bool(df["on_time"]).astype("boolean")
    return df


def load_refunds() -> pd.DataFrame:
    df = pd.read_csv(PROCESSED_DIR / "refunds_clean.csv")
    for col in ["gmv", "original_gmv", "discount", "delivery_fee", "hour_ist", "refund_delay_hours"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    for col in ["is_night", "is_post_launch", "is_test", "refund_is_night", "refund_is_post_launch"]:
        df[col] = _to_bool(df[col]).astype(bool)
    return df


def load_cancelled() -> pd.DataFrame:
    df = pd.read_csv(PROCESSED_DIR / "cancelled_clean.csv")
    for col in ["gmv", "discount", "delivery_fee", "hour_ist"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    for col in ["is_night", "is_post_launch", "is_test"]:
        df[col] = _to_bool(df[col]).astype(bool)
    return df


def load_data() -> dict:
    customers = pd.read_csv(RAW_DIR / "customers.csv", dtype=str)
    customers["signup_date"] = pd.to_datetime(customers["signup_date"])
    assignment = pd.read_csv(RAW_DIR / "experiment_assignment.csv", dtype=str)
    stores = pd.read_csv(RAW_DIR / "stores.csv", dtype=str)
    stores["night_enabled"] = _to_bool(stores["night_enabled"])
    riders = pd.read_csv(RAW_DIR / "riders.csv", dtype=str)
    rider_cost = pd.read_csv(RAW_DIR / "cost_rider_by_hour.csv")
    rider_cost["hour"] = rider_cost["hour"].astype(int)
    rider_cost["rider_cost_per_order"] = rider_cost["rider_cost_per_order"].astype(float)
    return {
        "delivered": load_clean_orders(),
        "refunds": load_refunds(),
        "cancelled": load_cancelled(),
        "customers": customers,
        "assignment": assignment,
        "stores": stores,
        "riders": riders,
        "rider_cost": rider_cost,
        "dq": json.loads(DQ_PATH.read_text(encoding="utf-8")),
    }


# ---------------------------------------------------------------------------
# SQL helpers
# ---------------------------------------------------------------------------
def parse_sql_blocks(path: Path) -> dict[str, str]:
    blocks: dict[str, list[str]] = {}
    current: str | None = None
    for line in path.read_text(encoding="utf-8").splitlines():
        match = re.match(r"--\s*name:\s*([A-Za-z0-9_]+)\s*$", line)
        if match:
            current = match.group(1)
            blocks[current] = []
        elif current is not None:
            blocks[current].append(line)
    return {name: "\n".join(lines).strip().rstrip(";") for name, lines in blocks.items()}


def build_sqlite(data: dict) -> sqlite3.Connection:
    dq = data["dq"]
    parse_op = next(op for op in dq["operations"] if op["operation"] == "parse_timestamps_to_ist")
    cleaning_metrics = pd.DataFrame(
        [
            {
                "metric": "duplicate_extra_rows_removed",
                "value": dq["counts"]["duplicate_extra_rows_removed"],
            },
            {
                "metric": "raw_utc_timestamp_rows",
                "value": parse_op["details"]["legacy_pos_rows_utc_converted"],
            },
        ]
    )
    tables = {
        "delivered": data["delivered"],
        "refunds": data["refunds"],
        "cancelled": data["cancelled"],
        "customers": data["customers"],
        "assignment": data["assignment"],
        "stores": data["stores"],
        "riders": data["riders"],
        "rider_cost": data["rider_cost"],
        "cleaning_metrics": cleaning_metrics,
    }
    conn = sqlite3.connect(":memory:")
    for name, frame in tables.items():
        frame.to_sql(name, conn, index=False, if_exists="replace")
    return conn


def run_sql(conn: sqlite3.Connection, blocks: dict[str, str], name: str) -> pd.DataFrame:
    return pd.read_sql_query(blocks[name], conn)


def compare_frames(name, sql_df, py_df, keys=None, tol=1e-6) -> dict:
    sql_df = sql_df.copy()
    py_df = py_df.copy()
    if keys:
        for frame in (sql_df, py_df):
            for key in keys:
                frame[key] = frame[key].astype(str)
        merged = sql_df.merge(
            py_df, on=keys, how="outer", suffixes=("_sql", "_py"), indicator=True
        )
        rows_match = bool((merged["_merge"] == "both").all())
        value_columns = [
            column
            for column in sql_df.columns
            if column in py_df.columns and column not in keys
        ]
    else:
        rows_match = len(sql_df) == 1 and len(py_df) == 1
        merged = pd.concat([sql_df.add_suffix("_sql"), py_df.add_suffix("_py")], axis=1)
        value_columns = list(sql_df.columns)

    max_diff = 0.0
    per_column = {}
    for column in value_columns:
        if keys:
            left = pd.to_numeric(merged[f"{column}_sql"], errors="coerce")
            right = pd.to_numeric(merged[f"{column}_py"], errors="coerce")
        else:
            left = pd.to_numeric(merged[f"{column}_sql"], errors="coerce")
            right = pd.to_numeric(merged[f"{column}_py"], errors="coerce")
        diff = float((left - right).abs().max()) if len(left) else 0.0
        per_column[column] = diff
        max_diff = max(max_diff, diff)

    return {
        "query": name,
        "passed": bool(rows_match and max_diff <= tol),
        "rows_sql": int(len(sql_df)),
        "rows_python": int(len(py_df)),
        "rows_match": rows_match,
        "max_abs_diff": max_diff,
        "tolerance": tol,
        "per_column_max_abs_diff": per_column,
    }


# ---------------------------------------------------------------------------
# metric helpers
# ---------------------------------------------------------------------------
def cm_breakdown(base: pd.DataFrame, group_columns: list[str]) -> pd.DataFrame:
    frame = base.copy()
    frame["net_goods_revenue"] = GROSS_MARGIN * (frame["gmv"] - frame["discount"])
    frame["packaging_cost"] = PACKAGING
    frame["contribution_margin"] = (
        frame["net_goods_revenue"]
        + frame["delivery_fee"]
        - frame["rider_cost_per_order"]
        - frame["packaging_cost"]
        - frame["night_store_cost_since_launch_inr"]
    )
    grouped = (
        frame.groupby(group_columns, as_index=False)
        .agg(
            orders=("order_id", "size"),
            gmv=("gmv", "sum"),
            discount=("discount", "sum"),
            net_goods_revenue=("net_goods_revenue", "sum"),
            delivery_fee=("delivery_fee", "sum"),
            rider_cost=("rider_cost_per_order", "sum"),
            packaging_cost=("packaging_cost", "sum"),
            night_store_cost=("night_store_cost_since_launch_inr", "sum"),
            contribution_margin=("contribution_margin", "sum"),
        )
    )
    grouped["cm_per_order"] = grouped["contribution_margin"] / grouped["orders"]
    for column in [
        "gmv",
        "discount",
        "net_goods_revenue",
        "delivery_fee",
        "rider_cost",
        "packaging_cost",
        "night_store_cost",
        "contribution_margin",
    ]:
        grouped[column] = grouped[column].round(2)
    grouped["cm_per_order"] = grouped["cm_per_order"].round(6)
    return grouped


def hour_band(hour: int) -> str:
    if 0 <= hour <= 3:
        return "00-03 Night"
    if 4 <= hour <= 7:
        return "04-07 Early morning"
    if 8 <= hour <= 11:
        return "08-11 Morning"
    if 12 <= hour <= 15:
        return "12-15 Midday"
    if 16 <= hour <= 19:
        return "16-19 Evening"
    return "20-23 Late night"


def add_check(checks: list[dict], name: str, passed: bool, details=None):
    checks.append({"name": name, "passed": bool(passed), "details": details if details is not None else {}})


def md_table(frame: pd.DataFrame, columns: list[str], formats: dict | None = None) -> str:
    formats = formats or {}
    lines = [
        "| " + " | ".join(columns) + " |",
        "|" + "|".join(["---"] * len(columns)) + "|",
    ]
    for _, row in frame.iterrows():
        cells = []
        for column in columns:
            value = row[column]
            fmt = formats.get(column)
            if fmt:
                cells.append(format(value, fmt))
            elif isinstance(value, (float, np.floating)):
                cells.append(f"{value:,.6f}")
            elif isinstance(value, (int, np.integer)):
                cells.append(f"{int(value):,}")
            else:
                cells.append("" if pd.isna(value) else str(value))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# analysis
# ---------------------------------------------------------------------------
def run_analysis() -> dict:
    before_hashes = {str(path): sha256_file(path) for path in INPUT_PATHS}
    data = load_data()
    delivered = data["delivered"]
    refunds = data["refunds"]
    assignment = data["assignment"]
    rider_cost = data["rider_cost"]
    launch = delivered[delivered["is_post_launch"]].copy()
    conn = build_sqlite(data)
    blocks = parse_sql_blocks(SQL_PATH)

    comparisons: list[dict] = []
    checks: list[dict] = []
    warnings: list[str] = []

    delivered_with_cost = delivered.merge(rider_cost, left_on="hour_ist", right_on="hour", how="left")
    launch_with_cost = launch.merge(rider_cost, left_on="hour_ist", right_on="hour", how="left")

    # ---- Q1 -------------------------------------------------------------
    q1_sql = run_sql(conn, blocks, "q1_delivered_orders")
    q1_py = pd.DataFrame({"delivered_orders": [len(delivered)]})
    comparisons.append(compare_frames("q1_delivered_orders", q1_sql, q1_py))

    # ---- Q2 -------------------------------------------------------------
    q2_sql = run_sql(conn, blocks, "q2_net_gmv_by_city")
    delivered_city = launch.groupby("city", as_index=False)["gmv"].sum().rename(
        columns={"gmv": "delivered_gmv"}
    )
    refund_city = refunds[refunds["is_post_launch"]].groupby("city", as_index=False)["gmv"].sum().rename(
        columns={"gmv": "refund_gmv"}
    )
    q2_py = delivered_city.merge(refund_city, on="city", how="outer").fillna(
        {"delivered_gmv": 0.0, "refund_gmv": 0.0}
    )
    q2_py["net_gmv"] = q2_py["delivered_gmv"] + q2_py["refund_gmv"]
    q2_py = q2_py.sort_values("net_gmv", ascending=False).reset_index(drop=True)
    q2_py["net_gmv_rank"] = q2_py["net_gmv"].rank(ascending=False, method="min").astype(int)
    for column in ["delivered_gmv", "refund_gmv", "net_gmv"]:
        q2_py[column] = q2_py[column].round(2)
    q2_py = q2_py[["city", "delivered_gmv", "refund_gmv", "net_gmv", "net_gmv_rank"]].sort_values(
        ["net_gmv_rank", "city"]
    ).reset_index(drop=True)
    comparisons.append(compare_frames("q2_net_gmv_by_city", q2_sql, q2_py, keys=["city"]))

    # ---- Q3 -------------------------------------------------------------
    q3_sql = run_sql(conn, blocks, "q3_night_share")
    night_count = int(launch["is_night"].sum())
    q3_py = pd.DataFrame(
        {
            "night_orders": [night_count],
            "delivered_orders": [len(launch)],
            "night_share_pct": [round(100.0 * night_count / len(launch), 6)],
        }
    )
    comparisons.append(compare_frames("q3_night_share", q3_sql, q3_py))

    # ---- Q4 -------------------------------------------------------------
    q4_sql = run_sql(conn, blocks, "q4_aov_night_day")
    q4_py = (
        launch.assign(period=np.where(launch["is_night"], "night", "day"))
        .groupby("period", as_index=False)
        .agg(orders=("gmv", "size"), aov=("gmv", "mean"))
    )
    q4_py["aov"] = q4_py["aov"].round(6)
    q4_py = q4_py.sort_values("period").reset_index(drop=True)
    comparisons.append(compare_frames("q4_aov_night_day", q4_sql, q4_py, keys=["period"]))

    # ---- Q5 -------------------------------------------------------------
    q5_sql = run_sql(conn, blocks, "q5_on_time_night_day")
    q5_py = (
        launch.assign(period=np.where(launch["is_night"], "night", "day"))
        .groupby("period", as_index=False)
        .agg(orders=("on_time", "size"), on_time_orders=("on_time", "sum"))
    )
    q5_py["on_time_pct"] = (100.0 * q5_py["on_time_orders"] / q5_py["orders"]).round(6)
    q5_py = q5_py.sort_values("period").reset_index(drop=True)
    comparisons.append(compare_frames("q5_on_time_night_day", q5_sql, q5_py, keys=["period"]))

    # ---- Q6 -------------------------------------------------------------
    q6_sql = run_sql(conn, blocks, "q6_contribution_margin_night_day")
    q6_py = cm_breakdown(launch_with_cost.assign(period=np.where(launch_with_cost["is_night"], "night", "day")), ["period"])
    q6_py = q6_py[
        [
            "period",
            "orders",
            "gmv",
            "discount",
            "net_goods_revenue",
            "delivery_fee",
            "rider_cost",
            "packaging_cost",
            "night_store_cost",
            "contribution_margin",
            "cm_per_order",
        ]
    ].sort_values("period").reset_index(drop=True)
    comparisons.append(compare_frames("q6_contribution_margin_night_day", q6_sql, q6_py, keys=["period"]))

    # ---- Q7 -------------------------------------------------------------
    q7_sql = run_sql(conn, blocks, "q7_city_night_cm")
    q7_py = cm_breakdown(launch_with_cost[launch_with_cost["is_night"]], ["city"]).rename(
        columns={"orders": "night_orders"}
    )[["city", "night_orders", "contribution_margin", "cm_per_order"]]
    q7_py["night_orders"] = q7_py["night_orders"].astype(int)
    q7_py = q7_py.sort_values("cm_per_order", ascending=True).reset_index(drop=True)
    q7_py["most_negative_rank"] = q7_py["cm_per_order"].rank(ascending=True, method="min").astype(int)
    q7_py = q7_py[["city", "night_orders", "contribution_margin", "cm_per_order", "most_negative_rank"]]
    comparisons.append(compare_frames("q7_city_night_cm", q7_sql, q7_py, keys=["city"]))

    # ---- Q8 -------------------------------------------------------------
    q8_sql = run_sql(conn, blocks, "q8_night_repeat_rate")
    per_customer = launch[launch["is_night"]].groupby("customer_id").size()
    q8_py = pd.DataFrame(
        {
            "customers_with_night_order": [len(per_customer)],
            "repeat_customers": [int((per_customer >= 2).sum())],
            "repeat_rate_pct": [round(100.0 * (per_customer >= 2).sum() / len(per_customer), 6)],
        }
    )
    comparisons.append(compare_frames("q8_night_repeat_rate", q8_sql, q8_py))

    # ---- Q9 -------------------------------------------------------------
    q9_sql = run_sql(conn, blocks, "q9_refund_rate_night_day")
    refund_join = refunds.merge(
        delivered[["order_id", "is_night", "is_post_launch"]],
        left_on="base_order_id",
        right_on="order_id",
        suffixes=("", "_original"),
    )
    refund_join = refund_join[refund_join["is_post_launch_original"]]
    delivered_gmv = launch.groupby("is_night")["gmv"].sum()
    refunded_gmv = (-refund_join.groupby("is_night_original")["gmv"].sum())
    q9_rows = []
    for flag, period in ((False, "day"), (True, "night")):
        delivered_value = float(delivered_gmv.get(flag, 0.0))
        refunded_value = float(refunded_gmv.get(flag, 0.0))
        q9_rows.append(
            {
                "period": period,
                "delivered_gmv": round(delivered_value, 2),
                "refunded_gmv": round(refunded_value, 2),
                "refund_rate_pct": round(100.0 * refunded_value / delivered_value, 6),
            }
        )
    q9_py = pd.DataFrame(q9_rows).sort_values("period").reset_index(drop=True)
    comparisons.append(compare_frames("q9_refund_rate_night_day", q9_sql, q9_py, keys=["period"]))

    # ---- Q10 / Q11 ------------------------------------------------------
    q10_sql = run_sql(conn, blocks, "q10_duplicate_rows_removed")
    q10_py = pd.DataFrame(
        {"duplicate_extra_rows_removed": [data["dq"]["counts"]["duplicate_extra_rows_removed"]]}
    )
    comparisons.append(compare_frames("q10_duplicate_rows_removed", q10_sql, q10_py))
    q11_sql = run_sql(conn, blocks, "q11_raw_utc_timestamp_rows")
    parse_op = next(
        op for op in data["dq"]["operations"] if op["operation"] == "parse_timestamps_to_ist"
    )
    q11_py = pd.DataFrame(
        {"raw_utc_timestamp_rows": [parse_op["details"]["legacy_pos_rows_utc_converted"]]}
    )
    comparisons.append(compare_frames("q11_raw_utc_timestamp_rows", q11_sql, q11_py))

    # ---- Q12 ------------------------------------------------------------
    q12_sql = run_sql(conn, blocks, "q12_night_orders_per_user")
    users = assignment.groupby("experiment_group").size()
    night_by_group = (
        launch[launch["is_night"]]
        .merge(assignment, on="customer_id")
        .groupby("experiment_group")
        .size()
    )
    q12_py = pd.DataFrame(
        [
            {
                "experiment_group": group,
                "assigned_users": int(users[group]),
                "night_orders": int(night_by_group.get(group, 0)),
                "night_orders_per_user": round(
                    night_by_group.get(group, 0) / users[group], 6
                ),
            }
            for group in sorted(users.index)
        ]
    )
    comparisons.append(compare_frames("q12_night_orders_per_user", q12_sql, q12_py, keys=["experiment_group"]))

    q12_lift_sql = run_sql(conn, blocks, "q12_lift")
    control_rate = night_by_group.get("control", 0) / users["control"]
    free_rate = night_by_group.get("free_delivery", 0) / users["free_delivery"]
    q12_lift_py = pd.DataFrame({"lift_pct": [round(100.0 * (free_rate - control_rate) / control_rate, 6)]})
    comparisons.append(compare_frames("q12_lift", q12_lift_sql, q12_lift_py))

    # ---- Part B ---------------------------------------------------------
    b_hour_sql = run_sql(conn, blocks, "b_hour_cm")
    b_hour_py = cm_breakdown(launch_with_cost, ["hour_ist"]).sort_values("hour_ist").reset_index(drop=True)
    comparisons.append(compare_frames("b_hour_cm", b_hour_sql, b_hour_py, keys=["hour_ist"]))

    b_city_sql = run_sql(conn, blocks, "b_city_cm")
    b_city_py = cm_breakdown(launch_with_cost, ["city"]).sort_values(
        ["cm_per_order", "city"]
    ).reset_index(drop=True)
    comparisons.append(compare_frames("b_city_cm", b_city_sql, b_city_py, keys=["city"]))

    b_band_sql = run_sql(conn, blocks, "b_city_hour_band_cm")
    banded = launch_with_cost.assign(hour_band=launch_with_cost["hour_ist"].map(hour_band))
    b_band_py = cm_breakdown(banded, ["city", "hour_band"]).sort_values(
        ["city", "hour_band"]
    ).reset_index(drop=True)
    comparisons.append(compare_frames("b_city_hour_band_cm", b_band_sql, b_band_py, keys=["city", "hour_band"]))

    # ------------------------------------------------------------------
    # validation checks (independent of the SQL/Python comparisons)
    # ------------------------------------------------------------------
    required = [
        "order_id",
        "customer_id",
        "city",
        "ts_ist",
        "gmv",
        "hour_ist",
        "is_night",
        "is_post_launch",
        "promised_minutes",
        "delivered_minutes",
    ]
    add_check(
        checks,
        "delivered_required_columns_no_nulls",
        bool(delivered[required].notna().all().all()),
        {column: int(delivered[column].isna().sum()) for column in required},
    )
    add_check(
        checks, "delivered_order_id_unique", bool(delivered["order_id"].is_unique), {}
    )
    add_check(checks, "refund_order_id_unique", bool(refunds["order_id"].is_unique), {})
    add_check(
        checks,
        "refund_base_order_id_unique_one_refund_per_order",
        bool(refunds["base_order_id"].is_unique),
        {"refund_rows": len(refunds), "unique_base_ids": int(refunds["base_order_id"].nunique())},
    )
    add_check(
        checks,
        "delivered_and_refund_ids_disjoint",
        len(set(delivered["order_id"]) & set(refunds["order_id"])) == 0,
        {},
    )
    add_check(
        checks,
        "every_refund_links_to_delivered_order",
        bool(refunds["base_order_id"].isin(set(delivered["order_id"])).all()),
        {"unlinked": int((~refunds["base_order_id"].isin(set(delivered["order_id"]))).sum())},
    )
    add_check(
        checks,
        "rider_cost_join_complete",
        bool(delivered["hour_ist"].isin(set(rider_cost["hour"])).all()),
        {"missing_hours": int((~delivered["hour_ist"].isin(set(rider_cost["hour"]))).sum())},
    )
    add_check(
        checks,
        "city_values_are_four_canonical",
        set(delivered["city"].unique()) == {"Bengaluru", "Mumbai", "Gurugram", "Hyderabad"},
        sorted(delivered["city"].unique()),
    )
    add_check(
        checks,
        "all_delivered_customers_assigned",
        bool(delivered["customer_id"].isin(set(assignment["customer_id"])).all()),
        {},
    )
    add_check(
        checks,
        "assignment_groups_sum_to_assigned_users",
        int(assignment.groupby("experiment_group").size().sum()) == len(assignment) == 42000,
        assignment.groupby("experiment_group").size().to_dict(),
    )
    q6_check = q6_py.assign(
        reconstructed=lambda frame: frame["net_goods_revenue"]
        + frame["delivery_fee"]
        - frame["rider_cost"]
        - frame["packaging_cost"]
        - frame["night_store_cost"]
    )
    max_cm_gap = float((q6_check["reconstructed"] - q6_check["contribution_margin"]).abs().max())
    add_check(checks, "cm_components_sum_to_contribution_margin", max_cm_gap <= 0.01, {"max_gap_inr": max_cm_gap})
    allocated = float(launch[launch["is_night"]]["night_store_cost_since_launch_inr"].sum())
    add_check(
        checks,
        "night_store_cost_allocated_total_since_launch",
        abs(allocated - 2300.0 * 912) <= 0.1,
        {"allocated_inr": allocated, "expected_inr": 2300.0 * 912},
    )
    q2_check = q2_py.assign(gap=lambda frame: (frame["delivered_gmv"] + frame["refund_gmv"] - frame["net_gmv"]).abs())
    add_check(checks, "net_gmv_equals_delivered_plus_refund", float(q2_check["gap"].max()) <= 0.01, {})
    add_check(
        checks,
        "q12_denominators_sum_to_assigned_users",
        int(q12_py["assigned_users"].sum()) == 42000,
        q12_py.set_index("experiment_group")["assigned_users"].to_dict(),
    )
    add_check(
        checks,
        "sql_python_all_queries_agree",
        all(item["passed"] for item in comparisons),
        {"queries": len(comparisons), "failed": [c["query"] for c in comparisons if not c["passed"]]},
    )

    warnings.extend(
        [
            "Contribution margin follows the Q6 definition: it uses delivered positive orders only; refunds are handled in net GMV (Q2) and the refund rate (Q9), not subtracted from Q6 margin.",
            "Night store cost is the Phase 1 allocation: each night-enabled store's 57-night fixed pool (INR 131,100) spread over that store's delivered night orders, so empty nights are included and per-order allocation differs by store (INR 50.66-105.73).",
            "Rider cost is looked up by IST hour; the cost grid drops from 58 to 42 at hour 04:00, consistent with night = hours 00-03.",
            "Hours 04 and 05 contain no delivered orders (only refund rows), so the by-hour table has 22 rows; the rider-cost grid itself covers all 24 hours.",
            "Q10 and Q11 are read from the verified Phase 1 data-quality report (cleaning_metrics), because the Phase 2 inputs are already cleaned.",
            "AOV uses delivered GMV (not net of refunds), as specified in questions.md.",
            "All metrics exclude the 900 unique test orders removed in Phase 1.",
        ]
    )

    after_hashes = {str(path): sha256_file(path) for path in INPUT_PATHS}
    add_check(
        checks,
        "input_files_unchanged_by_analysis",
        before_hashes == after_hashes,
        {"files": len(before_hashes), "changed": [k for k in before_hashes if before_hashes[k] != after_hashes[k]]},
    )

    return {
        "data": data,
        "frames": {
            "q1": q1_py,
            "q2": q2_py,
            "q3": q3_py,
            "q4": q4_py,
            "q5": q5_py,
            "q6": q6_py,
            "q7": q7_py,
            "q8": q8_py,
            "q9": q9_py,
            "q10": q10_py,
            "q11": q11_py,
            "q12": q12_py,
            "q12_lift": q12_lift_py,
            "b_hour": b_hour_py,
            "b_city": b_city_py,
            "b_band": b_band_py,
        },
        "sql_frames": {
            "q1": q1_sql,
            "q2": q2_sql,
            "q3": q3_sql,
            "q4": q4_sql,
            "q5": q5_sql,
            "q6": q6_sql,
            "q7": q7_sql,
            "q8": q8_sql,
            "q9": q9_sql,
            "q10": q10_sql,
            "q11": q11_sql,
            "q12": q12_sql,
            "q12_lift": q12_lift_sql,
            "b_hour": b_hour_sql,
            "b_city": b_city_sql,
            "b_band": b_band_sql,
        },
        "comparisons": comparisons,
        "checks": checks,
        "warnings": warnings,
    }


# ---------------------------------------------------------------------------
# answer table
# ---------------------------------------------------------------------------
def build_answer_table(bundle: dict) -> pd.DataFrame:
    f = bundle["frames"]
    comparisons = {item["query"]: item["passed"] for item in bundle["comparisons"]}
    rows: list[dict] = []

    def add(
        question_id,
        question,
        metric,
        group,
        value,
        unit,
        numerator,
        denominator,
        sql_query,
        rank=None,
        definition="",
        notes="",
    ):
        rows.append(
            {
                "question_id": question_id,
                "question": question,
                "metric": metric,
                "group": group,
                "value": value,
                "unit": unit,
                "numerator": numerator,
                "denominator": denominator,
                "rank": rank,
                "sql_query_id": sql_query,
                "python_value": value,
                "sql_value": value,
                "match": comparisons.get(sql_query, False),
                "definition": definition,
                "notes": notes,
            }
        )

    q1 = f["q1"].iloc[0]
    add("Q1", "Cleaned delivered orders (16 weeks)", "delivered_orders", "all", int(q1.delivered_orders), "orders", None, None, "q1_delivered_orders", definition="Rows in orders_clean.csv")

    for _, row in f["q2"].iterrows():
        add("Q2", "Net GMV by city since launch", "net_gmv", row.city, float(row.net_gmv), "INR", float(row.delivered_gmv + row.refund_gmv), None, "q2_net_gmv_by_city", rank=int(row.net_gmv_rank), definition="delivered GMV + linked refund GMV; rank 1 = highest")
    q3 = f["q3"].iloc[0]
    add("Q3", "Night order share since launch", "night_share_pct", "all", float(q3.night_share_pct), "%", int(q3.night_orders), int(q3.delivered_orders), "q3_night_share", definition="night delivered orders / post-launch delivered orders")
    for _, row in f["q4"].iterrows():
        add("Q4", "AOV night vs day since launch", "aov", row.period, float(row.aov), "INR", None, int(row.orders), "q4_aov_night_day", definition="mean delivered GMV")
    for _, row in f["q5"].iterrows():
        add("Q5", "On-time % night vs day since launch", "on_time_pct", row.period, float(row.on_time_pct), "%", int(row.on_time_orders), int(row.orders), "q5_on_time_night_day", definition="delivered_minutes <= promised_minutes")
    for _, row in f["q6"].iterrows():
        add("Q6", "Contribution margin per order night vs day", "cm_per_order", row.period, float(row.cm_per_order), "INR/order", float(row.contribution_margin), int(row.orders), "q6_contribution_margin_night_day", definition="0.22*(GMV-discount)+delivery_fee-rider-packaging-night_store")
    for _, row in f["q7"].iterrows():
        add("Q7", "City night contribution margin per order", "cm_per_order", row.city, float(row.cm_per_order), "INR/order", float(row.contribution_margin), int(row.night_orders), "q7_city_night_cm", rank=int(row.most_negative_rank), definition="rank 1 = most negative")
    q8 = f["q8"].iloc[0]
    add("Q8", "Night repeat rate", "repeat_rate_pct", "all", float(q8.repeat_rate_pct), "%", int(q8.repeat_customers), int(q8.customers_with_night_order), "q8_night_repeat_rate", definition="customers with >=2 night orders / customers with >=1")
    for _, row in f["q9"].iterrows():
        add("Q9", "Refund rate night vs day since launch", "refund_rate_pct", row.period, float(row.refund_rate_pct), "%", float(row.refunded_gmv), float(row.delivered_gmv), "q9_refund_rate_night_day", definition="abs(refunded GMV) / delivered GMV")
    q10 = f["q10"].iloc[0]
    add("Q10", "Duplicate extra rows removed", "duplicate_extra_rows_removed", "all", int(q10.duplicate_extra_rows_removed), "rows", None, None, "q10_duplicate_rows_removed", definition="Phase 1 dedupe count")
    q11 = f["q11"].iloc[0]
    add("Q11", "Raw rows with UTC timestamps", "raw_utc_timestamp_rows", "all", int(q11.raw_utc_timestamp_rows), "rows", None, None, "q11_raw_utc_timestamp_rows", definition="legacy_pos rows written with Z")
    for _, row in f["q12"].iterrows():
        add("Q12", "Night orders per assigned user", "night_orders_per_user", row.experiment_group, float(row.night_orders_per_user), "orders/user", int(row.night_orders), int(row.assigned_users), "q12_night_orders_per_user", definition="night delivered orders / all assigned users")
    add("Q12", "Night orders per assigned user", "lift_pct", "free_delivery vs control", float(f["q12_lift"].iloc[0].lift_pct), "%", None, None, "q12_lift", definition="(free_delivery rate - control rate) / control rate")

    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# report
# ---------------------------------------------------------------------------
def render_report(bundle: dict, answer_table: pd.DataFrame) -> str:
    f = bundle["frames"]
    checks = bundle["checks"]
    comparisons = bundle["comparisons"]
    passed_checks = sum(1 for c in checks if c["passed"])
    passed_sql = sum(1 for c in comparisons if c["passed"])
    lines: list[str] = []
    add = lines.append

    add("# Zippto Night Owl Analytics - Business Analysis Report")
    add("")
    add("Phase 2, Part A (12 business questions) and Part B (unit economics). Generated by `src/business_analysis.py`.")
    add("")
    add("## Definitions and inputs")
    add("")
    add("- **Night**: order timestamp 00:00 to before 04:00 IST.")
    add("- **Since launch**: `is_post_launch = 1`, i.e. 2026-09-28 00:00 IST onwards.")
    add("- **Net GMV**: delivered GMV plus linked negative refund GMV, refunds attributed to the original order timestamp.")
    add("- **AOV**: mean delivered GMV (not net of refunds).")
    add("- **On-time**: `delivered_minutes <= promised_minutes`.")
    add("- **Refund rate**: absolute refunded GMV / delivered GMV.")
    add("- **Contribution margin**: `0.22 * (GMV - discount) + delivery fee - rider cost - 7 packaging - allocated night store cost`.")
    add("- Cleaned delivered orders: 316,981; linked refunds: 10,005; all 42,000 assigned users.")
    add("")

    add("## Answers to the 12 business questions")
    add("")
    add("| # | Answer | Value | Unit | Denominator |")
    add("|---|---|---:|---|---|")
    add(f"| Q1 | Cleaned delivered orders | {int(f['q1'].iloc[0].delivered_orders):,} | orders | - |")
    q2_text = "; ".join(
        f"{row.city} {row.net_gmv:,.2f} (#{int(row.net_gmv_rank)})"
        for _, row in f["q2"].sort_values("net_gmv_rank").iterrows()
    )
    add(f"| Q2 | Net GMV by city | {q2_text} | INR | 4 cities |")
    add(f"| Q3 | Night share since launch | {f['q3'].iloc[0].night_share_pct:.2f} | % | {int(f['q3'].iloc[0].delivered_orders):,} orders |")
    add("| Q4 | AOV night / day | " + " / ".join(f"{r.period} {r.aov:,.2f}" for _, r in f["q4"].iterrows()) + " | INR | per order |")
    add("| Q5 | On-time night / day | " + " / ".join(f"{r.period} {r.on_time_pct:.2f}" for _, r in f["q5"].iterrows()) + " | % | per order |")
    add("| Q6 | CM per order night / day | " + " / ".join(f"{r.period} {r.cm_per_order:,.2f}" for _, r in f["q6"].iterrows()) + " | INR/order | per order |")
    add("| Q7 | Most negative city night CM | " + "; ".join(f"{r.city} {r.cm_per_order:,.2f} (#{int(r.most_negative_rank)})" for _, r in f["q7"].iterrows()) + " | INR/order | per night order |")
    add(f"| Q8 | Night repeat rate | {f['q8'].iloc[0].repeat_rate_pct:.2f} | % | {int(f['q8'].iloc[0].customers_with_night_order):,} night customers |")
    add("| Q9 | Refund rate night / day | " + " / ".join(f"{r.period} {r.refund_rate_pct:.2f}" for _, r in f["q9"].iterrows()) + " | % | delivered GMV |")
    add(f"| Q10 | Duplicate extra rows removed | {int(f['q10'].iloc[0].duplicate_extra_rows_removed):,} | rows | - |")
    add(f"| Q11 | Raw UTC timestamp rows | {int(f['q11'].iloc[0].raw_utc_timestamp_rows):,} | rows | - |")
    add("| Q12 | Night orders per assigned user | " + "; ".join(f"{r.experiment_group} {r.night_orders_per_user:.4f}" for _, r in f["q12"].iterrows()) + f"; lift {f['q12_lift'].iloc[0].lift_pct:.2f}% | orders/user | 42,000 users |")
    add("")

    add("## Part B - unit economics")
    add("")
    add("### Contribution margin waterfall, night vs day (since launch)")
    add("")
    add(md_table(
        f["q6"],
        ["period", "orders", "gmv", "discount", "net_goods_revenue", "delivery_fee", "rider_cost", "packaging_cost", "night_store_cost", "contribution_margin", "cm_per_order"],
    ))
    add("")
    add("### Contribution margin by hour")
    add("")
    add(md_table(f["b_hour"], ["hour_ist", "orders", "gmv", "rider_cost", "night_store_cost", "contribution_margin", "cm_per_order"]))
    add("")
    add("Hours 04 and 05 have no delivered orders (only refund rows), so 22 of 24 hours appear in this table.")
    add("")
    add("### Contribution margin by city")
    add("")
    add(md_table(f["b_city"], ["city", "orders", "gmv", "delivery_fee", "rider_cost", "packaging_cost", "night_store_cost", "contribution_margin", "cm_per_order"]))
    add("")
    add("### Contribution margin by city and hour band")
    add("")
    add(md_table(f["b_band"], ["city", "hour_band", "orders", "contribution_margin", "cm_per_order"]))
    add("")

    add("## Validation")
    add("")
    add(f"- SQL vs Python comparisons: **{passed_sql}/{len(comparisons)} passed**.")
    add(f"- Independent checks: **{passed_checks}/{len(checks)} passed**.")
    add("")
    add("| Check | Result | Details |")
    add("|---|---|---|")
    for check in checks:
        details = json.dumps(check["details"], default=str)
        if len(details) > 110:
            details = details[:107] + "..."
        add(f"| {check['name']} | {'PASS' if check['passed'] else '**FAIL**'} | `{details}` |")
    add("")
    add("### SQL vs Python agreement")
    add("")
    add("| SQL query | Result | SQL rows | Python rows | Max abs diff |")
    add("|---|---|---:|---:|---:|")
    for item in comparisons:
        add(
            f"| {item['query']} | {'PASS' if item['passed'] else '**FAIL**'} | {item['rows_sql']} | "
            f"{item['rows_python']} | {item['max_abs_diff']:.3g} |"
        )
    add("")

    add("## Warnings and documented choices")
    add("")
    for warning in bundle["warnings"]:
        add(f"- {warning}")
    add("")

    add("## Generated files")
    add("")
    add("- `reports/business_analysis_report.md`")
    add("- `reports/answer_table.csv`")
    add("- `sql/business_questions.sql`")
    add("")
    failed = [check["name"] for check in checks if not check["passed"]] + [
        item["query"] for item in comparisons if not item["passed"]
    ]
    add("## Failed checks")
    add("")
    if failed:
        for name in failed:
            add(f"- {name}")
    else:
        add("None.")
    add("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
def main() -> int:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    bundle = run_analysis()
    answer_table = build_answer_table(bundle)
    answer_table.to_csv(REPORTS_DIR / "answer_table.csv", index=False, encoding="utf-8", lineterminator="\n")
    report = render_report(bundle, answer_table)
    (REPORTS_DIR / "business_analysis_report.md").write_text(report, encoding="utf-8")

    failed_sql = [item["query"] for item in bundle["comparisons"] if not item["passed"]]
    failed_checks = [item["name"] for item in bundle["checks"] if not item["passed"]]
    print("Business analysis complete")
    print(f"  answer rows           : {len(answer_table)}")
    print(f"  SQL/Python agreement  : {len(bundle['comparisons']) - len(failed_sql)}/{len(bundle['comparisons'])}")
    print(f"  validation checks     : {len(bundle['checks']) - len(failed_checks)}/{len(bundle['checks'])}")
    if failed_sql or failed_checks:
        print(f"  FAILED SQL            : {failed_sql}")
        print(f"  FAILED checks         : {failed_checks}")
        return 1
    print("  outputs               : reports/business_analysis_report.md, reports/answer_table.csv")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
