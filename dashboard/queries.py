"""Aggregate-only data access for the public Zippto Night Owl dashboard.

Reads ONLY:
  data_public/*.csv          verified aggregate tables
  reports/answer_table.csv   verified aggregate answers
  sql/*.sql                  query text

It never reads customer-level records, raw orders or experiment assignments.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
DATA_PUBLIC = ROOT / "data_public"
REPORTS = ROOT / "reports"
SQL_DIR = ROOT / "sql"
IST = timezone(timedelta(hours=5, minutes=30))

REQUIRED_AGGREGATES = [
    "ue_night_day",
    "ue_hour",
    "ue_city",
    "ue_city_band",
    "experiment_metrics",
    "experiment_frequency",
    "experiment_weekly",
    "experiment_balance",
    "experiment_tests",
    "forecast",
    "simulator_defaults",
    "night_day_cohorts",
]


def parse_sql_blocks(path: Path) -> dict[str, str]:
    blocks: dict[str, list[str]] = {}
    current = None
    for line in path.read_text(encoding="utf-8").splitlines():
        match = re.match(r"--\s*name:\s*([A-Za-z0-9_]+)\s*$", line)
        if match:
            current = match.group(1)
            blocks[current] = []
        elif current is not None:
            blocks[current].append(line)
    return {name: "\n".join(lines).strip().rstrip(";") for name, lines in blocks.items()}


@st.cache_data(show_spinner=False)
def load_public_data() -> dict:
    aggregates = {
        name: pd.read_csv(DATA_PUBLIC / f"{name}.csv") for name in REQUIRED_AGGREGATES
    }
    answer_table = pd.read_csv(REPORTS / "answer_table.csv")
    sql_blocks = {
        **parse_sql_blocks(SQL_DIR / "business_questions.sql"),
        **parse_sql_blocks(SQL_DIR / "experiment_analysis.sql"),
    }
    sources = list(DATA_PUBLIC.glob("*.csv")) + [
        REPORTS / "answer_table.csv",
        SQL_DIR / "business_questions.sql",
        SQL_DIR / "experiment_analysis.sql",
    ]
    refresh_ts = datetime.fromtimestamp(max(p.stat().st_mtime for p in sources), tz=IST)
    return {
        "aggregates": aggregates,
        "answer_table": answer_table,
        "sql_blocks": sql_blocks,
        "refresh_ts": refresh_ts,
    }


FILTER_AVAILABILITY = [
    {
        "Filter": "City",
        "Where it applies": "Executive city chart; Unit Economics city tables/heatmap; City Performance",
        "Scope": "Only tables with a city column. Never applied to hour, week or experiment tables.",
    },
    {
        "Filter": "Week",
        "Where it applies": "Forecast; Experiment weekly novelty",
        "Scope": "Only tables with week_start. Full-period and cumulative aggregates are not relabelled as weekly.",
    },
    {
        "Filter": "Hour",
        "Where it applies": "Unit Economics hourly chart; city-band heatmap; Day/Night tables",
        "Scope": "Exact hour only in ue_hour. ue_city_band has hour bands, not exact hours.",
    },
    {
        "Filter": "Experiment group",
        "Where it applies": "Experiment Analysis group snapshot, frequency table and weekly chart",
        "Scope": "Wide group columns are reshaped to long format. The comparison table always keeps both groups.",
    },
]


def filter_by_city(frame: pd.DataFrame, cities) -> pd.DataFrame:
    if not cities:
        return frame.iloc[0:0].copy()
    return frame[frame["city"].isin(list(cities))].copy()


def filter_by_hour(frame: pd.DataFrame, hours) -> pd.DataFrame:
    if not hours:
        return frame.iloc[0:0].copy()
    return frame[frame["hour_ist"].isin(list(hours))].copy()


def filter_by_period(frame: pd.DataFrame, period: str) -> pd.DataFrame:
    if period == "All":
        return frame.copy()
    return frame[frame["period"].astype(str).str.lower() == period.lower()].copy()


def filter_by_weeks(frame: pd.DataFrame, weeks) -> pd.DataFrame:
    if not weeks:
        return frame.iloc[0:0].copy()
    return frame[frame["week_start"].isin(list(weeks))].copy()


def filter_by_hour_band(frame: pd.DataFrame, bands) -> pd.DataFrame:
    if not bands:
        return frame.iloc[0:0].copy()
    return frame[frame["hour_band"].isin(list(bands))].copy()


def m5_scorecard(aggregates: dict, answer_table: pd.DataFrame) -> pd.DataFrame:
    """The six required M5 metrics from verified aggregates, with no new data."""
    unit = aggregates["ue_night_day"]
    orders = float(unit["orders"].sum())
    gmv = float(unit["gmv"].sum())
    night = unit[unit["period"].astype(str).str.lower() == "night"].iloc[0]
    day = unit[unit["period"].astype(str).str.lower() == "day"].iloc[0]
    return pd.DataFrame(
        [
            ["Orders (since launch)", f"{int(orders):,}", "orders", "ue_night_day"],
            ["GMV (since launch)", f"{gmv:,.2f}", "INR", "ue_night_day"],
            ["AOV (since launch)", f"{gmv / orders:,.2f}", "INR/order", "GMV / orders"],
            ["CM per order - night", f"{night['cm_per_order']:,.2f}", "INR/order", "Q6 / ue_night_day"],
            ["CM per order - day", f"{day['cm_per_order']:,.2f}", "INR/order", "Q6 / ue_night_day"],
            ["Repeat rate", f"{answer_value(answer_table, 'Q8'):,.2f}%", "%", "Q8"],
            ["On-time - night", f"{answer_value(answer_table, 'Q5', 'night'):,.2f}%", "%", "Q5"],
            ["On-time - day", f"{answer_value(answer_table, 'Q5', 'day'):,.2f}%", "%", "Q5"],
        ],
        columns=["Metric", "Value", "Unit", "Verified source"],
    )


def melt_group_columns(
    frame: pd.DataFrame,
    group_columns=("control", "free_delivery"),
    id_vars=None,
    value_name: str = "value",
) -> pd.DataFrame:
    """Reshape wide group columns to long format without changing values."""
    value_vars = [column for column in group_columns if column in frame.columns]
    if not value_vars:
        return pd.DataFrame()
    if id_vars is None:
        id_vars = [column for column in frame.columns if column not in value_vars]
    return frame.melt(
        id_vars=id_vars,
        value_vars=value_vars,
        var_name="experiment_group",
        value_name=value_name,
    )


def answer_rows(answer_table: pd.DataFrame, question_id: str) -> pd.DataFrame:
    return answer_table[answer_table["question_id"].astype(str) == question_id]


def answer_value(
    answer_table: pd.DataFrame,
    question_id: str,
    group: str | None = None,
    metric: str | None = None,
) -> float:
    rows = answer_rows(answer_table, question_id)
    if group is not None:
        rows = rows[rows["group"].astype(str) == group]
    if metric is not None:
        rows = rows[rows["metric"].astype(str) == metric]
    if rows.empty:
        return float("nan")
    return float(rows["value"].iloc[0])


def city_performance(aggregates: dict, answer_table: pd.DataFrame) -> pd.DataFrame:
    city = aggregates["ue_city"].copy()
    net = answer_rows(answer_table, "Q2")[["group", "value"]].rename(
        columns={"group": "city", "value": "net_gmv"}
    )
    night = answer_rows(answer_table, "Q7")[
        ["group", "value", "denominator"]
    ].rename(
        columns={
            "group": "city",
            "value": "night_cm_per_order",
            "denominator": "night_orders",
        }
    )
    city = city.merge(net, on="city", how="left").merge(night, on="city", how="left")
    city["aov"] = city["gmv"] / city["orders"]
    city["night_share_pct"] = 100.0 * city["night_orders"] / city["orders"]
    city["net_gmv_rank"] = city["net_gmv"].rank(ascending=False, method="min").astype(int)
    return city.sort_values("net_gmv_rank").reset_index(drop=True)


def night_day_row(aggregates: dict, period: str) -> pd.Series:
    frame = aggregates["ue_night_day"]
    return frame[frame["period"].str.lower() == period.lower()].iloc[0]


def experiment_metric(aggregates: dict, name: str) -> pd.Series | None:
    frame = aggregates["experiment_metrics"]
    match = frame[frame["metric"].str.lower() == name.lower()]
    return match.iloc[0] if len(match) else None


def forecast_frames(aggregates: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    frame = aggregates["forecast"]
    history = frame[frame["record_type"] == "history"].copy()
    future = frame[frame["record_type"] == "forecast"].copy()
    return history, future


# ---------------------------------------------------------------------------
# simulator - pure arithmetic, no records
# ---------------------------------------------------------------------------
SIMULATOR_DRIVERS = [
    ("Night order volume", "volume"),
    ("Net AOV", "net_aov"),
    ("Gross margin %", "gross_margin_pct"),
    ("Delivery fee", "delivery_fee"),
    ("Rider cost / order", "rider_cost"),
    ("Packaging / order", "packaging_cost"),
    ("Fixed night store cost", "fixed_cost"),
]


def simulate_night_profit(inputs: dict) -> dict:
    volume = max(float(inputs.get("volume", 0)), 0.0)
    net_aov = float(inputs.get("net_aov", 0.0))
    margin = float(inputs.get("gross_margin_pct", 0.0)) / 100.0
    fee = float(inputs.get("delivery_fee", 0.0))
    rider = float(inputs.get("rider_cost", 0.0))
    packaging = float(inputs.get("packaging_cost", 0.0))
    fixed = float(inputs.get("fixed_cost", 0.0))

    net_goods_revenue = volume * net_aov * margin
    delivery_fee_revenue = volume * fee
    total_revenue = net_goods_revenue + delivery_fee_revenue
    variable_costs = volume * (rider + packaging)
    contribution_before_fixed = total_revenue - variable_costs
    total_cm = contribution_before_fixed - fixed
    per_order_before_fixed = contribution_before_fixed / volume if volume else np.nan
    cm_per_order = total_cm / volume if volume else np.nan
    break_even = fixed / per_order_before_fixed if per_order_before_fixed > 0 else None
    safety = (volume - break_even) / volume * 100.0 if break_even is not None and volume else None
    return {
        "volume": volume,
        "net_goods_revenue": net_goods_revenue,
        "delivery_fee_revenue": delivery_fee_revenue,
        "total_revenue": total_revenue,
        "variable_costs": variable_costs,
        "fixed_costs": fixed,
        "total_cm": total_cm,
        "cm_per_order": cm_per_order,
        "contribution_before_fixed": contribution_before_fixed,
        "per_order_before_fixed": per_order_before_fixed,
        "break_even_volume": break_even,
        "safety_margin_pct": safety,
    }


def simulator_volume_curve(inputs: dict, points: int = 25) -> pd.DataFrame:
    base_volume = max(float(inputs.get("volume", 0)), 1.0)
    volumes = np.unique(
        np.maximum(np.linspace(base_volume * 0.4, base_volume * 1.6, points).astype(int), 1)
    )
    rows = []
    for volume in volumes:
        scenario = dict(inputs)
        scenario["volume"] = int(volume)
        result = simulate_night_profit(scenario)
        rows.append({"volume": int(volume), "total_cm": result["total_cm"], "cm_per_order": result["cm_per_order"]})
    return pd.DataFrame(rows)


def simulator_tornado(inputs: dict, pct: float = 0.10) -> pd.DataFrame:
    base = simulate_night_profit(inputs)["total_cm"]
    rows = []
    for label, key in SIMULATOR_DRIVERS:
        low_inputs = dict(inputs)
        high_inputs = dict(inputs)
        low_inputs[key] = float(inputs.get(key, 0.0)) * (1 - pct)
        high_inputs[key] = float(inputs.get(key, 0.0)) * (1 + pct)
        low_cm = simulate_night_profit(low_inputs)["total_cm"]
        high_cm = simulate_night_profit(high_inputs)["total_cm"]
        rows.append(
            {
                "driver": label,
                "low_cm": low_cm,
                "high_cm": high_cm,
                "low_delta": low_cm - base,
                "high_delta": high_cm - base,
                "swing": abs(high_cm - low_cm),
            }
        )
    return pd.DataFrame(rows).sort_values("swing", ascending=True).reset_index(drop=True)


def default_simulator_inputs(aggregates: dict) -> dict:
    row = aggregates["simulator_defaults"].iloc[0]
    return {
        "volume": int(row["volume"]),
        "net_aov": float(row["net_aov"]),
        "gross_margin_pct": float(row["gross_margin_pct"]),
        "delivery_fee": float(row["delivery_fee"]),
        "rider_cost": float(row["rider_cost"]),
        "packaging_cost": float(row["packaging_cost"]),
        "fixed_cost": float(row["fixed_cost"]),
        "observed_gmv": float(row["observed_gmv"]),
        "observed_aov": float(row["observed_aov"]),
        "observed_cm": float(row["observed_cm"]),
        "observed_cm_per_order": float(row["observed_cm_per_order"]),
    }
