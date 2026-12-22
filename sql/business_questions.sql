-- Zippto Night Owl Analytics - Phase 2
-- Part A (12 business questions) and Part B (unit economics)
--
-- Tables are loaded by src/business_analysis.py from:
--   data/processed/orders_clean.csv      -> delivered
--   data/processed/refunds_clean.csv     -> refunds
--   data/processed/cancelled_clean.csv   -> cancelled
--   data/raw/customers.csv               -> customers
--   data/raw/experiment_assignment.csv   -> assignment
--   data/raw/stores.csv                  -> stores
--   data/raw/riders.csv                  -> riders
--   data/raw/cost_rider_by_hour.csv      -> rider_cost
--   data/processed/data_quality_report.json -> cleaning_metrics
--
-- Booleans are SQLite integers (0/1). All timestamps are IST.
-- "Since launch" = is_post_launch = 1 (2026-09-28 00:00 IST onwards).
-- Each query is delimited by a "-- name:" marker and executed by the Python
-- pipeline; the Python result for the same metric is compared against it.

-- name: q1_delivered_orders
SELECT COUNT(*) AS delivered_orders
FROM delivered;

-- name: q2_net_gmv_by_city
WITH delivered_launch AS (
    SELECT city, SUM(gmv) AS delivered_gmv
    FROM delivered
    WHERE is_post_launch = 1
    GROUP BY city
),
refund_launch AS (
    SELECT city, SUM(gmv) AS refund_gmv
    FROM refunds
    WHERE is_post_launch = 1
    GROUP BY city
),
cities AS (
    SELECT city FROM delivered_launch
    UNION
    SELECT city FROM refund_launch
),
combined AS (
    SELECT c.city,
           COALESCE(d.delivered_gmv, 0) AS delivered_gmv,
           COALESCE(r.refund_gmv, 0) AS refund_gmv,
           COALESCE(d.delivered_gmv, 0) + COALESCE(r.refund_gmv, 0) AS net_gmv
    FROM cities c
    LEFT JOIN delivered_launch d ON c.city = d.city
    LEFT JOIN refund_launch r ON c.city = r.city
)
SELECT city,
       ROUND(delivered_gmv, 2) AS delivered_gmv,
       ROUND(refund_gmv, 2) AS refund_gmv,
       ROUND(net_gmv, 2) AS net_gmv,
       RANK() OVER (ORDER BY net_gmv DESC) AS net_gmv_rank
FROM combined
ORDER BY net_gmv DESC, city;

-- name: q3_night_share
SELECT
    SUM(CASE WHEN is_night = 1 THEN 1 ELSE 0 END) AS night_orders,
    COUNT(*) AS delivered_orders,
    ROUND(100.0 * SUM(CASE WHEN is_night = 1 THEN 1 ELSE 0 END) / COUNT(*), 6) AS night_share_pct
FROM delivered
WHERE is_post_launch = 1;

-- name: q4_aov_night_day
SELECT CASE WHEN is_night = 1 THEN 'night' ELSE 'day' END AS period,
       COUNT(*) AS orders,
       ROUND(AVG(gmv), 6) AS aov
FROM delivered
WHERE is_post_launch = 1
GROUP BY period
ORDER BY period;

-- name: q5_on_time_night_day
SELECT CASE WHEN is_night = 1 THEN 'night' ELSE 'day' END AS period,
       COUNT(*) AS orders,
       SUM(CASE WHEN on_time = 1 THEN 1 ELSE 0 END) AS on_time_orders,
       ROUND(100.0 * SUM(CASE WHEN on_time = 1 THEN 1 ELSE 0 END) / COUNT(*), 6) AS on_time_pct
FROM delivered
WHERE is_post_launch = 1
GROUP BY period
ORDER BY period;

