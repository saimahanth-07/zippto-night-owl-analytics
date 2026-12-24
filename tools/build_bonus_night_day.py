"""Build Bonus 1 cohort aggregates: night users vs non-night users.

Reads cleaned order/customer files supplied at runtime (never hard-coded private
paths), computes the cohort metrics in pandas AND SQLite SQL, compares them, and
writes only aggregate rows to data_public/night_day_cohorts.csv.

Example (run from the public project root):

    python tools/build_bonus_night_day.py \
        --orders  "C:\\path\\to\\orders_clean.csv" \
        --customers "C:\\path\\to\\customers.csv"

Cohort definitions:
  Night user     = customer with >= 1 delivered order at 00:00-03:59 IST
  Non-night user = every other customer in the customer dimension
  Daytime        = delivered orders at 04:00-23:59 IST (night orders excluded)
  Window         = since launch, 2026-09-28 00:00 IST onward
"""
from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data_public" / "night_day_cohorts.csv"
LAUNCH = pd.Timestamp("2026-09-28 00:00:00")

SQL = """
WITH night_users AS (
    SELECT DISTINCT customer_id
    FROM orders
    WHERE hour_ist < 4
),
day_orders AS (
    SELECT customer_id, COUNT(*) AS day_orders, SUM(gmv) AS day_gmv
    FROM orders
    WHERE hour_ist >= 4
    GROUP BY customer_id
),
cohort AS (
    SELECT c.customer_id,
           CASE WHEN n.customer_id IS NOT NULL THEN 'Night users'
                ELSE 'Non-night users' END AS cohort
    FROM customers c
    LEFT JOIN night_users n ON c.customer_id = n.customer_id
),
per_customer AS (
    SELECT co.cohort,
           co.customer_id,
           COALESCE(d.day_orders, 0) AS day_orders,
           COALESCE(d.day_gmv, 0.0) AS day_gmv
    FROM cohort co
    LEFT JOIN day_orders d ON co.customer_id = d.customer_id
)
SELECT cohort,
       COUNT(*) AS customers,
       SUM(CASE WHEN day_orders > 0 THEN 1 ELSE 0 END) AS day_active_customers,
       ROUND(100.0 * SUM(CASE WHEN day_orders > 0 THEN 1 ELSE 0 END) / COUNT(*), 6) AS pct_with_day_orders,
       SUM(day_orders) AS day_orders,
       ROUND(SUM(day_gmv), 2) AS day_gmv,
       ROUND(1.0 * SUM(day_orders) / COUNT(*), 6) AS avg_day_orders_per_customer,
       ROUND(SUM(day_gmv) / COUNT(*), 6) AS avg_day_gmv_per_customer,
       ROUND(SUM(day_gmv) / SUM(day_orders), 6) AS day_aov,
       SUM(CASE WHEN day_orders >= 2 THEN 1 ELSE 0 END) AS repeat_day_customers,
       ROUND(100.0 * SUM(CASE WHEN day_orders >= 2 THEN 1 ELSE 0 END) / COUNT(*), 6) AS repeat_day_pct,
       ROUND(100.0 * SUM(CASE WHEN day_orders >= 2 THEN 1 ELSE 0 END)
             / SUM(CASE WHEN day_orders > 0 THEN 1 ELSE 0 END), 6) AS repeat_day_pct_active
FROM per_customer
GROUP BY cohort
ORDER BY cohort
"""

NUMERIC_COLUMNS = [
    "customers",
    "day_active_customers",
    "pct_with_day_orders",
    "day_orders",
    "day_gmv",
    "avg_day_orders_per_customer",
    "avg_day_gmv_per_customer",
    "day_aov",
    "repeat_day_customers",
    "repeat_day_pct",
    "repeat_day_pct_active",
]


