"""Zippto Night Owl Analytics - public aggregate-only Streamlit dashboard.

Run from the public project root:

    streamlit run dashboard/app.py

It reads only verified aggregate tables in data_public/ plus the aggregate answer
table and SQL text. No customer-level records are included.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import streamlit as st

try:  # streamlit run dashboard/app.py
    import charts
    from ask_data import answer_question
    import components as ui
    from queries import (
        FILTER_AVAILABILITY,
        answer_rows,
        answer_value,
        city_performance,
        default_simulator_inputs,
        experiment_metric,
        filter_by_city,
        filter_by_hour,
        filter_by_hour_band,
        filter_by_period,
        filter_by_weeks,
        forecast_frames,
        load_public_data,
        m5_scorecard,
        melt_group_columns,
        simulate_night_profit,
        simulator_tornado,
        simulator_volume_curve,
    )
except ImportError:  # imported as a package in tests
    from dashboard import charts
    from dashboard.ask_data import answer_question
    from dashboard import components as ui
    from dashboard.queries import (
        FILTER_AVAILABILITY,
        answer_rows,
        answer_value,
        city_performance,
        default_simulator_inputs,
        experiment_metric,
        filter_by_city,
        filter_by_hour,
        filter_by_hour_band,
        filter_by_period,
        filter_by_weeks,
        forecast_frames,
        load_public_data,
        m5_scorecard,
        melt_group_columns,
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
    "Bonus: Night vs Day Customers",
    "Forecast",
    "Simulator",
    "Ask Data",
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
        ["Page-scoped filters", "Aggregate reports", "Simulator included"],
        ["No global filter bar", "No drill-down records", "No customer-level recomputation"],
        container=st.sidebar,
    )
    with st.sidebar.expander("Filter availability", expanded=False):
        st.caption(
            "Filters are page-scoped: each one is shown only where the aggregate table has the exact "
            "dimension. There is no global filter bar."
        )
        st.dataframe(
            pd.DataFrame(FILTER_AVAILABILITY),
            hide_index=True,
            width="stretch",
        )
    return page


def page_executive(data: dict) -> None:
    ui.page_header(
        "Executive Overview",
        "Verified full-period aggregates for Zippto night delivery. The only filter on this page is a city selector for the city chart.",
    )

    answers = data["answer_table"]
    aggregates = data["aggregates"]
    night_day = aggregates["ue_night_day"]

    # Add verified AOV and on-time values from the answer table to the chart frame.
    chart_frame = night_day.copy()
    chart_frame["aov"] = chart_frame["period"].str.lower().map({
        "night": answer_value(answers, "Q4", "night"),
        "day": answer_value(answers, "Q4", "day"),
    })
    chart_frame["on_time_pct"] = chart_frame["period"].str.lower().map({
        "night": answer_value(answers, "Q5", "night"),
        "day": answer_value(answers, "Q5", "day"),
    })

    city = city_performance(aggregates, answers)
    net_total = answer_rows(answers, "Q2")["value"].sum()

    ui.kpi_grid(
        [
            {"label": "Delivered orders", "value": ui.fmt_int(answer_value(answers, "Q1")), "help": "Cleaned, 16 weeks", "tone": "neutral"},
            {"label": "Net GMV since launch", "value": ui.fmt_inr(net_total, compact=True), "help": "Delivered GMV + refunds", "tone": "good"},
            {"label": "Night order share", "value": ui.fmt_pct(answer_value(answers, "Q3")), "help": "Of post-launch orders", "tone": "neutral"},
            {"label": "AOV night", "value": ui.fmt_inr(answer_value(answers, "Q4", "night")), "help": f"Day {ui.fmt_inr(answer_value(answers, 'Q4', 'day'))}", "tone": "warn"},
            {"label": "On-time night", "value": ui.fmt_pct(answer_value(answers, "Q5", "night")), "help": f"Day {ui.fmt_pct(answer_value(answers, 'Q5', 'day'))}", "tone": "good"},
            {"label": "CM / order night", "value": ui.fmt_inr(answer_value(answers, "Q6", "night")), "help": f"Day {ui.fmt_inr(answer_value(answers, 'Q6', 'day'))}", "tone": "bad"},
            {"label": "Night repeat rate", "value": ui.fmt_pct(answer_value(answers, "Q8")), "help": "Night customers with 2+ orders", "tone": "good"},
            {"label": "Refund rate night", "value": ui.fmt_pct(answer_value(answers, "Q9", "night")), "help": f"Day {ui.fmt_pct(answer_value(answers, 'Q9', 'day'))}", "tone": "warn"},
        ]
    )

    ui.section("M5 core metrics", "Orders, GMV, AOV, CM/order, repeat rate and on-time, from verified aggregates")
    ui.data_table(m5_scorecard(aggregates, answers), height=330)

    row1_left, row1_right = st.columns(2)
    with row1_left:
        st.plotly_chart(
            charts.night_day_metric(chart_frame, "orders", "Orders: night vs day", "orders"),
            width="stretch",
            config={"displayModeBar": False},
            key="exec_orders_chart",
        )
    with row1_right:
        st.plotly_chart(
            charts.night_day_metric(chart_frame, "aov", "AOV: night vs day", "INR"),
            width="stretch",
            config={"displayModeBar": False},
            key="exec_aov_chart",
        )

    row2_left, row2_right = st.columns(2)
    with row2_left:
        st.plotly_chart(
            charts.night_day_metric(chart_frame, "on_time_pct", "On-time: night vs day", "%"),
            width="stretch",
            config={"displayModeBar": False},
            key="exec_ontime_chart",
        )
    with row2_right:
        st.plotly_chart(
            charts.night_day_metric(chart_frame, "cm_per_order", "CM per order: night vs day", "INR"),
            width="stretch",
            config={"displayModeBar": False},
            key="exec_cm_chart",
        )

    ui.section("City concentration", "Net GMV by city; the selector is scoped to this chart only")
    city_options = sorted(city["city"].tolist())
    selected_cities = st.multiselect(
        "City - city chart only",
        city_options,
        default=city_options,
        key="exec_city",
    )
    st.caption("Scope: this selector changes only the city net-GMV chart. KPIs and the night/day scorecard stay full-period.")
    st.caption(f"Showing {len(selected_cities)} of {len(city_options)} cities in the chart.")
    st.plotly_chart(
        charts.city_net_gmv(filter_by_city(city, selected_cities)),
        width="stretch",
        config={"displayModeBar": False},
        key="exec_city_chart",
    )
    with st.expander("Drill-down: city aggregates for the selected cities", expanded=False):
        city_detail = filter_by_city(city, selected_cities)[
            ["city", "orders", "gmv", "aov", "cm_per_order", "night_orders", "night_share_pct", "night_cm_per_order", "net_gmv"]
        ].rename(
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
            }
        )
        ui.data_table(city_detail, height=240)

    ui.insight(
        "Night delivery has stronger on-time performance but a negative contribution margin. "
        "The night store fixed cost and higher night rider cost outweigh the lower night basket.",
        "warn",
    )
    ui.insight(
        "Only the city chart is filterable on this page. Week, hour and experiment-group filters are not available "
        "because the aggregate tables do not contain those dimensions.",
        "info",
    )


def _format_answer_value(metric, unit, value) -> str:
    if pd.isna(value):
        return ""
    if metric in {"delivered_orders", "duplicate_extra_rows_removed", "raw_utc_timestamp_rows"} or unit in {"orders", "rows"}:
        return f"{int(value):,}"
    if unit in {"INR", "INR/order", "INR/user"}:
        return f"{value:,.2f}"
    return f"{value:,.6f}"


def _format_answer_component(value) -> str:
    if pd.isna(value):
        return ""
    if float(value).is_integer():
        return f"{int(value):,}"
    return f"{value:,.2f}"


def page_questions(data: dict) -> None:
    ui.page_header(
        "Business Questions",
        "All 12 verified answers with units, denominators and the SQL that produced them. Values are full-period aggregates.",
        eyebrow="Aggregated answers",
    )
    answers = data["answer_table"].copy()
    answers["question_id"] = answers["question_id"].astype(str)
    ui.insight(
        "These are the verified Phase 2 answers. No filter widgets are shown on this page: the answers are "
        "full-period and are not recalculated in this public release because the customer-level dataset is withheld.",
        "info",
    )
    for question_id in sorted(answers["question_id"].unique(), key=lambda q: int(q[1:])):
        subset = answers[answers["question_id"] == question_id]
        with st.expander(f"{question_id} - {subset['question'].iloc[0]}", expanded=question_id == "Q1"):
            display = pd.DataFrame(
                {
                    "Metric": subset["metric"],
                    "Group": subset["group"],
                    "Value": [
                        _format_answer_value(metric, unit, value)
                        for metric, unit, value in zip(subset["metric"], subset["unit"], subset["value"])
                    ],
                    "Unit": subset["unit"],
                    "Numerator": subset["numerator"].map(_format_answer_component),
                    "Denominator": subset["denominator"].map(_format_answer_component),
                    "Rank": subset["rank"].map(lambda v: "" if pd.isna(v) else str(int(v))),
                    "SQL = Python": subset["match"],
                    "Definition": subset["definition"],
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
    hours_frame = aggregates["ue_hour"]
    city_frame = aggregates["ue_city"]
    band_frame = aggregates["ue_city_band"]
    rows = night_day.set_index("period")

    ui.kpi_grid(
        [
            {"label": "Night CM / order", "value": ui.fmt_inr(rows.loc["night", "cm_per_order"]), "help": "Includes night store cost", "tone": "bad"},
            {"label": "Day CM / order", "value": ui.fmt_inr(rows.loc["day", "cm_per_order"]), "help": "No night store cost", "tone": "good"},
            {"label": "Night CM", "value": ui.fmt_inr(rows.loc["night", "contribution_margin"], compact=True), "help": f"{int(rows.loc['night', 'orders']):,} orders", "tone": "bad"},
            {"label": "Day CM", "value": ui.fmt_inr(rows.loc["day", "contribution_margin"], compact=True), "help": f"{int(rows.loc['day', 'orders']):,} orders", "tone": "good"},
        ]
    )

    filter_col1, filter_col2, filter_col3, filter_col4 = st.columns(4)
    with filter_col1:
        period_choice = st.selectbox(
            "Day / Night - waterfall and calculation table",
            ["All", "Night", "Day"],
            key="ue_period",
        )
    with filter_col2:
        hour_options = sorted(hours_frame["hour_ist"].astype(int).tolist())
        selected_hours = st.multiselect(
            "Hour - hourly CM chart",
            hour_options,
            default=hour_options,
            key="ue_hours",
        )
    with filter_col3:
        city_options = sorted(city_frame["city"].tolist())
        selected_cities = st.multiselect(
            "City - city table and heatmap",
            city_options,
            default=city_options,
            key="ue_cities",
        )
    with filter_col4:
        band_options = list(dict.fromkeys(band_frame["hour_band"].tolist()))
        selected_bands = st.multiselect(
            "Hour band - city heatmap",
            band_options,
            default=band_options,
            key="ue_bands",
        )
    st.caption(
        "Each selector is scoped to its own visualisation. Week and experiment-group filters are not available on this page."
    )
    st.caption(
        f"Hour chart: {len(selected_hours)} of {len(hour_options)} hours | "
        f"City tables: {len(selected_cities)} of {len(city_options)} cities | "
        f"Bands: {len(selected_bands)} of {len(band_options)} | Period: {period_choice}"
    )

    selected_periods = ["Night", "Day"] if period_choice == "All" else [period_choice]
    waterfall_columns = st.columns(len(selected_periods))
    for column, period in zip(waterfall_columns, selected_periods):
        with column:
            st.plotly_chart(
                charts.waterfall(rows.loc[period.lower()], period),
                width="stretch",
                config={"displayModeBar": False},
                key=f"ue_waterfall_{period.lower()}",
            )
    ui.section("Full calculation table", "Transposed for readability; values are unchanged from the verified report")
    period_view = filter_by_period(night_day, period_choice).set_index("period").T
    period_view.columns = [str(column).title() for column in period_view.columns]
    period_view = period_view.reset_index().rename(columns={"index": "Metric"})
    ui.data_table(period_view, height=370)

    ui.section("Hourly margin", "Exact-hour selector; the red band marks 00:00-04:00")
    st.plotly_chart(
        charts.hour_cm(filter_by_hour(hours_frame, selected_hours)),
        width="stretch",
        config={"displayModeBar": False},
        key="ue_hour_chart",
    )

    ui.section("City margin", "City selector applies to the chart and the summary table")
    left, right = st.columns([1.15, 1])
    with left:
        st.plotly_chart(
            charts.city_cm(filter_by_city(city_frame, selected_cities)),
            width="stretch",
            config={"displayModeBar": False},
            key="ue_city_cm_chart",
        )
    with right:
        city_view = filter_by_city(city_frame, selected_cities)[
            ["city", "orders", "cm_per_order", "night_store_cost"]
        ].rename(
            columns={
                "city": "City",
                "orders": "Orders",
                "cm_per_order": "CM/order",
                "night_store_cost": "Night store",
            }
        )
        ui.data_table(city_view, height=350)

    ui.section("City and hour band", "Night is the only band with negative per-order margin")
    st.plotly_chart(
        charts.city_band_heatmap(
            filter_by_hour_band(filter_by_city(band_frame, selected_cities), selected_bands)
        ),
        width="stretch",
        config={"displayModeBar": False},
        key="ue_city_band_heatmap",
    )
    with st.expander("Drill-down: hour rows and city-hour-band rows", expanded=False):
        detail_left, detail_right = st.columns(2)
        with detail_left:
            st.caption("Exact-hour rows in the current hour selection")
            ui.data_table(filter_by_hour(hours_frame, selected_hours), height=320)
        with detail_right:
            st.caption("City-hour-band rows in the current city and band selection")
            ui.data_table(
                filter_by_hour_band(filter_by_city(band_frame, selected_cities), selected_bands),
                height=320,
            )


def page_city(data: dict) -> None:
    ui.page_header(
        "City Performance",
        "City-level aggregates: net GMV, orders, AOV, contribution margin and night mix.",
    )
    city_all = city_performance(data["aggregates"], data["answer_table"])
    city_options = sorted(city_all["city"].tolist())
    selected_cities = st.multiselect(
        "City - this page",
        city_options,
        default=city_options,
        key="city_page",
    )
    band_frame = data["aggregates"]["ue_city_band"]
    band_options = list(dict.fromkeys(band_frame["hour_band"].tolist()))
    selected_bands = st.multiselect(
        "Hour band - city heatmap and drill-down",
        band_options,
        default=band_options,
        key="city_bands",
    )
    st.caption("Scope: city table, both city charts and the city-hour-band heatmap.")
    if not selected_cities:
        st.warning("Select at least one city to display city performance.")
        return
    city = city_all[city_all["city"].isin(selected_cities)].copy()
    st.caption(f"Showing {len(city)} of {len(city_all)} cities | Bands: {len(selected_bands)} of {len(band_options)}.")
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
        st.plotly_chart(charts.city_net_gmv(city), width="stretch", config={"displayModeBar": False}, key="city_net_gmv_chart")
    with right:
        st.plotly_chart(charts.city_cm(city), width="stretch", config={"displayModeBar": False}, key="city_cm_chart")
    ui.insight(
        "Hyderabad and Gurugram have the most negative night CM per order despite similar per-order economics before "
        "the fixed store cost: their night volume is lower, so each order carries a larger share of the INR 524,400 city pool.",
        "warn",
    )
    ui.section("City and hour band", "Filtered to the selected cities and bands; each city's full bands sum to its city orders")
    city_band_filtered = filter_by_hour_band(filter_by_city(band_frame, selected_cities), selected_bands)
    st.plotly_chart(
        charts.city_band_heatmap(city_band_filtered),
        width="stretch",
        config={"displayModeBar": False},
        key="city_band_heatmap",
    )
    with st.expander("Drill-down: city-hour-band table", expanded=False):
        ui.data_table(city_band_filtered, height=320)


def page_experiment(data: dict) -> None:
    ui.page_header(
        "Experiment Analysis",
        "Verified group-level results from the customer-level free-delivery experiment. Denominators are assigned users.",
    )
    aggregates = data["aggregates"]
    metrics = aggregates["experiment_metrics"]
    tests = aggregates["experiment_tests"].set_index("test")
    group_options = ["control", "free_delivery"]
    selected_groups = st.multiselect(
        "Experiment group - snapshot, frequency and weekly chart",
        group_options,
        default=group_options,
        key="exp_groups",
    )
    week_options = aggregates["experiment_weekly"]["week_start"].tolist()
    selected_weeks = st.multiselect(
        "Week - weekly novelty chart and table",
        week_options,
        default=week_options,
        key="exp_weeks",
    )
    st.caption(
        "Scope: group selector affects the group snapshot, frequency table and weekly chart. "
        "Week selector affects the weekly novelty chart/table only. Comparison statistics always keep both groups."
    )
    st.caption(f"Groups: {len(selected_groups)} of 2 | Weeks: {len(selected_weeks)} of {len(week_options)}")
    primary_group = "free_delivery" if "free_delivery" in selected_groups else "control"
    group_label = "Free delivery" if primary_group == "free_delivery" else "Control"

    def metric_row(name):
        return experiment_metric(aggregates, name)

    ui.kpi_grid(
        [
            {"label": "Night conversion", "value": ui.fmt_pct(100 * metric_row("Night conversion")[primary_group]), "help": group_label, "tone": "neutral"},
            {"label": "Orders / user", "value": ui.fmt_num(metric_row("Night orders per assigned user")[primary_group], 4), "help": group_label, "tone": "good"},
            {"label": "Night AOV", "value": ui.fmt_inr(metric_row("Night AOV")[primary_group]), "help": group_label, "tone": "neutral"},
            {"label": "CM / user", "value": ui.fmt_inr(metric_row("Night contribution margin per assigned user")[primary_group]), "help": group_label, "tone": "bad"},
            {"label": "Night repeat rate", "value": ui.fmt_pct(100 * metric_row("Night repeat rate")[primary_group]), "help": group_label, "tone": "good"},
        ]
    )
    left, right = st.columns(2)
    with left:
        st.plotly_chart(
            charts.experiment_metric(
                metrics, "Night conversion", "Night conversion", "%", groups=selected_groups
            ),
            width="stretch",
            config={"displayModeBar": False},
            key="exp_conversion_chart",
        )
    with right:
        st.plotly_chart(
            charts.experiment_metric(
                metrics,
                "Night orders per assigned user",
                "Night orders per assigned user",
                "orders/user",
                groups=selected_groups,
            ),
            width="stretch",
            config={"displayModeBar": False},
            key="exp_orders_chart",
        )
    ui.section("Primary metrics", "Two-sided tests; group values and p-values")
    display = metrics[["metric", "unit", "control", "free_delivery", "difference", "p_value"]].rename(
        columns={
            "metric": "Metric",
            "unit": "Unit",
            "control": "Control",
            "free_delivery": "Free delivery",
            "difference": "Difference",
            "p_value": "p-value",
        }
    )
    ui.data_table(display, height=230)
    ui.section("Effect size and uncertainty", "Lift is n/a where the control baseline is negative or zero")
    uncertainty = pd.DataFrame(
        {
            "Metric": metrics["metric"],
            "Lift %": metrics["lift_pct"].map(lambda v: "n/a" if pd.isna(v) else f"{v:+.2f}%"),
            "95% CI lift": metrics.apply(
                lambda r: "n/a"
                if pd.isna(r["lift_ci_low"])
                else f"[{r['lift_ci_low']:+.2f}%, {r['lift_ci_high']:+.2f}%]",
                axis=1,
            ),
            "95% CI difference": metrics.apply(
                lambda r: f"[{r['diff_ci_low']:+.4f}, {r['diff_ci_high']:+.4f}]", axis=1
            ),
            "Test": metrics["test"],
        }
    )
    ui.data_table(uncertainty, height=230)
    ui.section("Group snapshot", "Wide group columns reshaped to long format; values are unchanged")
    snapshot = melt_group_columns(
        metrics[["metric", "unit", "control", "free_delivery"]],
        id_vars=["metric", "unit"],
    )
    snapshot = snapshot[snapshot["experiment_group"].isin(selected_groups)]
    ui.data_table(
        snapshot.rename(
            columns={
                "metric": "Metric",
                "unit": "Unit",
                "experiment_group": "Group",
                "value": "Value",
            }
        ),
        height=240,
    )
    ui.insight(
        f"Frequency changed materially, but conversion did not: the city balance chi-square p is "
        f"{tests.loc['city_distribution_chi_square', 'p_value']:.4f} and the night-frequency distribution p is "
        f"{tests.loc['night_frequency_chi_square', 'p_value']:.3g}.",
        "info",
    )
    frequency = aggregates["experiment_frequency"]
    weekly = filter_by_weeks(aggregates["experiment_weekly"], selected_weeks)
    left, right = st.columns(2)
    with left:
        st.plotly_chart(
            charts.experiment_frequency(
                frequency[frequency["experiment_group"].isin(selected_groups)]
            ),
            width="stretch",
            config={"displayModeBar": False},
            key="exp_frequency_chart",
        )
    with right:
        st.plotly_chart(
            charts.weekly_novelty(weekly, groups=selected_groups),
            width="stretch",
            config={"displayModeBar": False},
            key="exp_weekly_chart",
        )
    with st.expander("Drill-down: weekly novelty detail", expanded=False):
        st.caption("`control`/`free_delivery` are weekly rates; `cumulative_*` are cumulative through that week.")
        if weekly.empty:
            ui.empty_state("No weeks selected.")
        else:
            ui.data_table(
                weekly.rename(
                    columns={
                        "week_start": "Week",
                        "control": "Control weekly rate",
                        "free_delivery": "Free delivery weekly rate",
                        "lift_pct": "Weekly lift %",
                        "cumulative_control": "Cumulative control",
                        "cumulative_free_delivery": "Cumulative free delivery",
                        "cumulative_lift_pct": "Cumulative lift %",
                        "days_covered": "Days covered",
                    }
                ),
                height=260,
            )
    ui.section("Randomisation balance", "Pre-launch characteristics; |SMD| < 0.04 on every row. Balance compares groups and is not filtered.")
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


def page_bonus_cohorts(data: dict) -> None:
    ui.page_header(
        "Bonus: Night vs Day Customers",
        "Do customers who order at night also order during the day? Descriptive cohort comparison, not a causal experiment.",
    )
    frame = data["aggregates"]["night_day_cohorts"].set_index("cohort")
    night = frame.loc["Night users"]
    non_night = frame.loc["Non-night users"]
    difference = night["pct_with_day_orders"] - non_night["pct_with_day_orders"]

    ui.kpi_grid(
        [
            {"label": "Night users", "value": ui.fmt_int(night["customers"]), "help": "At least one night order", "tone": "neutral"},
            {"label": "% night users with day orders", "value": ui.fmt_pct(night["pct_with_day_orders"]), "help": "Night orders excluded", "tone": "good"},
            {"label": "% non-night users with day orders", "value": ui.fmt_pct(non_night["pct_with_day_orders"]), "help": "Night orders excluded", "tone": "good"},
            {"label": "Difference", "value": f"{difference:+.2f} pp", "help": "Night minus non-night", "tone": "neutral"},
            {"label": "Avg day orders / customer", "value": ui.fmt_num(night["avg_day_orders_per_customer"], 2), "help": f"Non-night {ui.fmt_num(non_night['avg_day_orders_per_customer'], 2)}", "tone": "neutral"},
            {"label": "Day AOV", "value": ui.fmt_inr(night["day_aov"]), "help": f"Non-night {ui.fmt_inr(non_night['day_aov'])}", "tone": "neutral"},
        ]
    )

    left, right = st.columns(2)
    with left:
        st.plotly_chart(
            charts.cohort_metric(frame.reset_index(), "pct_with_day_orders", "% with daytime orders", "%"),
            width="stretch",
            config={"displayModeBar": False},
            key="bonus_pct_chart",
        )
    with right:
        st.plotly_chart(
            charts.cohort_metric(frame.reset_index(), "repeat_day_pct", "Repeat daytime order rate", "%"),
            width="stretch",
            config={"displayModeBar": False},
            key="bonus_repeat_chart",
        )
    left, right = st.columns(2)
    with left:
        st.plotly_chart(
            charts.cohort_metric(frame.reset_index(), "avg_day_orders_per_customer", "Average daytime orders / customer", "orders"),
            width="stretch",
            config={"displayModeBar": False},
            key="bonus_orders_chart",
        )
    with right:
        st.plotly_chart(
            charts.cohort_metric(frame.reset_index(), "day_aov", "Daytime AOV", "INR"),
            width="stretch",
            config={"displayModeBar": False},
            key="bonus_aov_chart",
        )

    ui.section("Cohort comparison", "All 42,000 customers are in exactly one cohort; daytime metrics exclude night orders")

    def pct_diff(value):
        return f"{value:+.2f} pp"

    def num_diff(value):
        return f"{value:+.4f}"

    def inr_diff(value):
        return f"{value:+,.2f}"

    comparison_rows = [
        ["Customers", f"{int(night['customers']):,}", f"{int(non_night['customers']):,}", f"{int(night['customers'] - non_night['customers']):+,}"],
        ["Customers with daytime orders", f"{int(night['day_active_customers']):,}", f"{int(non_night['day_active_customers']):,}", f"{int(night['day_active_customers'] - non_night['day_active_customers']):+,}"],
        ["% with daytime orders", f"{night['pct_with_day_orders']:.2f}%", f"{non_night['pct_with_day_orders']:.2f}%", pct_diff(difference)],
        ["Daytime orders", f"{int(night['day_orders']):,}", f"{int(non_night['day_orders']):,}", f"{int(night['day_orders'] - non_night['day_orders']):+,}"],
        ["Daytime GMV (INR)", f"{night['day_gmv']:,.2f}", f"{non_night['day_gmv']:,.2f}", inr_diff(night['day_gmv'] - non_night['day_gmv'])],
        ["Avg daytime orders / customer", f"{night['avg_day_orders_per_customer']:.4f}", f"{non_night['avg_day_orders_per_customer']:.4f}", num_diff(night['avg_day_orders_per_customer'] - non_night['avg_day_orders_per_customer'])],
        ["Avg daytime GMV / customer (INR)", f"{night['avg_day_gmv_per_customer']:,.2f}", f"{non_night['avg_day_gmv_per_customer']:,.2f}", inr_diff(night['avg_day_gmv_per_customer'] - non_night['avg_day_gmv_per_customer'])],
        ["Daytime AOV (INR)", f"{night['day_aov']:,.2f}", f"{non_night['day_aov']:,.2f}", inr_diff(night['day_aov'] - non_night['day_aov'])],
        ["Repeat daytime customers", f"{int(night['repeat_day_customers']):,}", f"{int(non_night['repeat_day_customers']):,}", f"{int(night['repeat_day_customers'] - non_night['repeat_day_customers']):+,}"],
        ["Repeat daytime rate, all customers", f"{night['repeat_day_pct']:.2f}%", f"{non_night['repeat_day_pct']:.2f}%", pct_diff(night['repeat_day_pct'] - non_night['repeat_day_pct'])],
        ["Repeat daytime rate, daytime-active", f"{night['repeat_day_pct_active']:.2f}%", f"{non_night['repeat_day_pct_active']:.2f}%", pct_diff(night['repeat_day_pct_active'] - non_night['repeat_day_pct_active'])],
    ]
    ui.data_table(pd.DataFrame(comparison_rows, columns=["Metric", "Night users", "Non-night users", "Difference"]), height=430)
    with st.expander("Drill-down: aggregate cohort data", expanded=False):
        ui.data_table(frame.reset_index(), height=220)
    ui.insight(
        "Night users are <b>not</b> more likely to order during the day: 86.31% vs 86.62% (difference -0.31 pp), "
        "and average daytime orders, GMV and AOV are very similar; statistical equivalence has not been established. "
        "This is a descriptive comparison, not a causal effect.",
        "info",
    )
    ui.insight(
        "Denominators: all 42,000 customers; daytime = delivered orders at 04:00-23:59 IST; AOV = daytime GMV / daytime orders. "
        "The non-night cohort includes customers with no post-launch delivered order.",
        "warn",
    )


def page_forecast(data: dict) -> None:
    ui.page_header(
        "Forecast",
        "Four-week night-demand planning range. The naive baseline was selected after a chronological holdout; this is not a guarantee.",
    )
    forecast_all = data["aggregates"]["forecast"]
    week_options = forecast_all["week_start"].tolist()
    selected_weeks = st.multiselect(
        "Week - forecast chart and table",
        week_options,
        default=week_options,
        key="forecast_weeks",
    )
    st.caption("Scope: this selector changes the forecast chart and table. Actual history and forecast values stay labelled separately.")
    st.caption(f"Showing {len(selected_weeks)} of {len(week_options)} weeks.")
    history, future = forecast_frames(data["aggregates"])
    history = filter_by_weeks(history, selected_weeks)
    future = filter_by_weeks(future, selected_weeks)
    st.plotly_chart(charts.forecast_chart(history, future), width="stretch", config={"displayModeBar": False}, key="forecast_chart")
    with st.expander("Drill-down: weekly forecast detail", expanded=False):
        st.caption("Actual history and forecast are separate rows; intervals apply only to forecasts.")
        combined = filter_by_weeks(forecast_all, selected_weeks)
        display = combined.rename(
            columns={
                "record_type": "Record type",
                "week_start": "Week starting",
                "actual_orders": "Actual orders",
                "point_forecast": "Point forecast",
                "lower_80": "80% low",
                "upper_80": "80% high",
                "lower_95": "95% low",
                "upper_95": "95% high",
            }
        )[["Record type", "Week starting", "Actual orders", "Point forecast", "80% low", "80% high", "95% low", "95% high"]]
        ui.data_table(display, height=320)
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
    st.caption(
        "No page filters are provided here: the inputs below are user assumptions and the observed panel is a full-period aggregate."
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
        st.plotly_chart(charts.simulator_volume(simulator_volume_curve(inputs), result["break_even_volume"]), width="stretch", config={"displayModeBar": False}, key="sim_volume_chart")
    with right:
        tornado = simulator_tornado(inputs)
        st.plotly_chart(charts.simulator_tornado(tornado), width="stretch", config={"displayModeBar": False}, key="sim_tornado_chart")
    with st.expander("Drill-down: +/-10% sensitivity table", expanded=False):
        ui.data_table(
            tornado.rename(
                columns={
                    "driver": "Driver",
                    "low_cm": "CM at -10%",
                    "high_cm": "CM at +10%",
                    "low_delta": "Delta at -10%",
                    "high_delta": "Delta at +10%",
                    "swing": "Absolute swing",
                }
            ),
            height=300,
        )
    ui.insight("This is a deterministic calculator, not a demand forecast. It does not estimate how customers respond to price or fee changes.", "info")



def page_ask_data(data: dict) -> None:
    st.title("Ask Data")
    st.caption(
        "Ask business questions using verified public aggregate data. "
        "This assistant does not access customer-level records."
    )

    st.markdown("### Suggested questions")
    st.caption(
        "Try: Is night delivery profitable? | What is the free-delivery impact? "
        "| What is the repeat rate? | How do night users behave during the day? "
        "| What is the four-week forecast?"
    )

    with st.form("ask_data_form"):
        question = st.text_input(
            "Ask a business question",
            placeholder="Example: Is night delivery profitable?"
        )
        submitted = st.form_submit_button("Ask Data")

    if submitted and question.strip():
        answer, source = answer_question(data, question)

        if "ask_data_history" not in st.session_state:
            st.session_state["ask_data_history"] = []

        st.session_state["ask_data_history"].append({
            "question": question.strip(),
            "answer": answer,
            "source": source,
        })

    history = st.session_state.get("ask_data_history", [])

    if history:
        st.markdown("---")
        st.markdown("### Answers")

        for item in reversed(history):
            st.markdown(f"**You asked:** {item['question']}")
            st.markdown(item["answer"])
            st.caption(f"Source: {item['source']}")
            st.markdown("---")

    if st.button("Clear question history"):
        st.session_state["ask_data_history"] = []
        st.rerun()

PAGE_FUNCTIONS = {
    "Executive Overview": page_executive,
    "Business Questions": page_questions,
    "Unit Economics": page_unit_economics,
    "City Performance": page_city,
    "Experiment Analysis": page_experiment,
    "Bonus: Night vs Day Customers": page_bonus_cohorts,
    "Forecast": page_forecast,
    "Simulator": page_simulator,
    "Ask Data": page_ask_data,
}


def main() -> None:
    st.set_page_config(page_title="Zippto Night Owl - Public Analytics", page_icon="🦉", layout="wide", initial_sidebar_state="expanded")
    ui.inject_theme()
    data = load_public_data()
    page = sidebar()
    PAGE_FUNCTIONS[page](data)
    ui.footer(data["refresh_ts"])


main()
