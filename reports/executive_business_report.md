# Zippto Night Owl Analytics - Executive Business Report

**Phase 4 | 22 December 2026**

Sources: validated Phase 1 cleaned datasets, Phase 2 SQL/Python analysis, Phase 3 dashboard data layer, and the Phase 4 forecast/audit. No raw data was modified.

---

## 1. Executive summary

- **Night delivery is real demand but currently loss-making.** Since launch there were **29,343 night delivered orders**, **16.89%** of the **173,726** delivered orders. Night AOV is **INR 475.08** versus **INR 575.30** by day, while night on-time is **80.31%** versus **66.58%**.
- **Night contribution margin is negative: INR -668,313 (-22.78 per order)**, versus **INR +14,030,314 (+97.17 per order)** by day. Before the allocated store fixed cost, night orders contribute **INR 48.71 per order**; the **INR 2,097,600** night store pool is what pushes the total below zero.
- **Break-even is about 43,063 night orders** at observed average fee, rider and packaging economics, versus **29,343 actual**. Even at the control group's INR 25 night fee, break-even would be about **33,760**.
- **Free night delivery increases frequency, not conversion.** Orders per assigned user rose **14.85%** (p = 1.66e-10) and the night repeat rate rose **4.85 percentage points (+5.83% relative)** (p = 5.15e-11), but conversion rose only **1.67%** (p = 0.377, not significant), AOV was flat (+0.21%, p = 0.707), and contribution margin per assigned user fell **INR 19.30** (p = 4.08e-175). The weekly lift decayed from **+36.57%** in week 1 to **-0.03%** in week 8.
- **Recommendation: do not expand night operations yet.** Continue at current scale under a four-week margin-recovery plan, stop or narrow blanket free delivery, and prioritise Hyderabad/Gurugram fixed-cost density. Expansion should require four consecutive weeks of non-negative night CM per order.

## 2. Business problem

Zippto launched night delivery in week 9 (28 September 2026) across four cities: Bengaluru, Mumbai, Gurugram and Hyderabad. Management needs to know whether night operations are commercially viable, whether the free-delivery experiment should continue, which city needs attention first, and what to measure before expanding.

The data answers these questions with 16 weeks of orders, 42,000 assigned experiment users, store/rider dimensions, hour-based rider costs and a night store-cost pool. It does **not** contain acquisition cost, customer lifetime value, elasticity or future demand, so recommendations are limited to observed economics.

## 3. Financial calculation audit

### 3.1 Formula used everywhere

```
net goods revenue = 22% x (GMV - discount)
net revenue       = net goods revenue + delivery fee
contribution margin = net revenue - rider cost - INR 7 packaging - allocated night store cost
```

This matches `cost_sheet.json`: *"Net revenue = 22% of (GMV - discount) + delivery fee. Night store cost applies to night-enabled stores for every night (00:00-04:00 IST) since launch, spread over that store-night's orders."*

### 3.2 What was independently checked

| Item | Finding | Evidence |
|---|---|---|
| Contribution margin identity | **Reconciles exactly** | Day: 17,901,519.76 + 2,165,745 - 5,026,270 - 1,010,681 - 0 = **14,030,313.76**. Night: 2,996,856.57 + 339,725 - 1,701,894 - 205,401 - 2,097,600 = **-668,313.43** |
| 22% gross margin | Applied to **(GMV - discount)**, not to GMV | Night: 2,996,856.57 / (13,940,154.26 - 318,078.94) = 0.22 exactly |
| Discounts | Subtracted before the margin; no real delivered order has discount > GMV | Max discount / GMV = 15.0% |
| Delivery fee | Added at face value (not multiplied by 22%) | Day fee is INR 15.00 on every order; night free-delivery orders pay 0, control night orders pay 25 |
| Free-delivery treatment | **Perfect fee compliance in delivered data** | Post-launch night: control 13,589 orders all at INR 25; free delivery 15,754 orders all at INR 0. Day: both groups INR 15 |
| Refunds | Separate `-R` rows, all linked to a delivered order; **not netted into Q6 margin** | 10,005 refunds, mean -60% of original GMV, range -20% to -100%. Net GMV and refund rate handle them separately |
| Rider costs | Per order from the IST hour grid | Night 1,701,894 / 29,343 = **INR 58.00 exactly**; 24/24 hours present |
| Packaging | INR 7 per delivered order | Night 205,401 / 7 = 29,343; day 1,010,681 / 7 = 144,383 |
| Night store cost | INR 2,300 x 16 stores x 57 nights = **INR 2,097,600** | 912 store-nights, **16 empty store-nights** included |
| Test orders | Excluded from all business metrics | 917 raw test rows = 900 unique orders after the approved dedupe |

### 3.3 Ambiguities documented (not silently resolved)

