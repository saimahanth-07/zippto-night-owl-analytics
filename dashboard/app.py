"""Zippto Night Owl Analytics - public aggregate-only Streamlit dashboard.

Run from the public project root:

    streamlit run dashboard/app.py

It reads only verified aggregate tables in data_public/ plus the aggregate answer
table and SQL text. No customer-level records are included.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st

try:  # streamlit run dashboard/app.py
    import charts
    import components as ui
    from queries import (
        answer_rows,
        answer_value,
        city_performance,
        default_simulator_inputs,
        experiment_metric,
        forecast_frames,
        load_public_data,
        simulate_night_profit,
        simulator_tornado,
        simulator_volume_curve,
    )
except ImportError:  # imported as a package in tests
    from dashboard import charts
    from dashboard import components as ui
    from dashboard.queries import (
        answer_rows,
        answer_value,
        city_performance,
        default_simulator_inputs,
        experiment_metric,
        forecast_frames,
        load_public_data,
        simulate_night_profit,
        simulator_tornado,
        simulator_volume_curve,
    )

PAGES = [
    "Executive Overview",
    "Business Questions",
    "Unit Economics",
    "City Performance",
    "Experiment Analysis",
    "Forecast",
    "Simulator",
]


def sidebar() -> str:
    ui.brand_block(st.sidebar)
    page = st.sidebar.radio("Navigate", PAGES, label_visibility="collapsed")
    st.sidebar.markdown("---")
    st.sidebar.markdown("#### Public aggregate release")
    st.sidebar.caption(
        "This release contains verified aggregate results only. No customer-level records are included."
    )
    ui.pills(
        ["Aggregate reports", "SQL included", "Simulator included"],
        ["No city/week/hour/group filters", "No drill-down records", "No customer-level recomputation"],
        container=st.sidebar,
    )
    return page


def page_executive(data: dict) -> None:
    ui.page_header(
        "Executive Overview",
        "Verified full-period aggregates for Zippto night delivery. Interactive filters and drill-downs are unavailable in this public release.",
    )
    answers = data["answer_table"]
    aggregates = data["aggregates"]
    night_day = aggregates["ue_night_day"]
    city = city_performance(aggregates, answers)
    net_total = answer_rows(answers, "Q2")["value"].sum()

    ui.kpi_grid(
        [
            {"label": "Delivered orders", "value": ui.fmt_int(answer_value(answers, "Q1")), "help": "Cleaned, 16 weeks"},
            {"label": "Net GMV since launch", "value": ui.fmt_inr(net_total, compact=True), "help": "Delivered GMV + refunds"},
            {"label": "Night order share", "value": ui.fmt_pct(answer_value(answers, "Q3")), "help": "Of post-launch orders"},
            {"label": "AOV night", "value": ui.fmt_inr(answer_value(answers, "Q4", "night")), "help": f"Day {ui.fmt_inr(answer_value(answers, 'Q4', 'day'))}"},
            {"label": "On-time night", "value": ui.fmt_pct(answer_value(answers, "Q5", "night")), "help": f"Day {ui.fmt_pct(answer_value(answers, 'Q5', 'day'))}"},
            {"label": "CM / order night", "value": ui.fmt_inr(answer_value(answers, "Q6", "night")), "help": f"Day {ui.fmt_inr(answer_value(answers, 'Q6', 'day'))}"},
            {"label": "Night repeat rate", "value": ui.fmt_pct(answer_value(answers, "Q8")), "help": "Night customers with 2+ orders"},
            {"label": "Refund rate night", "value": ui.fmt_pct(answer_value(answers, "Q9", "night")), "help": f"Day {ui.fmt_pct(answer_value(answers, 'Q9', 'day'))}"},
        ]
    )
    left, right = st.columns(2)
    with left:
        st.plotly_chart(
            charts.night_day_metric(night_day, "cm_per_order", "Contribution margin per order", "INR"),
            width="stretch",
            config={"displayModeBar": False},
        )
    with right:
        st.plotly_chart(
            charts.city_net_gmv(city),
            width="stretch",
            config={"displayModeBar": False},
        )
    ui.insight(
        "Night delivery has stronger on-time performance but a negative contribution margin. "
        "The night store fixed cost and higher night rider cost outweigh the lower night basket.",
        "warn",
    )
    ui.insight(
        "All values are full-period verified aggregates. Filtering by city, week, hour band or experiment group is not "
        "supported here because it requires the withheld customer-level dataset.",
        "info",
    )


def page_questions(data: dict) -> None:
    ui.page_header(
        "Business Questions",
        "All 12 verified answers with units, denominators and the SQL that produced them. Values are full-period aggregates.",
        eyebrow="Aggregated answers",
    )
    answers = data["answer_table"].copy()
    answers["question_id"] = answers["question_id"].astype(str)
    ui.insight(
        "These are the verified Phase 2 answers. They are not recalculated in this public release because the "
        "customer-level dataset is withheld.",
        "info",
    )
    for question_id in sorted(answers["question_id"].unique(), key=lambda q: int(q[1:])):
        subset = answers[answers["question_id"] == question_id]
        with st.expander(f"{question_id} - {subset['question'].iloc[0]}", expanded=question_id == "Q1"):
            display = subset[
                ["metric", "group", "value", "unit", "numerator", "denominator", "rank", "match", "definition"]
            ].rename(
                columns={
                    "metric": "Metric",
                    "group": "Group",
                    "value": "Value",
                    "unit": "Unit",
                    "numerator": "Numerator",
                    "denominator": "Denominator",
                    "rank": "Rank",
                    "match": "SQL = Python",
                    "definition": "Definition",
                }
            )
            ui.data_table(display, height=170)
            for sql_id in subset["sql_query_id"].dropna().unique():
                st.caption(f"SQL query: `{sql_id}`")
                text = data["sql_blocks"].get(sql_id)
                if text:
                    st.code(text, language="sql")
    st.download_button(
        "Download answer table",
        data=answers.to_csv(index=False).encode("utf-8"),
        file_name="zippto_answer_table.csv",
        mime="text/csv",
    )


def page_unit_economics(data: dict) -> None:
    ui.page_header(
        "Unit Economics",
        "The verified contribution-margin calculation: net goods revenue, delivery fee, rider, packaging and allocated night store cost.",
    )
    aggregates = data["aggregates"]
    night_day = aggregates["ue_night_day"]
    rows = night_day.set_index("period")
    ui.kpi_grid(
        [
            {"label": "Night CM / order", "value": ui.fmt_inr(rows.loc["night", "cm_per_order"]), "help": "Includes night store cost"},
            {"label": "Day CM / order", "value": ui.fmt_inr(rows.loc["day", "cm_per_order"]), "help": "No night store cost"},
            {"label": "Night CM", "value": ui.fmt_inr(rows.loc["night", "contribution_margin"], compact=True), "help": f"{int(rows.loc['night', 'orders']):,} orders"},
            {"label": "Day CM", "value": ui.fmt_inr(rows.loc["day", "contribution_margin"], compact=True), "help": f"{int(rows.loc['day', 'orders']):,} orders"},
        ]
    )
    left, right = st.columns(2)
    with left:
        st.plotly_chart(charts.waterfall(rows.loc["night"], "night"), width="stretch", config={"displayModeBar": False})
    with right:
        st.plotly_chart(charts.waterfall(rows.loc["day"], "day"), width="stretch", config={"displayModeBar": False})
    ui.section("Full calculation table", "Aggregated from the verified business-analysis report")
    ui.data_table(night_day, height=200)
    left, right = st.columns(2)
    with left:
        st.plotly_chart(charts.hour_cm(aggregates["ue_hour"]), width="stretch", config={"displayModeBar": False})
    with right:
        st.plotly_chart(charts.city_cm(aggregates["ue_city"]), width="stretch", config={"displayModeBar": False})
    ui.section("City and hour band", "Night is the only band with negative per-order margin")
    st.plotly_chart(charts.city_band_heatmap(aggregates["ue_city_band"]), width="stretch", config={"displayModeBar": False})


def page_city(data: dict) -> None:
    ui.page_header(
        "City Performance",
        "City-level aggregates: net GMV, orders, AOV, contribution margin and night mix.",
    )
    city = city_performance(data["aggregates"], data["answer_table"])
    ui.kpi_grid(
        [
            {"label": "Top city by net GMV", "value": city.iloc[0]["city"], "help": ui.fmt_inr(city.iloc[0]["net_gmv"])},
            {"label": "Best CM / order", "value": city.sort_values("cm_per_order", ascending=False).iloc[0]["city"], "help": ui.fmt_inr(city.sort_values("cm_per_order", ascending=False).iloc[0]["cm_per_order"])},
            {"label": "Highest night share", "value": city.sort_values("night_share_pct", ascending=False).iloc[0]["city"], "help": ui.fmt_pct(city.sort_values("night_share_pct", ascending=False).iloc[0]["night_share_pct"])},
            {"label": "Most negative night CM", "value": city.sort_values("night_cm_per_order").iloc[0]["city"], "help": ui.fmt_inr(city.sort_values("night_cm_per_order").iloc[0]["night_cm_per_order"])},
        ]
    )
    display = city.rename(
        columns={
            "city": "City",
            "orders": "Orders",
            "gmv": "GMV",
            "aov": "AOV",
            "cm_per_order": "CM/order",
            "night_orders": "Night orders",
            "night_share_pct": "Night share %",
            "night_cm_per_order": "Night CM/order",
            "net_gmv": "Net GMV",
            "net_gmv_rank": "Net GMV rank",
        }
    )
    ui.data_table(display, height=220)
    left, right = st.columns(2)
    with left:
        st.plotly_chart(charts.city_net_gmv(city), width="stretch", config={"displayModeBar": False})
    with right:
        st.plotly_chart(charts.city_cm(city), width="stretch", config={"displayModeBar": False})
    ui.insight(
        "Hyderabad and Gurugram have the most negative night CM per order despite similar per-order economics before "
        "the fixed store cost: their night volume is lower, so each order carries a larger share of the INR 524,400 city pool.",
        "warn",
    )


def page_experiment(data: dict) -> None:
    ui.page_header(
        "Experiment Analysis",
        "Verified group-level results from the customer-level free-delivery experiment. Denominators are assigned users.",
    )
    aggregates = data["aggregates"]
    metrics = aggregates["experiment_metrics"]
    tests = aggregates["experiment_tests"].set_index("test")
    ui.kpi_grid(
        [
            {"label": "Night conversion", "value": ui.fmt_pct(100 * (experiment_metric(aggregates, "Night conversion")["free_delivery"] if experiment_metric(aggregates, "Night conversion") is not None else np.nan)), "help": "Free delivery"},
            {"label": "Orders / user", "value": ui.fmt_num(experiment_metric(aggregates, "Night orders per assigned user")["free_delivery"], 4), "help": "Free delivery"},
            {"label": "Night AOV", "value": ui.fmt_inr(experiment_metric(aggregates, "Night AOV")["free_delivery"]), "help": "Free delivery"},
            {"label": "Night repeat rate", "value": ui.fmt_pct(100 * experiment_metric(aggregates, "Night repeat rate")["free_delivery"] if experiment_metric(aggregates, "Night repeat rate") is not None else np.nan), "help": "Free delivery"},
        ]
    )
    left, right = st.columns(2)
    with left:
        st.plotly_chart(charts.experiment_metric(metrics, "Night conversion", "Night conversion", "%"), width="stretch", config={"displayModeBar": False})
    with right:
        st.plotly_chart(charts.experiment_metric(metrics, "Night orders per assigned user", "Night orders per assigned user", "orders/user"), width="stretch", config={"displayModeBar": False})
    ui.section("Primary metrics", "Two-sided tests; 95% CI for the difference")
    display = metrics.rename(
        columns={
            "metric": "Metric",
            "unit": "Unit",
            "control": "Control",
            "free_delivery": "Free delivery",
            "difference": "Difference",
            "lift_pct": "Lift %",
            "lift_ci_low": "Lift CI low",
            "lift_ci_high": "Lift CI high",
            "diff_ci_low": "Diff CI low",
            "diff_ci_high": "Diff CI high",
            "p_value": "p-value",
            "test": "Test",
        }
    )
    ui.data_table(display, height=280)
    ui.insight(
        f"Frequency changed materially, but conversion did not: the city balance chi-square p is "
        f"{tests.loc['city_distribution_chi_square', 'p_value']:.4f} and the night-frequency distribution p is "
        f"{tests.loc['night_frequency_chi_square', 'p_value']:.3g}.",
        "info",
    )
    left, right = st.columns(2)
    with left:
        st.plotly_chart(charts.experiment_frequency(aggregates["experiment_frequency"]), width="stretch", config={"displayModeBar": False})
    with right:
        st.plotly_chart(charts.weekly_novelty(aggregates["experiment_weekly"]), width="stretch", config={"displayModeBar": False})
    ui.section("Randomisation balance", "Pre-launch characteristics; |SMD| < 0.04 on every row")
    ui.data_table(
        aggregates["experiment_balance"].rename(
            columns={
                "metric": "Metric",
                "control": "Control",
                "free_delivery": "Free delivery",
                "difference": "Difference",
                "smd": "SMD",
                "p_value": "p-value",
                "test": "Test",
            }
        ),
        height=240,
    )
    ui.insight(
        "The experiment increased order frequency and repeat rate, left AOV flat, and reduced contribution margin per "
        "assigned user because the delivery fee was waived. Weekly lift decays, so the effect should not be extrapolated.",
        "warn",
    )


def page_forecast(data: dict) -> None:
    ui.page_header(
        "Forecast",
        "Four-week night-demand planning range. The naive baseline was selected after a chronological holdout; this is not a guarantee.",
    )
    history, future = forecast_frames(data["aggregates"])
    st.plotly_chart(charts.forecast_chart(history, future), width="stretch", config={"displayModeBar": False})
    ui.section("Weekly forecast", "Point estimate with 80% and 95% residual-based intervals")
    display = future.rename(
        columns={
            "week_start": "Week starting",
            "point_forecast": "Point forecast",
            "lower_80": "80% low",
            "upper_80": "80% high",
            "lower_95": "95% low",
            "upper_95": "95% high",
        }
    )[["Week starting", "Point forecast", "80% low", "80% high", "95% low", "95% high"]]
    ui.data_table(display, height=220)
    ui.insight(
        "The series has only eight complete post-launch weeks. Intervals reflect residual noise, not model-selection or "
        "structural-change uncertainty; the free-delivery experiment and future pricing are not modelled.",
        "warn",
    )
    with st.expander("Read the full forecast report", expanded=False):
        st.markdown((Path(__file__).resolve().parents[1] / "reports" / "forecast_report.md").read_text(encoding="utf-8"))


def page_simulator(data: dict) -> None:
    ui.page_header(
        "Simulator",
        "A deterministic planning calculator. Your assumptions are shown separately from the verified observed aggregates.",
    )
    observed = default_simulator_inputs(data["aggregates"])
    ui.section("Observed historical night economics", "Verified aggregates - read-only")
    ui.kpi_grid(
        [
            {"label": "Night orders", "value": ui.fmt_int(observed["volume"]), "help": "Full period"},
            {"label": "AOV (GMV)", "value": ui.fmt_inr(observed["observed_aov"]), "help": "Mean delivered GMV"},
            {"label": "Net AOV", "value": ui.fmt_inr(observed["net_aov"]), "help": "GMV minus discount"},
            {"label": "Actual CM / order", "value": ui.fmt_inr(observed["observed_cm_per_order"]), "help": ui.fmt_inr(observed["observed_cm"])},
        ]
    )
    ui.section("Your assumptions", "These never overwrite historical results")
    defaults = {
        "pub_volume": observed["volume"],
        "pub_net_aov": observed["net_aov"],
        "pub_margin": observed["gross_margin_pct"],
        "pub_fee": observed["delivery_fee"],
        "pub_rider": observed["rider_cost"],
        "pub_packaging": observed["packaging_cost"],
        "pub_fixed": observed["fixed_cost"],
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value
    if st.button("Reset assumptions to observed values"):
        for key, value in defaults.items():
            st.session_state[key] = value

    col1, col2, col3, col4 = st.columns(4)
    with col1:
        volume = st.number_input("Night order volume", min_value=0, step=100, key="pub_volume")
        net_aov = st.number_input("Net order value (GMV - discount), INR", min_value=0.0, step=10.0, key="pub_net_aov")
    with col2:
        margin = st.slider("Gross margin on goods (%)", 0.0, 60.0, step=0.5, key="pub_margin")
        fee = st.number_input("Delivery fee per order, INR", min_value=0.0, max_value=100.0, step=1.0, key="pub_fee")
    with col3:
        rider = st.number_input("Rider cost per order, INR", min_value=0.0, max_value=200.0, step=1.0, key="pub_rider")
        packaging = st.number_input("Packaging per order, INR", min_value=0.0, max_value=50.0, step=1.0, key="pub_packaging")
    with col4:
        fixed = st.number_input("Fixed night store cost, INR", min_value=0.0, max_value=5_000_000.0, step=50_000.0, key="pub_fixed")

    inputs = {
        "volume": int(volume),
        "net_aov": float(net_aov),
        "gross_margin_pct": float(margin),
        "delivery_fee": float(fee),
        "rider_cost": float(rider),
        "packaging_cost": float(packaging),
        "fixed_cost": float(fixed),
    }
    result = simulate_night_profit(inputs)
    ui.section("Simulated outcome", "User assumptions, not historical results")
    ui.kpi_grid(
        [
            {"label": "Revenue", "value": ui.fmt_inr(result["total_revenue"], compact=True), "help": "Net goods + fees"},
            {"label": "Variable costs", "value": ui.fmt_inr(result["variable_costs"], compact=True), "help": "Rider + packaging"},
            {"label": "Fixed costs", "value": ui.fmt_inr(result["fixed_costs"], compact=True), "help": "Store pool"},
            {"label": "Total CM", "value": ui.fmt_inr(result["total_cm"], compact=True), "help": "Revenue - costs"},
            {"label": "CM / order", "value": ui.fmt_inr(result["cm_per_order"]), "help": "After all costs"},
            {"label": "Break-even volume", "value": ui.fmt_int(result["break_even_volume"]) if result["break_even_volume"] is not None else "Not reachable", "help": "Fixed / per-order contribution"},
            {"label": "Safety margin", "value": ui.fmt_pct(result["safety_margin_pct"]) if result["safety_margin_pct"] is not None else "n/a", "help": "Above/below break-even"},
        ]
    )
    if result["break_even_volume"] is None:
        ui.insight("No break-even volume exists at these assumptions: each order loses money before fixed costs.", "bad")
    else:
        ui.insight(
            f"Each order contributes <b>{ui.fmt_inr(result['per_order_before_fixed'])}</b> before fixed costs. "
            f"Break-even is <b>{result['break_even_volume']:,.0f}</b> orders versus the simulated "
            f"<b>{result['volume']:,.0f}</b> ({ui.fmt_pct(result['safety_margin_pct'])} safety margin).",
            "good" if result["total_cm"] >= 0 else "warn",
        )
    left, right = st.columns(2)
    with left:
        st.plotly_chart(charts.simulator_volume(simulator_volume_curve(inputs), result["break_even_volume"]), width="stretch", config={"displayModeBar": False})
    with right:
        st.plotly_chart(charts.simulator_tornado(simulator_tornado(inputs)), width="stretch", config={"displayModeBar": False})
    ui.insight("This is a deterministic calculator, not a demand forecast. It does not estimate how customers respond to price or fee changes.", "info")


PAGE_FUNCTIONS = {
    "Executive Overview": page_executive,
    "Business Questions": page_questions,
    "Unit Economics": page_unit_economics,
    "City Performance": page_city,
    "Experiment Analysis": page_experiment,
    "Forecast": page_forecast,
    "Simulator": page_simulator,
}


def main() -> None:
    st.set_page_config(page_title="Zippto Night Owl - Public Analytics", page_icon="🦉", layout="wide", initial_sidebar_state="expanded")
    ui.inject_theme()
    data = load_public_data()
    page = sidebar()
    PAGE_FUNCTIONS[page](data)
    ui.footer(data["refresh_ts"])


main()
