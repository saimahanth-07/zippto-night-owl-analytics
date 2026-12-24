"""Data-independent tests for the public aggregate release.

Run from the public project root:

    python -m pytest tests/test_public_release.py -q
"""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from dashboard import charts, queries

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "dashboard" / "app.py"


# ---------------------------------------------------------------------------
# privacy guards
# ---------------------------------------------------------------------------
def test_no_customer_level_data_directory():
    assert not (ROOT / "data").exists()


def test_no_customer_order_or_rider_identifiers_in_public_files():
    patterns = [
        re.compile(r"\bC\d{6}\b"),           # customer IDs
        re.compile(r"\bO\d{7}(-R)?\b"),      # order IDs
        re.compile(r"\bR[A-Z]{3}\d{3}\b"),   # rider IDs
    ]
    files = list((ROOT / "data_public").glob("*.csv"))
    files += list((ROOT / "reports").glob("*.md"))
    files += [ROOT / "reports" / "answer_table.csv", ROOT / "README.md"]
    files += list((ROOT / "docs").glob("*.md"))
    hits = []
    for path in files:
        text = path.read_text(encoding="utf-8", errors="ignore")
        for pattern in patterns:
            hits.extend(f"{path.name}: {match.group(0)}" for match in pattern.finditer(text))
    assert not hits, hits


def test_aggregate_files_are_small_tables():
    aggregates = queries.load_public_data()["aggregates"]
    for name, frame in aggregates.items():
        assert len(frame) < 100, f"{name} has {len(frame)} rows"
        forbidden = {"customer_id", "order_id", "rider_id", "store_id"} & set(frame.columns)
        assert not forbidden, f"{name} has identifier columns {forbidden}"


def test_page_scoped_filter_helpers():
    aggregates = queries.load_public_data()["aggregates"]

    city = aggregates["ue_city"]
    mumbai = queries.filter_by_city(city, ["Mumbai"])
    assert len(mumbai) == 1
    assert mumbai.iloc[0]["city"] == "Mumbai"
    assert mumbai["orders"].sum() == city.loc[city["city"] == "Mumbai", "orders"].sum()

    hours = aggregates["ue_hour"]
    night_hours = queries.filter_by_hour(hours, [0, 1, 2, 3])
    assert set(night_hours["hour_ist"]) == {0, 1, 2, 3}
    assert night_hours["orders"].sum() < hours["orders"].sum()

    night = queries.filter_by_period(aggregates["ue_night_day"], "Night")
    assert len(night) == 1
    assert night.iloc[0]["period"] == "night"

    weekly = queries.filter_by_weeks(
        aggregates["experiment_weekly"], ["2026-10-05"]
    )
    assert len(weekly) == 1
    assert weekly.iloc[0]["week_start"] == "2026-10-05"

    forecast = queries.filter_by_weeks(aggregates["forecast"], ["2026-11-23"])
    assert len(forecast) == 1
    assert forecast.iloc[0]["record_type"] == "forecast"

    bands = queries.filter_by_hour_band(aggregates["ue_city_band"], ["00-03 Night"])
    assert set(bands["hour_band"]) == {"00-03 Night"}
    assert len(bands) == 4


def test_m5_scorecard_has_required_metrics():
    data = queries.load_public_data()
    scorecard = queries.m5_scorecard(data["aggregates"], data["answer_table"]).set_index("Metric")
    assert scorecard.loc["Orders (since launch)", "Value"] == "173,726"
    assert scorecard.loc["GMV (since launch)", "Value"] == "97,003,805.44"
    assert scorecard.loc["AOV (since launch)", "Value"] == "558.37"
    assert scorecard.loc["CM per order - night", "Value"] == "-22.78"
    assert scorecard.loc["CM per order - day", "Value"] == "97.17"
    assert scorecard.loc["Repeat rate", "Value"] == "85.72%"
    assert scorecard.loc["On-time - night", "Value"] == "80.31%"
    assert scorecard.loc["On-time - day", "Value"] == "66.58%"


