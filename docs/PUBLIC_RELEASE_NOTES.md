# Public Release Notes

## Purpose

This folder is a public-safe release of the Zippto Night Owl Analytics assessment project. It is designed to share code, SQL, tests and verified aggregate results without publishing customer-level records.

## What was withheld

The following were **not** copied:

- `data/raw/orders.csv`
- `data/raw/customers.csv`
- `data/raw/experiment_assignment.csv`
- `data/processed/orders_clean.csv`
- `data/processed/refunds_clean.csv`
- `data/processed/cancelled_clean.csv`
- any customer IDs, order IDs, rider IDs or individual experiment assignments

The public `.gitignore` ignores the entire `data/` directory so private data cannot be committed accidentally.

## Where the aggregate data comes from

`tools/build_public_data.py` reads only:

- `reports/business_analysis_report.md`
- `reports/experiment_analysis_report.md`
- `reports/forecast_report.md`
- `reports/answer_table.csv`

It writes the small aggregate tables in `data_public/`. No customer-level file is opened, and no business value is recalculated or changed.

## Dashboard scope

The aggregate-only dashboard supports:

- Executive KPIs and night/day comparison
- All 12 verified answers with SQL
- Unit-economics waterfall, hour and city breakdowns
- City-level aggregates
- Experiment group-level results and novelty trend
- Bonus 1: night-user vs non-night-user daytime cohort comparison
- Four-week forecast
- Simulator arithmetic

It does not support global filters, customer-level drill-downs or arbitrary recomputation. Those require the private dataset.

## Data permission

Redistribution permission for the underlying assessment dataset has **not** been confirmed. The reports contain aggregated metrics only, but anyone reusing this project should confirm the dataset terms with the assessment organiser.

## M7 AI judgment

An M7 section was added to `reports/submission_summary.md` and a summary to `README.md`. It states the documented AI-assisted scope, the automated validation evidence (73/73 data-quality checks, 16/16 business SQL matches, 7/7 experiment SQL matches, 12 public tests), the absence of a human-review log, a real example of AI output needing correction (the p-value parser), and the limitations.

## Open items for a later task

- **CFO memo print layout:** `reports/cfo_decision_memo.md` was condensed to 594 words (43 lines). A one-page layout is plausible but **not verified**: no Markdown-to-PDF renderer is installed in this environment.
- **Public dashboard URL:** not deployed in this release step.
- **Public report PDF:** reports are Markdown; a PDF export is not included.

## No fabrication

No customer record was reconstructed, no synthetic order was created, and no analytical result was changed. Aggregate tables are extracted from the verified reports that already existed in the private project.
