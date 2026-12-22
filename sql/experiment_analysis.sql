-- Zippto Night Owl Analytics - Phase 2
-- Part C: customer-level experiment analysis (free_delivery vs control)
--
-- Tables loaded by src/experiment_analysis.py from:
--   data/processed/orders_clean.csv   -> delivered
--   data/raw/experiment_assignment.csv -> assignment
--   data/raw/customers.csv            -> customers
--   data/raw/cost_rider_by_hour.csv   -> rider_cost
--
-- Booleans are SQLite integers (0/1). All timestamps are IST.
-- Treatment is assigned at customer level: every denominator is a count of
-- assigned users, never a count of orders.

-- name: e_city_balance
SELECT c.city,
       a.experiment_group,
       COUNT(*) AS users
FROM assignment a
JOIN customers c ON a.customer_id = c.customer_id
GROUP BY c.city, a.experiment_group
ORDER BY c.city, a.experiment_group;

-- name: e_characteristic_balance
WITH pre AS (
    SELECT customer_id,
           COUNT(*) AS pre_orders,
           SUM(gmv) AS pre_gmv,
           SUM(CASE WHEN is_night = 1 THEN 1 ELSE 0 END) AS pre_night_orders
    FROM delivered
    WHERE is_post_launch = 0
    GROUP BY customer_id
),
base AS (
    SELECT a.customer_id,
           a.experiment_group,
           c.signup_date,
           COALESCE(p.pre_orders, 0) AS pre_orders,
           COALESCE(p.pre_gmv, 0) AS pre_gmv,
           COALESCE(p.pre_night_orders, 0) AS pre_night_orders
    FROM assignment a
    JOIN customers c ON a.customer_id = c.customer_id
    LEFT JOIN pre p ON a.customer_id = p.customer_id
)
SELECT experiment_group,
       COUNT(*) AS users,
       ROUND(AVG(pre_orders), 6) AS avg_pre_orders,
       ROUND(AVG(pre_gmv), 6) AS avg_pre_gmv,
       ROUND(AVG(pre_night_orders), 6) AS avg_pre_night_orders,
       ROUND(AVG(CASE WHEN pre_orders > 0 THEN pre_gmv / pre_orders END), 6) AS avg_pre_aov,
       ROUND(AVG(julianday('2026-09-28') - julianday(signup_date)), 6) AS avg_tenure_days,
       ROUND(AVG(CASE WHEN pre_orders > 0 THEN 1.0 ELSE 0 END), 6) AS share_with_pre_order
FROM base
GROUP BY experiment_group
ORDER BY experiment_group;

-- name: e_user_night_orders
WITH per_user AS (
    SELECT a.customer_id,
           a.experiment_group,
           COUNT(d.order_id) AS night_orders
    FROM assignment a
    LEFT JOIN delivered d
        ON a.customer_id = d.customer_id
       AND d.is_post_launch = 1
       AND d.is_night = 1
    GROUP BY a.customer_id, a.experiment_group
)
SELECT experiment_group,
       COUNT(*) AS assigned_users,
       SUM(CASE WHEN night_orders > 0 THEN 1 ELSE 0 END) AS users_with_night_order,
       ROUND(100.0 * SUM(CASE WHEN night_orders > 0 THEN 1 ELSE 0 END) / COUNT(*), 6) AS conversion_pct,
       SUM(night_orders) AS night_orders,
       ROUND(1.0 * SUM(night_orders) / COUNT(*), 6) AS night_orders_per_user,
       SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) AS repeat_customers,
       ROUND(
           100.0 * SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END)
           / NULLIF(SUM(CASE WHEN night_orders > 0 THEN 1 ELSE 0 END), 0),
           6
       ) AS repeat_rate_pct
FROM per_user
GROUP BY experiment_group
ORDER BY experiment_group;