def test_melt_group_columns_preserves_wide_values():
    metrics = queries.load_public_data()["aggregates"]["experiment_metrics"]
    long = queries.melt_group_columns(
        metrics[["metric", "control", "free_delivery"]], id_vars=["metric"]
    )
    assert set(long["experiment_group"]) == {"control", "free_delivery"}
    for _, row in metrics.iterrows():
        for group in ["control", "free_delivery"]:
            value = long[
                (long["metric"] == row["metric"]) & (long["experiment_group"] == group)
            ]["value"].iloc[0]
            assert value == pytest.approx(row[group])


def test_aggregate_totals_reconcile():
    data = queries.load_public_data()
    aggregates = data["aggregates"]
    answers = data["answer_table"]
    post_launch_orders = float(
        answers[(answers["question_id"] == "Q3") & (answers["group"] == "all")][
            "denominator"
        ].iloc[0]
    )
    for name in ["ue_hour", "ue_night_day", "ue_city", "ue_city_band"]:
        assert aggregates[name]["orders"].sum() == pytest.approx(post_launch_orders)
    band_by_city = aggregates["ue_city_band"].groupby("city")["orders"].sum()
    city_orders = aggregates["ue_city"].set_index("city")["orders"]
    assert band_by_city.sort_index().equals(city_orders.sort_index())


def test_filter_availability_matrix_is_documented():
    matrix = pd.DataFrame(queries.FILTER_AVAILABILITY)
    assert set(matrix["Filter"]) == {"City", "Week", "Hour", "Experiment group"}
    assert matrix["Scope"].str.len().gt(0).all()


def test_charts_update_with_scoped_filters():
    public = queries.load_public_data()
    aggregates = public["aggregates"]

    city = queries.city_performance(aggregates, public["answer_table"])
    full_city = charts.city_net_gmv(city)
    mumbai = queries.filter_by_city(city, ["Mumbai"])
    one_city = charts.city_net_gmv(mumbai)
    assert len(full_city.data[0].x) == 4
    assert len(one_city.data[0].x) == 1
    assert one_city.data[0].x[0] == pytest.approx(mumbai["net_gmv"].iloc[0])

    hours = charts.hour_cm(queries.filter_by_hour(aggregates["ue_hour"], [0, 1]))
    assert len(hours.data[0].x) == 2

    metrics = aggregates["experiment_metrics"]
    control_only = charts.experiment_metric(
        metrics, "Night conversion", "Night conversion", "%", groups=["control"]
    )
    assert len(control_only.data[0].y) == 1
    assert control_only.data[0].y[0] == "Control"

    weekly = charts.weekly_novelty(
        queries.filter_by_weeks(aggregates["experiment_weekly"], ["2026-10-05"]),
        groups=["control"],
    )
    assert len(weekly.data) == 1

    band = charts.city_band_heatmap(queries.filter_by_city(aggregates["ue_city_band"], ["Mumbai"]))
    assert len(band.data[0].y) == 1
    one_band = charts.city_band_heatmap(
        queries.filter_by_hour_band(
            queries.filter_by_city(aggregates["ue_city_band"], ["Mumbai"]), ["00-03 Night"]
        )
    )
    assert len(one_band.data[0].x) == 1

    history, future = queries.forecast_frames(aggregates)
    history_only = charts.forecast_chart(history, future.iloc[0:0])
    forecast_only = charts.forecast_chart(history.iloc[0:0], future)
    assert len(history_only.data) == 1
    assert len(forecast_only.data) == 3  # upper band, lower band, forecast line

    cohort_chart = charts.cohort_metric(
        aggregates["night_day_cohorts"], "pct_with_day_orders", "% with daytime orders", "%"
    )
    assert len(cohort_chart.data[0].x) == 2
    assert list(cohort_chart.data[0].x) == ["Night users", "Non-night users"]


