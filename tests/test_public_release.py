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

from dashboard import queries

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
