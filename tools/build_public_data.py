"""Build the public aggregate dataset from verified Markdown reports.

This script deliberately reads ONLY aggregated artefacts:
  reports/business_analysis_report.md
  reports/experiment_analysis_report.md
  reports/forecast_report.md
  reports/answer_table.csv

It never opens data/raw or data/processed, and it writes only to data_public/.

Run from the public project root:

    python tools/build_public_data.py
"""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
OUT = ROOT / "data_public"


def parse_markdown_tables(text: str) -> list[pd.DataFrame]:
    """Return every GitHub-style Markdown table in ``text``."""
    lines = text.splitlines()
    tables: list[pd.DataFrame] = []
    index = 0
    separator = re.compile(r"^\|?[\s:\-|]+\|?$")
    while index < len(lines) - 1:
        line = lines[index].strip()
        nxt = lines[index + 1].strip()
        if line.startswith("|") and separator.match(nxt) and "-" in nxt:
            header = [cell.strip() for cell in line.strip("|").split("|")]
            rows = []
            cursor = index + 2
            while cursor < len(lines) and lines[cursor].strip().startswith("|"):
                cells = [cell.strip() for cell in lines[cursor].strip().strip("|").split("|")]
                if len(cells) == len(header):
                    rows.append(cells)
                cursor += 1
            tables.append(pd.DataFrame(rows, columns=header))
            index = cursor
        else:
            index += 1
    return tables


def find_table(tables: list[pd.DataFrame], required: list[str]) -> pd.DataFrame:
    for table in tables:
        if set(required) <= set(table.columns):
            return table.copy()
    raise KeyError(f"no Markdown table with columns {required}")


def number(value) -> float:
    if value is None:
        return np.nan
    text = str(value).strip()
    if text.lower() in {"", "n/a", "na", "nan", "none", "-"}:
        return np.nan
    text = text.replace("\u2212", "-")
    # Extract the numeric token instead of passing the whole cell to float().
    # This keeps sentence-ending punctuation (e.g. "0.492489.") out of the value.
    match = re.search(r"[-+]?\d[\d,]*(?:\.\d+)?(?:[eE][-+]?\d+)?", text)
    if not match:
        return np.nan
    try:
        return float(match.group(0).replace(",", ""))
    except ValueError:
        return np.nan


def interval(value) -> tuple[float, float]:
    text = str(value).strip().strip("[]")
    text = re.sub(r",(?=\d{3}(?:\D|$))", "", text)
    parts = [part.strip() for part in text.split(",")]
    if len(parts) != 2:
        return np.nan, np.nan
    return number(parts[0]), number(parts[1])