-- name: e_frequency_distribution
WITH per_user AS (
    SELECT a.customer_id,
           a.experiment_group,
           COUNT(d.order_id) AS night_orders
    FROM assignment a
    LEFT JOIN delivered d
        ON a.customer_id = d.customer_id
       AND d.is_post_launch = 1
       AND d.is_night = 1
    GROUP BY a.customer_id, a.experiment_group
)
SELECT experiment_group,
       SUM(CASE WHEN night_orders = 0 THEN 1 ELSE 0 END) AS users_0,
       SUM(CASE WHEN night_orders = 1 THEN 1 ELSE 0 END) AS users_1,
       SUM(CASE WHEN night_orders = 2 THEN 1 ELSE 0 END) AS users_2,
       SUM(CASE WHEN night_orders >= 3 THEN 1 ELSE 0 END) AS users_3plus,
       ROUND(AVG(night_orders), 6) AS mean_per_assigned_user,
       ROUND(AVG(CASE WHEN night_orders > 0 THEN night_orders END), 6) AS mean_per_night_customer
FROM per_user
GROUP BY experiment_group
ORDER BY experiment_group;

-- name: e_aov_night
SELECT a.experiment_group,
       COUNT(*) AS night_orders,
       ROUND(SUM(d.gmv), 2) AS night_gmv,
       ROUND(AVG(d.gmv), 6) AS aov
FROM delivered d
JOIN assignment a ON d.customer_id = a.customer_id
WHERE d.is_post_launch = 1 AND d.is_night = 1
GROUP BY a.experiment_group
ORDER BY a.experiment_group;

-- name: e_cm_per_user
WITH order_cm AS (
    SELECT a.customer_id,
           a.experiment_group,
           SUM(0.22 * (d.gmv - d.discount) + d.delivery_fee
               - rc.rider_cost_per_order - 7.0
               - d.night_store_cost_since_launch_inr) AS night_cm
    FROM delivered d
    JOIN assignment a ON d.customer_id = a.customer_id
    JOIN rider_cost rc ON d.hour_ist = rc.hour
    WHERE d.is_post_launch = 1 AND d.is_night = 1
    GROUP BY a.customer_id, a.experiment_group
),
users AS (
    SELECT experiment_group, COUNT(*) AS assigned_users
    FROM assignment
    GROUP BY experiment_group
)
SELECT u.experiment_group,
       u.assigned_users,
       ROUND(COALESCE(SUM(o.night_cm), 0), 2) AS total_night_cm,
       ROUND(COALESCE(SUM(o.night_cm), 0) / u.assigned_users, 6) AS cm_per_user
FROM users u
LEFT JOIN order_cm o ON u.experiment_group = o.experiment_group
GROUP BY u.experiment_group, u.assigned_users
ORDER BY u.experiment_group;

-- name: e_weekly_novelty
WITH weeks AS (
    SELECT DISTINCT week_start
    FROM delivered
    WHERE is_post_launch = 1
),
groups AS (
    SELECT DISTINCT experiment_group FROM assignment
),
users AS (
    SELECT experiment_group, COUNT(*) AS assigned_users
    FROM assignment
    GROUP BY experiment_group
),
counts AS (
    SELECT d.week_start,
           a.experiment_group,
           COUNT(*) AS night_orders
    FROM delivered d
    JOIN assignment a ON d.customer_id = a.customer_id
    WHERE d.is_post_launch = 1 AND d.is_night = 1
    GROUP BY d.week_start, a.experiment_group
)
SELECT w.week_start,
       g.experiment_group,
       COALESCE(c.night_orders, 0) AS night_orders,
       ROUND(1.0 * COALESCE(c.night_orders, 0) / u.assigned_users, 6) AS night_orders_per_user
FROM weeks w
CROSS JOIN groups g
JOIN users u ON g.experiment_group = u.experiment_group
LEFT JOIN counts c
    ON c.week_start = w.week_start
   AND c.experiment_group = g.experiment_group
ORDER BY w.week_start, g.experiment_group;