-- name: q6_contribution_margin_night_day
WITH base AS (
    SELECT d.*, rc.rider_cost_per_order
    FROM delivered d
    JOIN rider_cost rc ON d.hour_ist = rc.hour
    WHERE d.is_post_launch = 1
),
calc AS (
    SELECT CASE WHEN is_night = 1 THEN 'night' ELSE 'day' END AS period,
           COUNT(*) AS orders,
           SUM(gmv) AS gmv,
           SUM(discount) AS discount,
           SUM(0.22 * (gmv - discount)) AS net_goods_revenue,
           SUM(delivery_fee) AS delivery_fee,
           SUM(rider_cost_per_order) AS rider_cost,
           SUM(7.0) AS packaging_cost,
           SUM(night_store_cost_since_launch_inr) AS night_store_cost,
           SUM(0.22 * (gmv - discount) + delivery_fee - rider_cost_per_order
               - 7.0 - night_store_cost_since_launch_inr) AS contribution_margin
    FROM base
    GROUP BY period
)
SELECT period,
       orders,
       ROUND(gmv, 2) AS gmv,
       ROUND(discount, 2) AS discount,
       ROUND(net_goods_revenue, 2) AS net_goods_revenue,
       ROUND(delivery_fee, 2) AS delivery_fee,
       ROUND(rider_cost, 2) AS rider_cost,
       ROUND(packaging_cost, 2) AS packaging_cost,
       ROUND(night_store_cost, 2) AS night_store_cost,
       ROUND(contribution_margin, 2) AS contribution_margin,
       ROUND(contribution_margin / orders, 6) AS cm_per_order
FROM calc
ORDER BY period;

-- name: q7_city_night_cm
WITH base AS (
    SELECT d.*, rc.rider_cost_per_order
    FROM delivered d
    JOIN rider_cost rc ON d.hour_ist = rc.hour
    WHERE d.is_post_launch = 1 AND d.is_night = 1
),
calc AS (
    SELECT city,
           COUNT(*) AS night_orders,
           SUM(0.22 * (gmv - discount) + delivery_fee - rider_cost_per_order
               - 7.0 - night_store_cost_since_launch_inr) AS contribution_margin
    FROM base
    GROUP BY city
)
SELECT city,
       night_orders,
       ROUND(contribution_margin, 2) AS contribution_margin,
       ROUND(contribution_margin / night_orders, 6) AS cm_per_order,
       RANK() OVER (ORDER BY contribution_margin / night_orders ASC) AS most_negative_rank
FROM calc
ORDER BY cm_per_order ASC, city;

-- name: q8_night_repeat_rate
WITH night_orders AS (
    SELECT customer_id, COUNT(*) AS n
    FROM delivered
    WHERE is_post_launch = 1 AND is_night = 1
    GROUP BY customer_id
)
SELECT COUNT(*) AS customers_with_night_order,
       SUM(CASE WHEN n >= 2 THEN 1 ELSE 0 END) AS repeat_customers,
       ROUND(100.0 * SUM(CASE WHEN n >= 2 THEN 1 ELSE 0 END) / COUNT(*), 6) AS repeat_rate_pct
FROM night_orders;

-- name: q9_refund_rate_night_day
WITH deliv AS (
    SELECT CASE WHEN is_night = 1 THEN 'night' ELSE 'day' END AS period,
           SUM(gmv) AS delivered_gmv
    FROM delivered
    WHERE is_post_launch = 1
    GROUP BY period
),
ref AS (
    SELECT CASE WHEN d.is_night = 1 THEN 'night' ELSE 'day' END AS period,
           SUM(-r.gmv) AS refunded_gmv
    FROM refunds r
    JOIN delivered d ON r.base_order_id = d.order_id
    WHERE d.is_post_launch = 1
    GROUP BY period
)
SELECT d.period,
       ROUND(d.delivered_gmv, 2) AS delivered_gmv,
       ROUND(COALESCE(r.refunded_gmv, 0), 2) AS refunded_gmv,
       ROUND(100.0 * COALESCE(r.refunded_gmv, 0) / d.delivered_gmv, 6) AS refund_rate_pct