def numeric_columns(frame: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    for column in columns:
        frame[column] = frame[column].map(number)
    return frame


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    business = parse_markdown_tables((REPORTS / "business_analysis_report.md").read_text(encoding="utf-8"))
    experiment = parse_markdown_tables(
        (REPORTS / "experiment_analysis_report.md").read_text(encoding="utf-8")
    )
    forecast = parse_markdown_tables((REPORTS / "forecast_report.md").read_text(encoding="utf-8"))

    # ---- unit economics, from the Phase 2 business report ----------------
    night_day = find_table(
        business,
        ["period", "orders", "gmv", "discount", "net_goods_revenue", "delivery_fee",
         "rider_cost", "packaging_cost", "night_store_cost", "contribution_margin", "cm_per_order"],
    )
    numeric_columns(
        night_day,
        ["orders", "gmv", "discount", "net_goods_revenue", "delivery_fee", "rider_cost",
         "packaging_cost", "night_store_cost", "contribution_margin", "cm_per_order"],
    )
    night_day.sort_values("period").to_csv(OUT / "ue_night_day.csv", index=False)

    hour = find_table(
        business, ["hour_ist", "orders", "gmv", "rider_cost", "night_store_cost",
                   "contribution_margin", "cm_per_order"],
    )
    numeric_columns(
        hour, ["hour_ist", "orders", "gmv", "rider_cost", "night_store_cost",
               "contribution_margin", "cm_per_order"],
    )
    hour["hour_ist"] = hour["hour_ist"].astype(int)
    hour.sort_values("hour_ist").to_csv(OUT / "ue_hour.csv", index=False)

    city = find_table(
        business, ["city", "orders", "gmv", "delivery_fee", "rider_cost", "packaging_cost",
                   "night_store_cost", "contribution_margin", "cm_per_order"],
    )
    numeric_columns(
        city, ["orders", "gmv", "delivery_fee", "rider_cost", "packaging_cost",
               "night_store_cost", "contribution_margin", "cm_per_order"],
    )
    city.sort_values("city").to_csv(OUT / "ue_city.csv", index=False)

    city_band = find_table(business, ["city", "hour_band", "orders", "contribution_margin", "cm_per_order"])
    numeric_columns(city_band, ["orders", "contribution_margin", "cm_per_order"])
    city_band.sort_values(["city", "hour_band"]).to_csv(OUT / "ue_city_band.csv", index=False)

    # ---- experiment, from the Phase 2 experiment report ------------------
    balance = find_table(experiment, ["metric", "control", "free_delivery", "difference", "smd", "p_value", "test"])
    numeric_columns(balance, ["control", "free_delivery", "difference", "smd", "p_value"])
    balance.to_csv(OUT / "experiment_balance.csv", index=False)

    metrics = find_table(
        experiment, ["Metric", "Unit", "Control", "Free delivery", "Difference", "Lift",
                     "95% CI for lift", "95% CI for difference", "p-value", "Test"],
    )
    metrics = metrics.rename(
        columns={
            "Metric": "metric", "Unit": "unit", "Control": "control",
            "Free delivery": "free_delivery", "Difference": "difference",
            "Lift": "lift_pct", "95% CI for lift": "lift_ci",
            "95% CI for difference": "diff_ci", "p-value": "p_value", "Test": "test",
        }
    )
    numeric_columns(metrics, ["control", "free_delivery", "difference", "lift_pct", "p_value"])
    metrics[["lift_ci_low", "lift_ci_high"]] = metrics["lift_ci"].map(interval).apply(pd.Series)
    metrics[["diff_ci_low", "diff_ci_high"]] = metrics["diff_ci"].map(interval).apply(pd.Series)
    metrics.drop(columns=["lift_ci", "diff_ci"]).to_csv(OUT / "experiment_metrics.csv", index=False)

    frequency = find_table(
        experiment, ["experiment_group", "users_0", "users_1", "users_2", "users_3plus",
                     "mean_per_assigned_user", "mean_per_night_customer"],
    )
    numeric_columns(
        frequency, ["users_0", "users_1", "users_2", "users_3plus",
                    "mean_per_assigned_user", "mean_per_night_customer"],
    )
    frequency.to_csv(OUT / "experiment_frequency.csv", index=False)

    weekly = find_table(
        experiment, ["week_start", "control", "free_delivery", "lift_pct",
                     "cumulative_control", "cumulative_free_delivery",
                     "cumulative_lift_pct", "days_covered"],
    )
    numeric_columns(
        weekly, ["control", "free_delivery", "lift_pct", "cumulative_control",
                 "cumulative_free_delivery", "cumulative_lift_pct", "days_covered"],
    )
    weekly.to_csv(OUT / "experiment_weekly.csv", index=False)

    experiment_text = (REPORTS / "experiment_analysis_report.md").read_text(encoding="utf-8")
    city_match = re.search(r"City distribution chi-square: chi2 = ([\d.]+), p = ([\d.]+)", experiment_text)
    freq_match = re.search(r"Frequency distribution chi-square.*?: chi2 = ([\d.]+), p = ([\d.eE+-]+)", experiment_text)
    tests = pd.DataFrame(
        [
            {"test": "city_distribution_chi_square", "statistic": number(city_match.group(1)), "p_value": number(city_match.group(2))},
            {"test": "night_frequency_chi_square", "statistic": number(freq_match.group(1)), "p_value": number(freq_match.group(2))},
        ]
    )
    tests.to_csv(OUT / "experiment_tests.csv", index=False)

    # ---- forecast, from the Phase 4 forecast report ----------------------
    history = find_table(forecast, ["Week starting", "Night orders"]).rename(
        columns={"Week starting": "week_start", "Night orders": "actual_orders"}
    )
    history["actual_orders"] = history["actual_orders"].map(number)
    history["record_type"] = "history"
    for column in ["point_forecast", "lower_80", "upper_80", "lower_95", "upper_95"]:
        history[column] = np.nan
    future = find_table(forecast, ["Week starting", "Point forecast", "80% interval", "95% interval"]).rename(
        columns={"Week starting": "week_start", "Point forecast": "point_forecast"}
    )
    future["point_forecast"] = future["point_forecast"].map(number)
    future[["lower_80", "upper_80"]] = future["80% interval"].map(interval).apply(pd.Series)
    future[["lower_95", "upper_95"]] = future["95% interval"].map(interval).apply(pd.Series)
    future["record_type"] = "forecast"
    future["actual_orders"] = np.nan
    combined = pd.concat(
        [
            history[["record_type", "week_start", "actual_orders", "point_forecast", "lower_80", "upper_80", "lower_95", "upper_95"]],
            future[["record_type", "week_start", "actual_orders", "point_forecast", "lower_80", "upper_80", "lower_95", "upper_95"]],
        ],
        ignore_index=True,
    )
    combined.to_csv(OUT / "forecast.csv", index=False)

    # ---- simulator defaults, from the verified night aggregates ---------
    night = night_day[night_day["period"] == "night"].iloc[0]
    defaults = pd.DataFrame(
        [
            {
                "volume": int(night["orders"]),
                "net_aov": night["gmv"] / night["orders"] - night["discount"] / night["orders"],
                "gross_margin_pct": 22.0,
                "delivery_fee": night["delivery_fee"] / night["orders"],
                "rider_cost": night["rider_cost"] / night["orders"],
                "packaging_cost": night["packaging_cost"] / night["orders"],
                "fixed_cost": night["night_store_cost"],
                "observed_gmv": night["gmv"],
                "observed_aov": night["gmv"] / night["orders"],
                "observed_cm": night["contribution_margin"],
                "observed_cm_per_order": night["cm_per_order"],
            }
        ]
    )
    defaults.to_csv(OUT / "simulator_defaults.csv", index=False)

    files = sorted(p.name for p in OUT.glob("*.csv"))
    print(f"Wrote {len(files)} aggregate files to {OUT}:")
    for name in files:
        print(f"  {name}: {len(pd.read_csv(OUT / name)):,} rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