# ---------------------------------------------------------------------------
# assessment completeness
# ---------------------------------------------------------------------------
def test_all_12_answers_present_with_verified_values():
    answers = queries.load_public_data()["answer_table"]
    assert set(answers["question_id"].astype(str)) == {f"Q{i}" for i in range(1, 13)}
    assert answers["match"].astype(str).str.lower().eq("true").all()

    def value(qid, group="all"):
        rows = answers[(answers["question_id"] == qid) & (answers["group"].astype(str) == group)]
        return float(rows["value"].iloc[0])

    assert value("Q1") == 316_981
    assert value("Q2", "Bengaluru") == pytest.approx(32_123_771.74)
    assert value("Q3") == pytest.approx(16.890391)
    assert value("Q4", "night") == pytest.approx(475.075972)
    assert value("Q5", "night") == pytest.approx(80.31217)
    assert value("Q6", "night") == pytest.approx(-22.775907)
    assert value("Q7", "Hyderabad") == pytest.approx(-53.960912)
    assert value("Q8") == pytest.approx(85.715879)
    assert value("Q9", "night") == pytest.approx(2.718752)
    assert value("Q10") == 3_702
    assert value("Q11") == 102_224
    assert value("Q12", "control") == pytest.approx(0.650129)
    assert value("Q12", "free_delivery") == pytest.approx(0.746706)
    assert value("Q12", "free_delivery vs control") == pytest.approx(14.854998)


def test_experiment_test_p_values_are_numeric_and_correct():
    tests = queries.load_public_data()["aggregates"]["experiment_tests"].set_index("test")
    assert tests["p_value"].notna().all()
    assert tests.loc["city_distribution_chi_square", "p_value"] == pytest.approx(0.492489)
    assert tests.loc["night_frequency_chi_square", "p_value"] == pytest.approx(3.50686e-19)


def test_cfo_memo_is_one_page_length_and_m7_section_exists():
    memo = (ROOT / "reports" / "cfo_decision_memo.md").read_text(encoding="utf-8")
    assert 500 <= len(memo.split()) <= 600
    summary = (ROOT / "reports" / "submission_summary.md").read_text(encoding="utf-8")
    assert "M7 - AI Judgment and Validation" in summary
    assert "No human-review log" in summary


def test_three_line_description_is_under_600_characters():
    summary = (ROOT / "reports" / "submission_summary.md").read_text(encoding="utf-8")
    description = summary.split("## Three-line project description (for submission)")[1].strip()
    assert len(description) < 600


def test_sql_files_exist_and_parse():
    business = queries.parse_sql_blocks(ROOT / "sql" / "business_questions.sql")
    experiment = queries.parse_sql_blocks(ROOT / "sql" / "experiment_analysis.sql")
    assert "q1_delivered_orders" in business
    assert "q12_lift" in business
    assert "b_city_hour_band_cm" in business
    assert "e_user_night_orders" in experiment
    assert "e_weekly_novelty" in experiment
    assert len(business) >= 15
    assert len(experiment) >= 7


# ---------------------------------------------------------------------------
# aggregate loading and reconciliation
# ---------------------------------------------------------------------------
def test_aggregate_data_loads():
    data = queries.load_public_data()
    aggregates = data["aggregates"]
    assert set(aggregates) == set(queries.REQUIRED_AGGREGATES)
    assert len(aggregates["ue_night_day"]) == 2
    assert len(aggregates["ue_city"]) == 4
    assert len(aggregates["ue_city_band"]) == 24
    assert len(aggregates["experiment_metrics"]) == 5
    assert len(aggregates["forecast"]) == 12
    assert len(aggregates["night_day_cohorts"]) == 2
    assert data["refresh_ts"] is not None


def test_unit_economics_agree_with_answer_table():
    data = queries.load_public_data()
    answers = data["answer_table"]
    night_day = data["aggregates"]["ue_night_day"].set_index("period")
    assert night_day.loc["night", "cm_per_order"] == pytest.approx(
        float(answers[(answers.question_id == "Q6") & (answers.group == "night")].value.iloc[0])
    )
    assert night_day.loc["day", "cm_per_order"] == pytest.approx(
        float(answers[(answers.question_id == "Q6") & (answers.group == "day")].value.iloc[0])
    )
    components = (
        night_day["net_goods_revenue"]
        + night_day["delivery_fee"]
        - night_day["rider_cost"]
        - night_day["packaging_cost"]
        - night_day["night_store_cost"]
    )
    assert np.allclose(components, night_day["contribution_margin"], atol=0.01)