FROM deliv d
LEFT JOIN ref r ON d.period = r.period
ORDER BY d.period;

-- name: q10_duplicate_rows_removed
SELECT value AS duplicate_extra_rows_removed
FROM cleaning_metrics
WHERE metric = 'duplicate_extra_rows_removed';

-- name: q11_raw_utc_timestamp_rows
SELECT value AS raw_utc_timestamp_rows
FROM cleaning_metrics
WHERE metric = 'raw_utc_timestamp_rows';

-- name: q12_night_orders_per_user
WITH users AS (
    SELECT experiment_group, COUNT(*) AS assigned_users
    FROM assignment
    GROUP BY experiment_group
),
night AS (
    SELECT a.experiment_group, COUNT(*) AS night_orders
    FROM delivered d
    JOIN assignment a ON d.customer_id = a.customer_id
    WHERE d.is_post_launch = 1 AND d.is_night = 1
    GROUP BY a.experiment_group
)
SELECT u.experiment_group,
       u.assigned_users,
       COALESCE(n.night_orders, 0) AS night_orders,
       ROUND(1.0 * COALESCE(n.night_orders, 0) / u.assigned_users, 6) AS night_orders_per_user
FROM users u
LEFT JOIN night n ON u.experiment_group = n.experiment_group
ORDER BY u.experiment_group;

-- name: q12_lift
WITH users AS (
    SELECT experiment_group, COUNT(*) AS assigned_users
    FROM assignment
    GROUP BY experiment_group
),
night AS (
    SELECT a.experiment_group, COUNT(*) AS night_orders
    FROM delivered d
    JOIN assignment a ON d.customer_id = a.customer_id
    WHERE d.is_post_launch = 1 AND d.is_night = 1
    GROUP BY a.experiment_group
),
rates AS (
    SELECT u.experiment_group,
           1.0 * COALESCE(n.night_orders, 0) / u.assigned_users AS rate
    FROM users u
    LEFT JOIN night n ON u.experiment_group = n.experiment_group
)
SELECT ROUND(
           100.0 * (
               MAX(CASE WHEN experiment_group = 'free_delivery' THEN rate END)
               - MAX(CASE WHEN experiment_group = 'control' THEN rate END)
           ) / MAX(CASE WHEN experiment_group = 'control' THEN rate END),
           6
       ) AS lift_pct
FROM rates;

-- ---------------------------------------------------------------------------
-- Part B - unit economics (since launch, delivered orders)
-- ---------------------------------------------------------------------------

-- name: b_hour_cm
WITH base AS (
    SELECT d.*, rc.rider_cost_per_order
    FROM delivered d
    JOIN rider_cost rc ON d.hour_ist = rc.hour
    WHERE d.is_post_launch = 1
),
calc AS (
    SELECT hour_ist,
           COUNT(*) AS orders,
           SUM(gmv) AS gmv,
           SUM(discount) AS discount,
           SUM(0.22 * (gmv - discount)) AS net_goods_revenue,
           SUM(delivery_fee) AS delivery_fee,
           SUM(rider_cost_per_order) AS rider_cost,
           SUM(7.0) AS packaging_cost,
           SUM(night_store_cost_since_launch_inr) AS night_store_cost,
           SUM(0.22 * (gmv - discount) + delivery_fee - rider_cost_per_order
               - 7.0 - night_store_cost_since_launch_inr) AS contribution_margin
    FROM base
    GROUP BY hour_ist
)
SELECT hour_ist,
       orders,
       ROUND(gmv, 2) AS gmv,
       ROUND(discount, 2) AS discount,
       ROUND(net_goods_revenue, 2) AS net_goods_revenue,
       ROUND(delivery_fee, 2) AS delivery_fee,
       ROUND(rider_cost, 2) AS rider_cost,
       ROUND(packaging_cost, 2) AS packaging_cost,
       ROUND(night_store_cost, 2) AS night_store_cost,
       ROUND(contribution_margin, 2) AS contribution_margin,
       ROUND(contribution_margin / orders, 6) AS cm_per_order