1. **Refund treatment in margin.** Q6 uses positive delivered orders only. If refunds were charged at the 22% goods-margin rate, night margin would fall further. The approved definition keeps refunds in net GMV and the refund rate; this report does not change that.
2. **Store-cost denominator.** Phase 2 spreads each store pool over **29,343 delivered night orders** (average INR 71.48/order). If the **31,449** all-status night orders (including 2,106 cancelled) shared the pool, the average would be **INR 66.70**. The approved definition uses delivered orders.
3. **Period-level vs store-night allocation.** The approved Phase 1 definition spreads each store's 57-night pool over its period night orders. A strict per-store-night spread would give different per-order values but the same total pool.
4. **Rider hour is IST.** The file does not state a timezone. The 04:00 drop from INR 58 to INR 42 supports the IST interpretation.
5. **Delivery fee is revenue, not a cost offset.** The cost sheet treats it as revenue. The free-delivery experiment therefore reduces margin by waiving it.
6. **Gross margin on goods.** 22% is applied to net merchandise value. It is not a cost-of-goods estimate and does not include wastage.
7. **Rounding.** The CSV allocation sums to **2,097,599.999157**, a difference of **INR 0.000843** from the pool.

### 3.4 Refund treatment in contribution margin

The official Q6 result **excludes refunds** from contribution margin. This follows the assignment definition: Q6 asks for "net revenue after discounts, minus rider cost, packaging and night store cost", and `questions.md` states that refunds are separate negative rows linked by `order_id`, answered on delivered orders. Refunds are already included in **net GMV (Q2)** and **refund rate (Q9)**.

Economically, a refund does reduce value. Two alternative treatments are shown for transparency; **neither replaces the official result**:

| Treatment | Night CM | Night CM/order | Day CM | Day CM/order |
|---|---:|---:|---:|---:|
| **Official (refunds excluded)** | **-668,313.43** | **-22.78** | **14,030,313.76** | **97.17** |
| Sensitivity A: refund at the 22% goods-margin rate | -751,693.05 | -25.62 | 13,699,481.55 | 94.88 |
| Sensitivity B: full refund reversal | -1,047,311.71 | -35.69 | 12,526,531.01 | 86.76 |

- **Sensitivity A** is the treatment most consistent with the cost-sheet formula: a refund reverses merchandise value, so net goods revenue falls by 22% of the refunded GMV. It lowers night CM by **INR 83,380**.
- **Sensitivity B** is an upper bound: it assumes the entire refunded GMV is lost while rider and packaging costs are unchanged. The refund rows carry zero delivery fee and no rider/packaging reversal, so a full refund reversal is not supported by the data.
- **Recommended interpretation:** keep the official CM, report net GMV and the refund rate beside it, and use Sensitivity A if management wants an all-in merchandise margin. Do not use Sensitivity B as the headline without also modelling reversed delivery fees and costs.

**Audit conclusion: no correction to the approved Phase 2 results is required.** The identities, cost bases and treatment compliance reconcile. The ambiguities above are definitional, not arithmetic errors.

## 4. Key findings - the 12 business questions

