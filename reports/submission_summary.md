# Zippto Night Owl Analytics - Submission Summary

## Project purpose

A complete data-analyst case study on a messy 16-week food-delivery dataset: clean it reproducibly, answer 12 business questions, evaluate a customer-level free-delivery experiment, audit the financial model, forecast night demand, and present the results in an executive dashboard.

## Technologies

- Python 3.13, pandas, NumPy, SciPy
- SQL (SQLite dialect) for the 12 business questions and the experiment
- Streamlit and Plotly for the dashboard
- pytest for automated tests
- Markdown reports for executive communication

## Data cleaning approach

`src/data_cleaning.py` is read-only on `data/raw/` and writes derived tables to `data/processed/`:

- Mixed timestamps: `legacy_pos` values ending in `Z` are UTC converted to Asia/Kolkata; `app` values are already IST.
- 13 city spellings mapped to Bengaluru, Mumbai, Gurugram and Hyderabad.
- Deduplication on `order_id` after timestamp and city normalisation: 340,249 raw rows -> 336,547 unique order IDs, 3,702 duplicate extras removed.
- 917 raw test rows (900 unique orders after dedupe, customer `C_TEST_QA`, GMV 1.00) excluded from business metrics.
- Refund rows end in `-R`, are linked to their delivered base order, and are attributed to the original order timestamp/date.
- Night store cost: INR 2,300 x 16 night-enabled stores x 57 nights = INR 2,097,600 across 912 store-nights, including 16 empty nights.
- Every operation logs rows before/after; `src/validation.py` re-audits inputs and outputs.

## Business questions answered

All 12 questions from `questions.md` are answered in `reports/answer_table.csv` and documented in `reports/business_analysis_report.md`:

1. 316,981 cleaned delivered orders.
2. Net GMV since launch: Bengaluru 32,123,771.74 (#1), Mumbai 29,164,027.49, Gurugram 17,017,372.66, Hyderabad 16,815,852.52.
3. Night order share: 16.89% (29,343 / 173,726).
4. AOV: day 575.30, night 475.08.
5. On-time: day 66.58%, night 80.31%.
6. Contribution margin per order: day +97.17, night -22.78.
7. Most negative night CM/order: Hyderabad -53.96, Gurugram -52.41, Mumbai -10.43, Bengaluru -2.68.
8. Night repeat rate: 85.72% (7,687 / 8,968).
9. Refund rate: day 1.81%, night 2.72%.
10. Duplicate extra rows removed: 3,702.
11. Raw UTC timestamp rows: 102,224.
12. Night orders per assigned user: control 0.6501, free delivery 0.7467, lift 14.85%.

## Experiment methodology

- Assignment unit: customer. 42,000 assigned users (free delivery 21,098; control 20,902), assigned 2026-09-28.
- Intent-to-treat comparison over post-launch delivered night orders.
- All denominators are assigned users, never orders.
- Two-sided two-proportion z-tests for conversion/repeat; Welch t-tests for per-user means.
- Phase 2 adds customer-cluster bootstrap 95% intervals (2,000 replicates, seed 42); the dashboard uses analytic intervals for responsiveness and labels the difference.
- Balance checked on pre-launch city, tenure, pre-orders, pre-GMV and pre-AOV; all |SMD| < 0.04.
- No multiplicity correction: results are exploratory.

## Forecast methodology and limitations

`src/forecasting.py` forecasts weekly delivered night orders since launch (8 complete weeks):

- Candidate: damped Holt linear trend (NumPy implementation).
- Baseline: naive last value.
- Chronological split: last two weeks held out. MAE: Holt 124.13 vs baseline 84.50, so the baseline is used.
- Four-week forecast: 3,538 night orders/week; 95% interval widens from 3,314-3,762 (week 1) to 3,089-3,987 (week 4).
- Uncertainty is residual-based (`sigma * sqrt(h)`), not a guarantee. Only eight weeks are available; there is no seasonality or city structure; the experiment and future pricing are not modelled.

## Dashboard features

Eight pages in `dashboard/app.py`:

1. Executive Overview
2. Business Questions
3. Unit Economics
4. City Performance
5. Experiment Analysis
6. Bonus: Night vs Day Customers
7. Forecast
8. Simulator

Filters are page-scoped: each dashboard page exposes only the filters supported by its analysis; there are no global filter controls. The app caches data with `st.cache_data`, shows a data-refresh timestamp, distinguishes full-period from filtered results, includes drill-down tables, and keeps simulator assumptions visually separate from observed history.

## Key findings

- Night delivery improves service (80.31% on-time vs 66.58%) but loses money at current scale: CM -668,313 INR (-22.78/order) versus +14,030,314 INR (+97.17/order) by day.
- Night AOV is 17.4% lower (475.08 vs 575.30) and the refund rate is higher (2.72% vs 1.81%).
- Before fixed store cost, night orders contribute INR 48.71/order. The INR 2,097,600 store pool is the main driver of the loss; break-even is ~43,063 night orders versus 29,343 actual.
- Free delivery raises orders/user 14.85% and repeat rate 4.85 percentage points (+5.83% relative), but not conversion or AOV, and lowers CM/user by INR 19.30. Weekly lift decays to ~0 by week 8.

## Business recommendations

1. **Do not expand night operations yet.** Close the fixed-cost gap first: night CM is -668,313 INR and break-even needs ~13,720 more night orders. A INR 100,000 store-pool reduction lowers break-even by ~2,053 orders.
2. **Stop or narrow blanket free night delivery.** The frequency gain is real but the margin cost is large; mechanically restoring the INR 25 fee on 15,754 treatment orders would add INR 393,850 if volume were unchanged (demand response not estimated).
3. **Prioritise Hyderabad and Gurugram fixed-cost density.** Their night CM/order is -53.96 and -52.41 versus -2.68 in Bengaluru; a 10% volume increase at the same pool would improve CM/order by ~INR 9.42 and 9.10 respectively (sensitivity, not forecast).

## M7 - AI Judgment and Validation

**AI assistance.** AI tools assisted with code generation and refactoring, analysis implementation, SQL review, documentation, test design and dashboard development. AI output was treated as a draft to be checked, not as evidence.

**Automated validation (confirmed in the project records).**

- Phase 1 data-quality checks: **73/73 passed** (`reports/data_quality_report.md`).
- Phase 2 business questions: **16/16 SQL-vs-Python comparisons agreed** (`reports/business_analysis_report.md`).
- Phase 2 experiment: **7/7 SQL-vs-Python comparisons agreed** (`reports/experiment_analysis_report.md`).
- Public release: **24 data-independent public-release tests** cover the 12 answers, SQL presence, aggregate loading, simulator arithmetic, forecast intervals and all eight dashboard pages.
- The private suite that needs the withheld customer-level data cannot run in this public release, so its test count is not re-verified here.

**Human review.** No human-review log is included in this repository. Automated agreement and passing tests are not the same as a person independently checking every calculation, and this document does not claim that such a check occurred.

**A documented example of AI output needing correction.** The public aggregate builder initially parsed two valid chi-square p-values as nulls because its regex included the sentence-ending period (`"0.492489."`). An audit caught the blank values; the numeric parser was corrected to extract the numeric token, the aggregate file was regenerated, and the values became **0.492489** and **3.50686e-19**. Public tests were rerun.

**Limitations.** AI can produce plausible but incorrect code or numbers. Validation covers invariants and cross-checks, not every business judgement. Experiment p-values are exploratory and uncorrected for multiplicity; the AOV test does not account for customer clustering; the forecast has only eight weeks of history.

## Known limitations

- CM follows the Q6 definition and excludes refunds; net GMV and refund rate handle them separately. At the 22% margin rate, refunds would lower night CM by a further INR 83,380 (sensitivity).
- Night store cost is an allocated fixed pool, not observed rent; allocation depends on the delivered-order denominator and period-level spread.
- Rider cost is a per-order IST hour grid, not payroll.
- No acquisition cost, lifetime value, price elasticity or competitor data.
- The experiment is exploratory without multiplicity correction; the AOV p-value ignores customer clustering.
- The forecast has only eight weeks of post-launch history and is not guaranteed.

## Three-line project description (for submission)

Zippto Night Owl Analytics is an end-to-end data analyst project: a reproducible cleaning pipeline, 12 SQL-verified business questions, a customer-level free-delivery experiment, a financial audit and a four-week forecast.

It ships an eight-page Streamlit BI dashboard with page-scoped filters, drill-downs and an interactive night-profitability simulator.

Headline: night delivery improves on-time performance but loses INR 668k at current scale; blanket free delivery lifts frequency and repeat rate but cuts contribution margin.
