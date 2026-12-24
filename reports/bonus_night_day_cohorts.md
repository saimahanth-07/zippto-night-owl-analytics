# Bonus 1 - Do customers who order at night also order during the day?

## Question

Do customers who place at least one delivered night order also order during the day, and how does their daytime activity compare with customers who never order at night?

## Definitions

| Term | Definition |
|---|---|
| **Night user** | Customer with at least one delivered order at **00:00-03:59 IST** |
| **Non-night user** | Every other customer in the 42,000-row customer dimension (including customers with no post-launch delivered order) |
| **Daytime order** | Delivered order at **04:00-23:59 IST**; night orders are excluded from every daytime metric |
| **Window** | Since launch: **2026-09-28 00:00 IST** to the end of the dataset (last delivered order 2026-11-22 23:59:33 IST) |
| **Repeat daytime customer** | Customer with at least **two** daytime delivered orders |
| **Daytime AOV** | Total daytime GMV / total daytime orders (ratio of totals, not a mean of customer averages) |

Denominators:

- Cohort size = all customers in the cohort (42,000 total across both cohorts).
- "% with daytime orders" = customers with >= 1 daytime order / cohort size.
- Average daytime orders and GMV per customer = daytime total / cohort size (zero-order customers included).
- Repeat rate = repeat daytime customers / cohort size; a second figure uses daytime-active customers as its denominator.
- AOV uses daytime orders as its denominator.

This is a **descriptive cohort comparison**, not a randomised experiment. Night-user status is not randomly assigned, so no causal claim is made.

## Results

| Metric | Night users | Non-night users | Difference (night - non-night) |
|---|---:|---:|---:|
| Customers | 8,968 | 33,032 | -24,064 |
| Customers with >= 1 daytime order | 7,740 | 28,612 | -20,872 |
| % with daytime orders | 86.306869% | 86.619036% | **-0.312167 pp** |
| Daytime orders | 30,842 | 113,541 | -82,699 |
| Daytime GMV (INR) | 17,725,652.68 | 65,337,998.50 | -47,612,345.82 |
| Avg daytime orders / customer | 3.439117 | 3.437303 | **+0.001814** |
| Avg daytime GMV / customer (INR) | 1,976.544679 | 1,978.021267 | **-1.476588** |
| Daytime AOV (INR) | 574.724489 | 575.457311 | **-0.732822** |
| Repeat daytime customers | 6,224 | 22,931 | -16,707 |
| Repeat daytime rate, all customers | 69.402319% | 69.420562% | **-0.018243 pp** |
| Repeat daytime rate, daytime-active customers | 80.413437% | 80.144695% | **+0.268742 pp** |

## Interpretation

- **86.31%** of night users also placed a daytime order, versus **86.62%** of non-night users - a difference of about **-0.31 percentage points**.
- Average daytime orders per customer (3.439 vs 3.437), daytime GMV per customer (INR 1,976.54 vs 1,978.02) and daytime AOV (INR 574.72 vs 575.46) are very similar in the observed data. Statistical equivalence has not been established.
- Repeat daytime ordering is very similar: 69.40% vs 69.42% of all customers, or 80.41% vs 80.14% among customers with daytime orders.
- Night users do **not** show more daytime activity than non-night users in these data. The small differences are descriptive and should not be interpreted as an effect of night ordering.

### Proportion comparisons (95% CI)

Two-proportion z-tests with Wald 95% CIs for the difference (night minus non-night):

| Comparison | Night users | Non-night users | Difference | 95% CI for difference | p-value |
|---|---:|---:|---:|---|---:|
| % with daytime orders | 86.31% (7,740 / 8,968) | 86.62% (28,612 / 33,032) | -0.31 pp | [-1.11, +0.49] pp | 0.445 |
| Repeat daytime rate, all customers | 69.40% (6,224 / 8,968) | 69.42% (22,931 / 33,032) | -0.02 pp | [-1.09, +1.06] pp | 0.973 |
| Repeat daytime rate, daytime-active | 80.41% (6,224 / 7,740) | 80.14% (22,931 / 28,612) | +0.27 pp | [-0.73, +1.27] pp | 0.598 |

All three intervals include zero and none of the differences is statistically significant at the 5% level. This is **not** an equivalence test: non-significance does not establish that the cohorts are equivalent. No variance or distribution data are available for the mean-order, GMV or AOV comparisons, so confidence intervals for those means cannot be computed from the published aggregates.

## Limitations

- The comparison is observational; night and non-night cohorts may differ in unmeasured ways.
- Non-night users include 4,420 customers with no post-launch delivered order, which affects per-customer averages for both cohorts in the same denominator convention.
- Daytime AOV is a ratio of totals and is sensitive to the order mix.
- Refunded and cancelled orders are not daytime orders in this calculation; the input is the delivered-order clean file.
- No city, week or experiment-group split is published because that would require additional customer-level cross-tabs; none is fabricated here.

## Validation

The calculation was implemented twice in `tools/build_bonus_night_day.py`: pandas and SQLite SQL over the same delivered-order window. **SQL vs Python: PASS** (maximum absolute difference below 1e-6 for every metric). Only the two aggregate cohort rows in `data_public/night_day_cohorts.csv` are published - no customer IDs, order IDs or individual records.