| # | Question | Verified answer |
|---|---|---|
| Q1 | Cleaned delivered orders, 16 weeks | **316,981** |
| Q2 | Net GMV by city since launch | **Bengaluru 32,123,771.74 (#1)**; Mumbai 29,164,027.49; Gurugram 17,017,372.66; Hyderabad 16,815,852.52 |
| Q3 | Night order share since launch | **16.89%** (29,343 / 173,726) |
| Q4 | AOV night vs day | day **575.30**, night **475.08** |
| Q5 | On-time night vs day | day **66.58%**, night **80.31%** |
| Q6 | Contribution margin per order | day **+97.17**, night **-22.78** |
| Q7 | Most negative city night CM/order | **Hyderabad -53.96 (#1)**, Gurugram -52.41, Mumbai -10.43, Bengaluru -2.68 |
| Q8 | Night repeat rate | **85.72%** (7,687 / 8,968 night customers) |
| Q9 | Refund rate night vs day | day **1.81%**, night **2.72%** |
| Q10 | Duplicate extra rows removed | **3,702** |
| Q11 | Raw UTC timestamp rows | **102,224** |
| Q12 | Night orders per assigned user | control **0.6501**, free delivery **0.7467**, **lift +14.85%** |

## 5. Night vs day performance

| Metric | Night (00:00-04:00) | Day | Gap |
|---|---:|---:|---:|
| Delivered orders since launch | 29,343 | 144,383 | night = 16.89% |
| GMV | 13,940,154.26 | 83,063,651.18 | night AOV 17.4% lower |
| AOV | 475.08 | 575.30 | -100.22 |
| On-time % | 80.31% | 66.58% | **+13.73 pp better** |
| Refund rate | 2.72% | 1.81% | +0.91 pp worse |
| Contribution margin | -668,313.43 | 14,030,313.76 | night is negative |
| CM per order | -22.78 | 97.17 | -119.95 |

Night operations deliver better service but lower basket value and materially worse margin. The margin gap is dominated by the fixed store pool (71.48/order) and the higher night rider cost (58 vs a day average of 34.81).

## 6. City-level profitability

Night economics by city (since launch):

| City | Night orders | Night CM | Night CM/order | Store cost/order | CM/order before fixed store cost |
|---|---:|---:|---:|---:|---:|
| Hyderabad | 5,061 | -273,096.17 | **-53.96** | 103.62 | 49.65 |
| Gurugram | 5,239 | -274,579.95 | **-52.41** | 100.10 | 47.68 |
| Mumbai | 8,973 | -93,621.58 | -10.43 | 58.44 | 48.01 |
| Bengaluru | 10,070 | -27,015.72 | -2.68 | 52.08 | 49.39 |

Each city carries the same **INR 524,400** store pool (4 night-enabled stores x INR 131,100), so low-volume cities carry far more fixed cost per order. Before fixed store cost, all four cities are similar and positive (INR 47.68-49.65/order). **The city problem is fixed-cost density, not per-order variable economics.**

Net GMV ranking is different: Bengaluru (32.12M) leads, followed by Mumbai (29.16M), Gurugram (17.02M) and Hyderabad (16.82M).

## 7. Unit economics

| Component (since launch) | Day | Night |
|---|---:|---:|
| Orders | 144,383 | 29,343 |
| GMV | 83,063,651.18 | 13,940,154.26 |
| Discount | 1,693,106.82 | 318,078.94 |
| Net goods revenue (22%) | 17,901,519.76 | 2,996,856.57 |
| Delivery fee | 2,165,745.00 | 339,725.00 |
| Rider cost | 5,026,270.00 | 1,701,894.00 |
| Packaging | 1,010,681.00 | 205,401.00 |
| Night store cost | 0.00 | 2,097,600.00 |
| **Contribution margin** | **14,030,313.76** | **-668,313.43** |
| **CM per order** | **97.17** | **-22.78** |

**Break-even sensitivity (planning calculation, not a forecast):**

| Scenario | Per-order contribution before fixed cost | Break-even night orders |
|---|---:|---:|
| Observed blended fee (INR 11.58) | 48.71 | **43,063** |
| Free delivery (fee 0) | 37.13 | **56,491** |
| Control night fee (INR 25) | 62.13 | **33,760** |

A **INR 100,000** reduction in the night store pool lowers break-even by about **2,053 orders**. Each additional **1,000 night orders** at the observed per-order contribution adds about **INR 48,710** before fixed costs.

## 8. Customer retention and repeat behaviour

- **Night repeat rate: 85.72%** - 7,687 of 8,968 customers with at least one night order placed two or more.
- Experiment repeat rate: **83.26% control vs 88.11% free delivery** (+4.85 pp, p = 5.15e-11).
- Night-order frequency among assigned users (control vs free): 0 orders 16,476 vs 16,556; 1 order 741 vs 540; 2 orders 1,116 vs 940; 3+ orders 2,569 vs 3,062.
- There are **no pre-launch night orders** by construction - night delivery began at launch - so all night repeat behaviour is post-launch.
- Repeat customers are already the core of night demand: the mean night orders per night customer is **3.07 in control and 3.47 in free delivery**.

## 9. Experiment results and statistical interpretation

Customer-level intent-to-treat comparison, 42,000 assigned users (free delivery 21,098; control 20,902):

| Metric | Control | Free delivery | Difference | Lift | p-value |
|---|---:|---:|---:|---:|---:|
| Night conversion | 21.18% | 21.53% | +0.35 pp | +1.67% | 0.377 |
| Night orders / assigned user | 0.6501 | 0.7467 | +0.0966 | **+14.85%** | 1.66e-10 |
| Night AOV | 474.54 | 475.54 | +0.99 | +0.21% | 0.707 |
| Night CM / assigned user | -6.22 | -25.51 | **-19.30** | n/a (negative baseline) | 4.08e-175 |
| Night repeat rate | 83.26% | 88.11% | +4.85 pp | **+5.83%** | 5.15e-11 |

**Interpretation.** Free delivery did not bring more customers into night ordering (conversion is flat and not significant). It increased how often existing night customers ordered, and that frequency gain is statistically strong. AOV did not move. Because the delivery fee was waived, contribution margin per assigned user fell sharply. The weekly lift decayed from +36.57% to -0.03%, consistent with a novelty effect rather than a durable step-change. Balance checks are practically clean: all pre-launch SMDs are below 0.04 (city p = 0.492; tenure p = 0.0088; pre-order share p = 0.0017). P-values are two-sided and not corrected for multiple testing, so they are exploratory.

## 10. Business risks

1. **Night operations lose money at current scale.** INR -668,313 since launch; fixed store cost is 2.1M.
2. **Free delivery is margin-destructive as implemented.** CM per user is INR 19.30 lower; the frequency gain decays by week 8.
3. **Refund rate is higher at night** (2.72% vs 1.81%).
4. **Night AOV is lower** (475 vs 575), so volume must carry more of the fixed cost.
5. **The forecast is fragile.** Only eight post-launch weeks exist; the naive baseline beat damped Holt on the held-out weeks (MAE 84.50 vs 124.13).
6. **Allocation assumptions matter.** Different store-cost denominators or refund treatment would change per-order margins.
7. **Experiment inference is exploratory.** No multiplicity correction; AOV clustering caveat.

## 11. Data limitations

- Eight post-launch weeks and eight pre-launch weeks; no longer history for seasonality.
- Store cost is an allocated fixed pool, not observed rent; per-store-night attribution is an assumption.
- Rider cost is a per-order grid by hour, not rider payroll.
- No acquisition cost, customer lifetime value, price elasticity or competitor data.
- Refunds are netted in net GMV but not in contribution margin.
- Experiment assignment occurred at launch; balance is checked, not guaranteed by pre-randomisation.
- The forecast is a planning estimate, **not a guarantee**.

## 12. What I would do as a Data Analyst

- **Most surprising finding:** night delivery is *operationally better* but *economically worse*. Night on-time is 80.31% versus 66.58% by day, yet night CM is -22.78/order versus +97.17. The second surprise is that free delivery's weekly lift decays from +36.57% to -0.03% by week 8, which looks like novelty rather than durable growth.
- **Business assumption that needed validation:** that the night store pool is unavoidable at its current footprint. The store cost is 71.48/order blended and 100.10-103.62/order in Gurugram and Hyderabad; that assumption, not the per-order variable economics (which are positive at INR 47.68-49.65 before fixed cost), drives the city differences. I would validate actual lease/staffing commitments and whether the footprint can flex by city and night.
- **Recommendation with the strongest evidence:** rework or stop blanket free night delivery. It comes from a customer-level randomised comparison with clear direction: orders/user +14.85% (p = 1.66e-10), repeat rate +4.85 percentage points (+5.83% relative) (p = 5.15e-11), but CM/user -19.30 (p = 4.08e-175) and no conversion or AOV gain. The night-expansion recommendation is directionally supported but depends more on the store-cost allocation assumption.
- **Additional data that would improve the analysis:** actual store rent, staffing and avoidable fixed costs; rider utilisation and pay; customer acquisition cost and lifetime value; delivery-fee and free-delivery price elasticity; refund reasons; competitor night pricing; and a longer post-launch history for seasonality. These would turn the mechanical sensitivities into causal business cases.

## 13. Three prioritised recommendations

### 1. Do not expand night operations yet - close the fixed-cost gap first

**Supporting metrics:** night CM INR -668,313 (-22.78/order), fixed store pool INR 2,097,600 (71.48/order), break-even **43,063** orders versus **29,343 actual** (INR 25-fee scenario: 33,760).

**Expected business impact (calculated, not forecast):** reducing the store pool by INR 100,000 lowers break-even by **2,053 orders**; adding 1,000 night orders at current per-order contribution adds **INR 48,710** before fixed costs. A combination of fixed-cost reduction and density growth is required; neither alone closes the 13,720-order gap at current volume.

### 2. Stop or narrow blanket free night delivery

**Supporting metrics:** orders/user +14.85%, repeat +4.85 percentage points (+5.83% relative), but conversion +1.67% (p = 0.377), AOV +0.21% (p = 0.707), CM/user **-19.30** (p = 4.08e-175), weekly lift decayed to -0.03%.

**Expected business impact (mechanical, holding volume constant):** restoring the INR 25 fee on the 15,754 treatment night orders would add **INR 393,850** of contribution. Actual impact would be smaller if the fee reduces order volume; that demand response has not been estimated. If free delivery continues, target it at customers or baskets where incremental margin is positive and measure it.

### 3. Prioritise Hyderabad and Gurugram for night fixed-cost density

**Supporting metrics:** night CM/order **-53.96** (Hyderabad) and **-52.41** (Gurugram) versus -2.68 (Bengaluru) and -10.43 (Mumbai); store cost/order **103.62** and **100.10** versus 52.08 and 58.44.

**Expected business impact (calculated sensitivity, same fixed pool):** a 10% increase in night volume raises CM/order by about **INR 9.42** in Hyderabad and **INR 9.10** in Gurugram. Alternatively, consolidating store coverage or renegotiating the fixed pool lowers the required volume one-for-one with the pool reduction. This is a sensitivity, not a demand forecast.