def test_city_aggregates_agree_with_answer_table():
    data = queries.load_public_data()
    city = queries.city_performance(data["aggregates"], data["answer_table"]).set_index("city")
    answers = data["answer_table"]
    net = answers[answers.question_id == "Q2"].set_index("group")["value"]
    night_cm = answers[answers.question_id == "Q7"].set_index("group")["value"]
    for name in ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]:
        assert city.loc[name, "net_gmv"] == pytest.approx(float(net[name]))
        assert city.loc[name, "night_cm_per_order"] == pytest.approx(float(night_cm[name]))


def test_night_day_cohort_aggregates():
    cohorts = queries.load_public_data()["aggregates"]["night_day_cohorts"].set_index("cohort")
    assert int(cohorts["customers"].sum()) == 42_000
    assert int(cohorts.loc["Night users", "customers"]) == 8_968
    assert int(cohorts.loc["Non-night users", "customers"]) == 33_032
    assert cohorts.loc["Night users", "pct_with_day_orders"] == pytest.approx(86.306869)
    assert cohorts.loc["Non-night users", "pct_with_day_orders"] == pytest.approx(86.619036)
    assert cohorts.loc["Night users", "avg_day_orders_per_customer"] == pytest.approx(3.439117)
    assert cohorts.loc["Non-night users", "avg_day_orders_per_customer"] == pytest.approx(3.437303)
    assert cohorts.loc["Night users", "day_aov"] == pytest.approx(574.724489)
    assert cohorts.loc["Non-night users", "day_aov"] == pytest.approx(575.457311)
    assert cohorts.loc["Night users", "repeat_day_pct"] == pytest.approx(69.402319)
    assert cohorts.loc["Non-night users", "repeat_day_pct"] == pytest.approx(69.420562)


def test_experiment_aggregates_agree_with_answer_table():
    data = queries.load_public_data()
    metrics = data["aggregates"]["experiment_metrics"].set_index("metric")
    answers = data["answer_table"]
    q12 = answers[answers.question_id == "Q12"].set_index("group")["value"]
    assert metrics.loc["Night orders per assigned user", "control"] == pytest.approx(q12["control"])
    assert metrics.loc["Night orders per assigned user", "free_delivery"] == pytest.approx(q12["free_delivery"])
    weekly = data["aggregates"]["experiment_weekly"]
    assert len(weekly) == 8
    assert (weekly[["control", "free_delivery", "lift_pct"]].notna().all()).all()


# ---------------------------------------------------------------------------
# simulator and forecast
# ---------------------------------------------------------------------------
def test_simulator_math_and_break_even():
    data = queries.load_public_data()
    defaults = queries.default_simulator_inputs(data["aggregates"])
    result = queries.simulate_night_profit(defaults)
    assert result["total_cm"] == pytest.approx(defaults["observed_cm"], abs=1.0)
    assert result["break_even_volume"] == pytest.approx(
        defaults["fixed_cost"] / result["per_order_before_fixed"]
    )
    assert result["safety_margin_pct"] < 0  # actual volume is below break-even

    no_break_even = dict(defaults)
    no_break_even.update({"rider_cost": 200.0, "delivery_fee": 0.0, "net_aov": 100.0})
    assert queries.simulate_night_profit(no_break_even)["break_even_volume"] is None

    curve = queries.simulator_volume_curve(defaults)
    assert curve["volume"].is_monotonic_increasing
    tornado = queries.simulator_tornado(defaults)
    assert len(tornado) == len(queries.SIMULATOR_DRIVERS)
    assert (tornado["swing"] >= 0).all()


def test_forecast_intervals_are_ordered():
    history, future = queries.forecast_frames(queries.load_public_data()["aggregates"])
    assert len(history) == 8
    assert len(future) == 4
    assert (future["point_forecast"] > 0).all()
    assert (future["lower_95"] >= 0).all()
    assert (future["lower_95"] <= future["lower_80"]).all()
    assert (future["lower_80"] <= future["point_forecast"]).all()
    assert (future["point_forecast"] <= future["upper_80"]).all()
    assert (future["upper_80"] <= future["upper_95"]).all()
    assert (future["upper_95"].diff().dropna() >= 0).all()


# ---------------------------------------------------------------------------
# dashboard
# ---------------------------------------------------------------------------
PAGES = [
    "Executive Overview",
    "Business Questions",
    "Unit Economics",
    "City Performance",
    "Experiment Analysis",
    "Bonus: Night vs Day Customers",
    "Forecast",
    "Simulator",
]


