# Zippto Night Owl Analytics - Public Aggregate Release

A public-safe version of the Zippto Night Owl Analytics project for the **India AI Open, Round 2** data-analyst assessment.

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

The public dashboard has seven pages:

1. Executive Overview
2. Business Questions (all 12)
3. Unit Economics
4. City Performance
5. Experiment Analysis
6. Forecast
7. Simulator

## What is unavailable, and why

Because customer-level data is withheld, this public release does **not** provide:

- city / week / hour-band / experiment-group filters,
- drill-down tables of underlying order or customer records,
- recomputation of metrics on arbitrary filter selections,
- per-customer experiment denominators or customer-level repeat patterns.

The pages show verified aggregates and clearly label them. Nothing is recalculated from customer-level data, and no records are invented.

## AI judgment and validation

AI tools assisted with coding, analysis implementation, SQL review, documentation and dashboard work. Results were checked with automated validations: **73/73** Phase 1 data-quality checks, **16/16** business SQL-vs-Python comparisons, **7/7** experiment SQL-vs-Python comparisons, and **12 public tests**. No human-review log is included, so automated agreement should not be read as human sign-off.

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
- `reports/cfo_decision_memo.md`
- `reports/submission_summary.md`
- `reports/answer_table.csv`

## Limitations

- All results are full-period aggregates; filters and drill-downs are not available.
- The forecast is a planning estimate, not a guarantee.
- The simulator is a deterministic calculator, not a demand model.
- See `docs/PUBLIC_RELEASE_NOTES.md` for the full release notes and open items.