FROM calc
ORDER BY hour_ist;

-- name: b_city_cm
WITH base AS (
    SELECT d.*, rc.rider_cost_per_order
    FROM delivered d
    JOIN rider_cost rc ON d.hour_ist = rc.hour
    WHERE d.is_post_launch = 1
),
calc AS (
    SELECT city,
           COUNT(*) AS orders,
           SUM(gmv) AS gmv,
           SUM(discount) AS discount,
           SUM(0.22 * (gmv - discount)) AS net_goods_revenue,
           SUM(delivery_fee) AS delivery_fee,
           SUM(rider_cost_per_order) AS rider_cost,
           SUM(7.0) AS packaging_cost,
           SUM(night_store_cost_since_launch_inr) AS night_store_cost,
           SUM(0.22 * (gmv - discount) + delivery_fee - rider_cost_per_order
               - 7.0 - night_store_cost_since_launch_inr) AS contribution_margin
    FROM base
    GROUP BY city
)
SELECT city,
       orders,
       ROUND(gmv, 2) AS gmv,
       ROUND(discount, 2) AS discount,
       ROUND(net_goods_revenue, 2) AS net_goods_revenue,
       ROUND(delivery_fee, 2) AS delivery_fee,
       ROUND(rider_cost, 2) AS rider_cost,
       ROUND(packaging_cost, 2) AS packaging_cost,
       ROUND(night_store_cost, 2) AS night_store_cost,
       ROUND(contribution_margin, 2) AS contribution_margin,
       ROUND(contribution_margin / orders, 6) AS cm_per_order
FROM calc
ORDER BY cm_per_order ASC, city;

-- name: b_city_hour_band_cm
WITH base AS (
    SELECT d.*,
           rc.rider_cost_per_order,
           CASE
               WHEN d.hour_ist BETWEEN 0 AND 3 THEN '00-03 Night'
               WHEN d.hour_ist BETWEEN 4 AND 7 THEN '04-07 Early morning'
               WHEN d.hour_ist BETWEEN 8 AND 11 THEN '08-11 Morning'
               WHEN d.hour_ist BETWEEN 12 AND 15 THEN '12-15 Midday'
               WHEN d.hour_ist BETWEEN 16 AND 19 THEN '16-19 Evening'
               ELSE '20-23 Late night'
           END AS hour_band
    FROM delivered d
    JOIN rider_cost rc ON d.hour_ist = rc.hour
    WHERE d.is_post_launch = 1
),
calc AS (
    SELECT city,
           hour_band,
           COUNT(*) AS orders,
           SUM(gmv) AS gmv,
           SUM(discount) AS discount,
           SUM(0.22 * (gmv - discount)) AS net_goods_revenue,
           SUM(delivery_fee) AS delivery_fee,
           SUM(rider_cost_per_order) AS rider_cost,
           SUM(7.0) AS packaging_cost,
           SUM(night_store_cost_since_launch_inr) AS night_store_cost,
           SUM(0.22 * (gmv - discount) + delivery_fee - rider_cost_per_order
               - 7.0 - night_store_cost_since_launch_inr) AS contribution_margin
    FROM base
    GROUP BY city, hour_band
)
SELECT city,
       hour_band,
       orders,
       ROUND(gmv, 2) AS gmv,
       ROUND(discount, 2) AS discount,
       ROUND(net_goods_revenue, 2) AS net_goods_revenue,
       ROUND(delivery_fee, 2) AS delivery_fee,
       ROUND(rider_cost, 2) AS rider_cost,
       ROUND(packaging_cost, 2) AS packaging_cost,
       ROUND(night_store_cost, 2) AS night_store_cost,
       ROUND(contribution_margin, 2) AS contribution_margin,
       ROUND(contribution_margin / orders, 6) AS cm_per_order
FROM calc
ORDER BY city, hour_band;
