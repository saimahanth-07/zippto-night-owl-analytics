# Zippto Night Owl Analytics - Public Aggregate Release

A public-safe version of the Zippto Night Owl Analytics project for the **India AI Open, Round 2** data-analyst assessment.

## Live Dashboard

Explore the deployed Streamlit dashboard:

https://saimahanth-07-zippto-night-owl-analytics-dashboardapp-n1xqx8.streamlit.app/

This release contains **verified aggregate results only**. Customer-level records, raw orders, experiment assignments, processed order/refund/cancellation files and customer identifiers are intentionally withheld.

## What is included

- Aggregate-only Streamlit dashboard (`dashboard/`)
- SQL for the 12 business questions and the experiment (`sql/`)
- Aggregated reports and the answer table (`reports/`)
- Analysis source code for review (`src/`)
- Data-independent public tests (`tests/`)
- The script that extracts the public aggregates from the reports (`tools/build_public_data.py`)

## Install and run the public dashboard

Requires **Python 3.11+** (the floor comes from pandas 3.1, Streamlit 1.68 and SciPy 1.16). Tested on **Python 3.13.14**.

From this project root:

```bash
pip install -r requirements.txt
streamlit run dashboard/app.py
```

The public dashboard has nine pages:

1. Executive Overview
2. Business Questions (all 12)
3. Unit Economics
4. City Performance
5. Experiment Analysis
6. Bonus: Night vs Day Customers
7. Forecast
8. Simulator
9. Ask Data (aggregate-only question answering)

## Filters: page-scoped, not global

Filters are shown only where the aggregate table contains the exact dimension. The in-app **Filter availability** panel lists the same matrix.

| Filter | Applies to | Does not apply to |
|---|---|---|
| **City** | Executive city chart; Unit Economics city chart/heatmap; City Performance | Hour, week or experiment tables |
| **Week** | Forecast chart/table; Experiment weekly novelty | Full-period `ue_*` tables and cumulative experiment metrics |
| **Hour** | Unit Economics hourly chart; city-band heatmap; Day/Night tables | Experiment results (night-only aggregates) |
| **Experiment group** | Experiment group snapshot, frequency table and weekly chart | `ue_*` tables, forecast or simulator |

There is no global filter bar. No city-week or city-hour cross-tab is fabricated, and no aggregate is proportionally allocated to create a missing dimension.

Because customer-level data is withheld, this public release also does **not** provide drill-down tables of underlying order or customer records, recomputation on arbitrary filter combinations, or customer-level repeat patterns. The pages show verified aggregates and clearly label them; no records are invented.

## AI judgment and validation

AI tools assisted with coding, analysis implementation, SQL review, documentation and dashboard work. Results were checked with automated validations: **73/73** Phase 1 data-quality checks, **16/16** business SQL-vs-Python comparisons, **7/7** experiment SQL-vs-Python comparisons, and the public test suite in `tests/test_public_release.py`. No human-review log is included, so automated agreement should not be read as human sign-off.

A documented example of AI output needing correction: the aggregate builder initially parsed two valid chi-square p-values as nulls because the regex captured the sentence-ending period. An audit caught it, the parser was fixed, and the values were regenerated as **0.492489** and **3.50686e-19**. See `reports/submission_summary.md` (M7) for the full statement.

## SQL reproducibility

The SQL files in `sql/` are assessment evidence, not a runnable public pipeline. Executing them requires the private source dataset (orders, refunds, experiment assignments and dimensions), which is intentionally excluded from this release. This public project does **not** independently re-run the SQL against unavailable data.

The Phase 2 reports record the completed SQL-vs-Python reconciliation: **16/16** business comparisons agreed in `reports/business_analysis_report.md` and **7/7** experiment comparisons agreed in `reports/experiment_analysis_report.md`. Those are documented results from the original analysis, not claims of a new public execution.

## Data statement

The aggregate figures are derived from the assessment dataset. **Redistribution permission for the underlying dataset has not been confirmed.** No raw or customer-level dataset is included here. The aggregate tables in `data_public/` are extracted from the existing verified reports and answer table by `tools/build_public_data.py`.

## Tests

```bash
python -m pytest tests/test_public_release.py -q
```

The public tests cover the 12 answers, SQL presence, aggregate loading, simulator arithmetic and dashboard startup. Tests that require the private dataset remain in the original private project and are not part of this release.

## Reports

- `reports/executive_business_report.md`
- `reports/business_analysis_report.md`
- `reports/experiment_analysis_report.md`
- `reports/data_quality_report.md`
- `reports/forecast_report.md`
- `reports/bonus_night_day_cohorts.md`
- `reports/cfo_decision_memo.md`
- `reports/submission_summary.md`
- `reports/answer_table.csv`
- `reports/Zippto_Night_Owl_Assessment_Report.pdf`

## Limitations

- Most results are full-period aggregates. Filters are available only on the page-scoped charts/tables listed above. Aggregate drill-down expanders exist on six pages; customer-level drill-downs are not available.
- The forecast is a planning estimate, not a guarantee.
- The simulator is a deterministic calculator, not a demand model.
- See `docs/PUBLIC_RELEASE_NOTES.md` for the full release notes and open items.