def python_calculation(orders: pd.DataFrame, customers: pd.DataFrame) -> pd.DataFrame:
    night_users = set(orders.loc[orders["hour_ist"] < 4, "customer_id"])
    all_customers = set(customers["customer_id"])
    cohort = customers[["customer_id"]].copy()
    cohort["cohort"] = cohort["customer_id"].map(
        lambda c: "Night users" if c in night_users else "Non-night users"
    )
    day = orders[orders["hour_ist"] >= 4]
    per_customer = day.groupby("customer_id").agg(
        day_orders=("order_id", "size"), day_gmv=("gmv", "sum")
    )
    merged = cohort.merge(per_customer, on="customer_id", how="left").fillna(
        {"day_orders": 0, "day_gmv": 0.0}
    )
    rows = []
    for name, frame in merged.groupby("cohort"):
        customers_n = len(frame)
        active = int((frame["day_orders"] > 0).sum())
        repeat = int((frame["day_orders"] >= 2).sum())
        day_orders = int(frame["day_orders"].sum())
        day_gmv = float(frame["day_gmv"].sum())
        rows.append(
            {
                "cohort": name,
                "customers": customers_n,
                "day_active_customers": active,
                "pct_with_day_orders": round(100.0 * active / customers_n, 6),
                "day_orders": day_orders,
                "day_gmv": round(day_gmv, 2),
                "avg_day_orders_per_customer": round(day_orders / customers_n, 6),
                "avg_day_gmv_per_customer": round(day_gmv / customers_n, 6),
                "day_aov": round(day_gmv / day_orders, 6) if day_orders else float("nan"),
                "repeat_day_customers": repeat,
                "repeat_day_pct": round(100.0 * repeat / customers_n, 6),
                "repeat_day_pct_active": round(100.0 * repeat / active, 6) if active else float("nan"),
            }
        )
    return pd.DataFrame(rows).sort_values("cohort").reset_index(drop=True)


def sql_calculation(orders: pd.DataFrame, customers: pd.DataFrame) -> pd.DataFrame:
    conn = sqlite3.connect(":memory:")
    try:
        orders[
            ["order_id", "customer_id", "hour_ist", "gmv"]
        ].to_sql("orders", conn, index=False)
        customers[["customer_id"]].to_sql("customers", conn, index=False)
        return pd.read_sql_query(SQL, conn)
    finally:
        conn.close()


def compare(python: pd.DataFrame, sql: pd.DataFrame) -> list[str]:
    problems = []
    if list(python["cohort"]) != list(sql["cohort"]):
        problems.append(f"cohort order differs: {list(python['cohort'])} vs {list(sql['cohort'])}")
    merged = python.merge(sql, on="cohort", suffixes=("_py", "_sql"))
    for column in NUMERIC_COLUMNS:
        left = pd.to_numeric(merged[f"{column}_py"], errors="coerce")
        right = pd.to_numeric(merged[f"{column}_sql"], errors="coerce")
        diff = (left - right).abs().max()
        if pd.notna(diff) and diff > 1e-6:
            problems.append(f"{column}: max abs diff {diff}")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--orders", required=True, help="cleaned delivered-orders CSV")
    parser.add_argument("--customers", required=True, help="customer dimension CSV")
    args = parser.parse_args()

    orders = pd.read_csv(args.orders)
    customers = pd.read_csv(args.customers)
    required_orders = {"order_id", "customer_id", "hour_ist", "gmv", "ts_ist"}
    required_customers = {"customer_id"}
    missing_orders = required_orders - set(orders.columns)
    missing_customers = required_customers - set(customers.columns)
    if missing_orders or missing_customers:
        print(f"STOP: missing columns orders={missing_orders} customers={missing_customers}")
        return 1

    orders["ts_ist"] = pd.to_datetime(orders["ts_ist"])
    orders["hour_ist"] = pd.to_numeric(orders["hour_ist"], errors="coerce")
    orders["gmv"] = pd.to_numeric(orders["gmv"], errors="coerce")
    orders = orders[orders["ts_ist"] >= LAUNCH].copy()
    if orders["hour_ist"].isna().any() or orders["gmv"].isna().any():
        print("STOP: null hour_ist or gmv in the analysis window")
        return 1
    if "status" in orders and not orders["status"].eq("DELIVERED").all():
        print("STOP: input contains non-delivered rows")
        return 1
    if "is_test" in orders and orders["is_test"].astype(str).str.lower().eq("true").any():
        print("STOP: input contains test rows")
        return 1

    python = python_calculation(orders, customers)
    sql = sql_calculation(orders, customers)
    problems = compare(python, sql)
    print(f"SQL vs Python: {'PASS' if not problems else 'FAIL'}")
    for problem in problems:
        print("  ", problem)
    print(python.to_string(index=False))

    OUT.parent.mkdir(parents=True, exist_ok=True)
    python.to_csv(OUT, index=False)
    print(f"Wrote {OUT.relative_to(ROOT)} ({len(python)} aggregate rows, no customer identifiers)")
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