def test_public_dashboard_starts_and_all_pages_render():
    at = AppTest.from_file(str(APP), default_timeout=120).run()
    assert not at.exception
    for page in PAGES:
        at.sidebar.radio[0].set_value(page)
        at.run()
        assert not at.exception, f"{page}: {[e.value for e in at.exception]}"


def _captions(at) -> list[str]:
    return [caption.value for caption in at.caption]


def test_scoped_filters_change_intended_selection_only():
    at = AppTest.from_file(str(APP), default_timeout=120).run()

    # Executive: city filter changes only the city chart scope caption.
    kpi_before = [m.value for m in at.markdown if "Delivered orders" in m.value]
    at.multiselect(key="exec_city").set_value(["Mumbai"])
    at.run()
    assert not at.exception
    assert any("Showing 1 of 4 cities in the chart." in caption for caption in _captions(at))
    kpi_after = [m.value for m in at.markdown if "Delivered orders" in m.value]
    assert kpi_before == kpi_after

    # Unit Economics: three independent selectors.
    at.sidebar.radio[0].set_value("Unit Economics")
    at.run()
    at.multiselect(key="ue_hours").set_value([0, 1])
    at.multiselect(key="ue_cities").set_value(["Mumbai"])
    at.multiselect(key="ue_bands").set_value(["00-03 Night"])
    at.selectbox(key="ue_period").set_value("Night")
    at.run()
    assert not at.exception
    assert any(
        "Hour chart: 2 of 22 hours | City tables: 1 of 4 cities | Bands: 1 of 6 | Period: Night"
        in caption
        for caption in _captions(at)
    )

    # City Performance: multiselect, then empty selection.
    at.sidebar.radio[0].set_value("City Performance")
    at.run()
    at.multiselect(key="city_page").set_value(["Mumbai"])
    at.run()
    assert not at.exception
    assert any(caption.startswith("Showing 1 of 4 cities") for caption in _captions(at))
    at.multiselect(key="city_page").set_value([])
    at.run()
    assert not at.exception
    assert at.warning

    # Experiment: group and week selectors.
    at.sidebar.radio[0].set_value("Experiment Analysis")
    at.run()
    at.multiselect(key="exp_groups").set_value(["free_delivery"])
    at.multiselect(key="exp_weeks").set_value(["2026-10-05"])
    at.run()
    assert not at.exception
    assert any("Groups: 1 of 2 | Weeks: 1 of 8" in caption for caption in _captions(at))

    # Forecast: week selector.
    at.sidebar.radio[0].set_value("Forecast")
    at.run()
    at.multiselect(key="forecast_weeks").set_value(["2026-11-23", "2026-11-30"])
    at.run()
    assert not at.exception
    assert any("Showing 2 of 12 weeks." in caption for caption in _captions(at))

    # Simulator remains interactive.
    at.sidebar.radio[0].set_value("Simulator")
    at.run()
    at.number_input(key="pub_volume").set_value(50_000)
    at.run()
    assert not at.exception


def test_drilldowns_exist_on_supported_pages():
    at = AppTest.from_file(str(APP), default_timeout=120).run()
    expected = {
        "Executive Overview": "Drill-down: city aggregates for the selected cities",
        "Unit Economics": "Drill-down: hour rows and city-hour-band rows",
        "City Performance": "Drill-down: city-hour-band table",
        "Experiment Analysis": "Drill-down: weekly novelty detail",
        "Bonus: Night vs Day Customers": "Drill-down: aggregate cohort data",
        "Forecast": "Drill-down: weekly forecast detail",
        "Simulator": "Drill-down: +/-10% sensitivity table",
    }
    for page, label in expected.items():
        at.sidebar.radio[0].set_value(page)
        at.run()
        assert not at.exception, page
        labels = [expander.label for expander in at.expander]
        assert label in labels, f"{page}: {labels}"

    at.sidebar.radio[0].set_value("Business Questions")
    at.run()
    question_expanders = [
        expander.label for expander in at.expander if expander.label.startswith("Q")
    ]
    assert len(question_expanders) == 12
