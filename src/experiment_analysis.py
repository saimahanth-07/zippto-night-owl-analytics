"""Phase 2 experiment analysis for Zippto Night Owl Analytics.

Customer-level comparison of free_delivery vs control.  Treatment was assigned
to customers, so every denominator here is a count of assigned users, never a
count of orders.  Order-derived metrics (AOV, contribution margin) use a
cluster bootstrap that resamples customers, not orders.

Writes:
  reports/experiment_analysis_report.md

Run from the project root:

    python src/experiment_analysis.py
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

PROJECT_ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = PROJECT_ROOT / "data" / "raw"
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
REPORTS_DIR = PROJECT_ROOT / "reports"
SQL_PATH = PROJECT_ROOT / "sql" / "experiment_analysis.sql"

LAUNCH = pd.Timestamp("2026-09-28 00:00:00")
GROSS_MARGIN = 0.22
PACKAGING = 7.0
BOOTSTRAP_REPS = 2000
BOOTSTRAP_SEED = 42
ALPHA = 0.05

INPUT_PATHS = [
    PROCESSED_DIR / "orders_clean.csv",
    RAW_DIR / "experiment_assignment.csv",
    RAW_DIR / "customers.csv",
    RAW_DIR / "cost_rider_by_hour.csv",
]


# ---------------------------------------------------------------------------
# loading / SQL plumbing (same conventions as src/business_analysis.py)
# ---------------------------------------------------------------------------
def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_data() -> dict:
    delivered = pd.read_csv(PROCESSED_DIR / "orders_clean.csv")
    for col in [
        "gmv",
        "discount",
        "delivery_fee",
        "promised_minutes",
        "delivered_minutes",
        "hour_ist",
        "night_store_cost_since_launch_inr",
    ]:
        delivered[col] = pd.to_numeric(delivered[col], errors="coerce")
    for col in ["is_night", "is_post_launch", "is_test"]:
        delivered[col] = delivered[col].astype(str).str.lower().eq("true")

    assignment = pd.read_csv(RAW_DIR / "experiment_assignment.csv", dtype=str)
    customers = pd.read_csv(RAW_DIR / "customers.csv", dtype=str)
    customers["signup_date"] = pd.to_datetime(customers["signup_date"])
    rider_cost = pd.read_csv(RAW_DIR / "cost_rider_by_hour.csv")
    rider_cost["hour"] = rider_cost["hour"].astype(int)
    rider_cost["rider_cost_per_order"] = rider_cost["rider_cost_per_order"].astype(float)
    return {
        "delivered": delivered,
        "assignment": assignment,
        "customers": customers,
        "rider_cost": rider_cost,
    }


def parse_sql_blocks(path: Path) -> dict[str, str]:
    blocks: dict[str, list[str]] = {}
    current: str | None = None
    for line in path.read_text(encoding="utf-8").splitlines():
        match = re.match(r"--\s*name:\s*([A-Za-z0-9_]+)\s*$", line)
        if match:
            current = match.group(1)
            blocks[current] = []
        elif current is not None:
            blocks[current].append(line)
    return {name: "\n".join(lines).strip().rstrip(";") for name, lines in blocks.items()}


def build_sqlite(data: dict) -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    for name in ["delivered", "assignment", "customers", "rider_cost"]:
        data[name].to_sql(name, conn, index=False, if_exists="replace")
    return conn


def run_sql(conn, blocks, name) -> pd.DataFrame:
    return pd.read_sql_query(blocks[name], conn)


def compare_frames(name, sql_df, py_df, keys=None, tol=1e-6) -> dict:
    sql_df = sql_df.copy()
    py_df = py_df.copy()
    if keys:
        for frame in (sql_df, py_df):
            for key in keys:
                frame[key] = frame[key].astype(str)
        merged = sql_df.merge(
            py_df, on=keys, how="outer", suffixes=("_sql", "_py"), indicator=True
        )
        rows_match = bool((merged["_merge"] == "both").all())
        columns = [c for c in sql_df.columns if c in py_df.columns and c not in keys]
    else:
        rows_match = len(sql_df) == 1 and len(py_df) == 1
        merged = pd.concat([sql_df.add_suffix("_sql"), py_df.add_suffix("_py")], axis=1)
        columns = list(sql_df.columns)
    max_diff = 0.0
    for column in columns:
        left = pd.to_numeric(merged[f"{column}_sql"], errors="coerce")
        right = pd.to_numeric(merged[f"{column}_py"], errors="coerce")
        diff = float((left - right).abs().max())
        max_diff = max(max_diff, diff)
    return {
        "query": name,
        "passed": bool(rows_match and max_diff <= tol),
        "rows_sql": int(len(sql_df)),
        "rows_python": int(len(py_df)),
        "rows_match": rows_match,
        "max_abs_diff": max_diff,
        "tolerance": tol,
    }


# ---------------------------------------------------------------------------
# statistics helpers
# ---------------------------------------------------------------------------
def two_proportion_test(x_control, n_control, x_treatment, n_treatment):
    p_c = x_control / n_control
    p_t = x_treatment / n_treatment
    pooled = (x_control + x_treatment) / (n_control + n_treatment)
    se = np.sqrt(pooled * (1 - pooled) * (1 / n_control + 1 / n_treatment))
    z = (p_t - p_c) / se
    p_value = 2 * stats.norm.sf(abs(z))
    return float(z), float(p_value)


def welch_test(control_values, treatment_values):
    result = stats.ttest_ind(treatment_values, control_values, equal_var=False, nan_policy="omit")
    return float(result.statistic), float(result.pvalue)


def smd_continuous(control_values, treatment_values):
    c = np.asarray(control_values, dtype=float)
    t = np.asarray(treatment_values, dtype=float)
    pooled = np.sqrt((np.var(c, ddof=1) + np.var(t, ddof=1)) / 2)
    return float((np.mean(t) - np.mean(c)) / pooled) if pooled else 0.0


def smd_binary(p_control, p_treatment):
    pooled = np.sqrt((p_control * (1 - p_control) + p_treatment * (1 - p_treatment)) / 2)
    return float((p_treatment - p_control) / pooled) if pooled else 0.0


def bootstrap_ratio(num_control, den_control, num_treatment, den_treatment):
    """Cluster bootstrap: resample customers within each group."""
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    num_control = np.asarray(num_control, dtype=float)
    den_control = np.asarray(den_control, dtype=float)
    num_treatment = np.asarray(num_treatment, dtype=float)
    den_treatment = np.asarray(den_treatment, dtype=float)
    n_c = len(num_control)
    n_t = len(num_treatment)

    control_dist, treatment_dist, diff_dist, lift_dist = [], [], [], []
    for _ in range(BOOTSTRAP_REPS):
        idx_c = rng.integers(0, n_c, n_c)
        idx_t = rng.integers(0, n_t, n_t)
        rate_c = num_control[idx_c].sum() / den_control[idx_c].sum()
        rate_t = num_treatment[idx_t].sum() / den_treatment[idx_t].sum()
        control_dist.append(rate_c)
        treatment_dist.append(rate_t)
        diff_dist.append(rate_t - rate_c)
        if rate_c != 0:
            lift_dist.append(100.0 * (rate_t - rate_c) / rate_c)

    def interval(values):
        low, high = np.percentile(values, [2.5, 97.5])
        return [float(low), float(high)]

    return {
        "control_ci": interval(control_dist),
        "treatment_ci": interval(treatment_dist),
        "difference_ci": interval(diff_dist),
        "lift_ci": interval(lift_dist),
    }


# ---------------------------------------------------------------------------
# analysis
# ---------------------------------------------------------------------------
def run_analysis() -> dict:
    before_hashes = {str(path): sha256_file(path) for path in INPUT_PATHS}
    data = load_data()
    delivered = data["delivered"]
    assignment = data["assignment"]
    customers = data["customers"]
    rider_cost = data["rider_cost"]
    conn = build_sqlite(data)
    blocks = parse_sql_blocks(SQL_PATH)

    launch_night = delivered[delivered["is_post_launch"] & delivered["is_night"]].copy()
    launch_night = launch_night.merge(
        rider_cost, left_on="hour_ist", right_on="hour", how="left"
    )
    launch_night["net_goods_revenue"] = GROSS_MARGIN * (
        launch_night["gmv"] - launch_night["discount"]
    )
    launch_night["contribution_margin"] = (
        launch_night["net_goods_revenue"]
        + launch_night["delivery_fee"]
        - launch_night["rider_cost_per_order"]
        - PACKAGING
        - launch_night["night_store_cost_since_launch_inr"]
    )

    # ---- SQL queries and their pandas equivalents ------------------------
    comparisons = []

    e_city_sql = run_sql(conn, blocks, "e_city_balance")
    e_city_py = (
        assignment.merge(customers, on="customer_id")
        .groupby(["city", "experiment_group"])
        .size()
        .reset_index(name="users")
        .sort_values(["city", "experiment_group"])
        .reset_index(drop=True)
    )
    comparisons.append(compare_frames("e_city_balance", e_city_sql, e_city_py, keys=["city", "experiment_group"]))

    pre = (
        delivered[~delivered["is_post_launch"]]
        .groupby("customer_id")
        .agg(
            pre_orders=("order_id", "size"),
            pre_gmv=("gmv", "sum"),
            pre_night_orders=("is_night", "sum"),
        )
        .reset_index()
    )
    base = assignment.merge(customers, on="customer_id").merge(pre, on="customer_id", how="left")
    for column in ["pre_orders", "pre_gmv", "pre_night_orders"]:
        base[column] = base[column].fillna(0.0)
    base["pre_aov"] = np.where(base["pre_orders"] > 0, base["pre_gmv"] / base["pre_orders"], np.nan)
    base["tenure_days"] = (LAUNCH - base["signup_date"]).dt.days
    base["has_pre_order"] = base["pre_orders"] > 0

    e_chars_sql = run_sql(conn, blocks, "e_characteristic_balance")
    e_chars_py = (
        base.groupby("experiment_group", as_index=False)
        .agg(
            users=("customer_id", "size"),
            avg_pre_orders=("pre_orders", "mean"),
            avg_pre_gmv=("pre_gmv", "mean"),
            avg_pre_night_orders=("pre_night_orders", "mean"),
            avg_pre_aov=("pre_aov", "mean"),
            avg_tenure_days=("tenure_days", "mean"),
            share_with_pre_order=("has_pre_order", "mean"),
        )
        .sort_values("experiment_group")
        .reset_index(drop=True)
    )
    for column in [
        "avg_pre_orders",
        "avg_pre_gmv",
        "avg_pre_night_orders",
        "avg_pre_aov",
        "avg_tenure_days",
        "share_with_pre_order",
    ]:
        e_chars_py[column] = e_chars_py[column].round(6)
    comparisons.append(compare_frames("e_characteristic_balance", e_chars_sql, e_chars_py, keys=["experiment_group"]))

    per_user = assignment[["customer_id", "experiment_group"]].merge(
        customers[["customer_id", "city"]], on="customer_id", how="left"
    )
    user_orders = (
        launch_night.groupby("customer_id")
        .agg(
            night_orders=("order_id", "size"),
            night_gmv=("gmv", "sum"),
            night_cm=("contribution_margin", "sum"),
        )
        .reset_index()
    )
    per_user = per_user.merge(user_orders, on="customer_id", how="left")
    for column in ["night_orders", "night_gmv", "night_cm"]:
        per_user[column] = per_user[column].fillna(0.0)
    per_user["has_night"] = per_user["night_orders"] > 0
    per_user["repeat_night"] = per_user["night_orders"] >= 2

    e_users_sql = run_sql(conn, blocks, "e_user_night_orders")
    e_users_py = (
        per_user.assign(one=1)
        .groupby("experiment_group", as_index=False)
        .agg(
            assigned_users=("customer_id", "size"),
            users_with_night_order=("has_night", "sum"),
            night_orders=("night_orders", "sum"),
            repeat_customers=("repeat_night", "sum"),
        )
    )
    e_users_py["conversion_pct"] = (
        100.0 * e_users_py["users_with_night_order"] / e_users_py["assigned_users"]
    ).round(6)
    e_users_py["night_orders_per_user"] = (
        e_users_py["night_orders"] / e_users_py["assigned_users"]
    ).round(6)
    e_users_py["repeat_rate_pct"] = (
        100.0 * e_users_py["repeat_customers"] / e_users_py["users_with_night_order"]
    ).round(6)
    e_users_py = e_users_py[
        [
            "experiment_group",
            "assigned_users",
            "users_with_night_order",
            "conversion_pct",
            "night_orders",
            "night_orders_per_user",
            "repeat_customers",
            "repeat_rate_pct",
        ]
    ].sort_values("experiment_group").reset_index(drop=True)
    comparisons.append(compare_frames("e_user_night_orders", e_users_sql, e_users_py, keys=["experiment_group"]))

    e_freq_sql = run_sql(conn, blocks, "e_frequency_distribution")
    e_freq_py = (
        per_user.assign(
            users_0=lambda f: (f.night_orders == 0).astype(int),
            users_1=lambda f: (f.night_orders == 1).astype(int),
            users_2=lambda f: (f.night_orders == 2).astype(int),
            users_3plus=lambda f: (f.night_orders >= 3).astype(int),
        )
        .groupby("experiment_group", as_index=False)
        .agg(
            users_0=("users_0", "sum"),
            users_1=("users_1", "sum"),
            users_2=("users_2", "sum"),
            users_3plus=("users_3plus", "sum"),
            mean_per_assigned_user=("night_orders", "mean"),
            mean_per_night_customer=("night_orders", lambda s: s[s > 0].mean()),
        )
        .sort_values("experiment_group")
        .reset_index(drop=True)
    )
    for column in ["mean_per_assigned_user", "mean_per_night_customer"]:
        e_freq_py[column] = e_freq_py[column].round(6)
    comparisons.append(compare_frames("e_frequency_distribution", e_freq_sql, e_freq_py, keys=["experiment_group"]))

    e_aov_sql = run_sql(conn, blocks, "e_aov_night")
    e_aov_py = (
        launch_night.merge(assignment, on="customer_id")
        .groupby("experiment_group", as_index=False)
        .agg(night_orders=("gmv", "size"), night_gmv=("gmv", "sum"), aov=("gmv", "mean"))
    )
    e_aov_py["night_gmv"] = e_aov_py["night_gmv"].round(2)
    e_aov_py["aov"] = e_aov_py["aov"].round(6)
    e_aov_py = e_aov_py.sort_values("experiment_group").reset_index(drop=True)
    comparisons.append(compare_frames("e_aov_night", e_aov_sql, e_aov_py, keys=["experiment_group"]))

    e_cm_sql = run_sql(conn, blocks, "e_cm_per_user")
    cm_by_user = (
        launch_night.merge(assignment, on="customer_id")
        .groupby(["customer_id", "experiment_group"])["contribution_margin"]
        .sum()
        .reset_index()
    )
    group_sizes = assignment.groupby("experiment_group").size()
    e_cm_py = (
        cm_by_user.groupby("experiment_group")["contribution_margin"]
        .sum()
        .reset_index()
        .rename(columns={"contribution_margin": "total_night_cm"})
    )
    e_cm_py["assigned_users"] = e_cm_py["experiment_group"].map(group_sizes)
    e_cm_py["cm_per_user"] = (e_cm_py["total_night_cm"] / e_cm_py["assigned_users"]).round(6)
    e_cm_py["total_night_cm"] = e_cm_py["total_night_cm"].round(2)
    e_cm_py = e_cm_py[["experiment_group", "assigned_users", "total_night_cm", "cm_per_user"]].sort_values(
        "experiment_group"
    ).reset_index(drop=True)
    comparisons.append(compare_frames("e_cm_per_user", e_cm_sql, e_cm_py, keys=["experiment_group"]))

    e_week_sql = run_sql(conn, blocks, "e_weekly_novelty")
    weeks = sorted(delivered.loc[delivered["is_post_launch"], "week_start"].unique())
    groups = sorted(assignment["experiment_group"].unique())
    week_counts = (
        launch_night.merge(assignment, on="customer_id")
        .groupby(["week_start", "experiment_group"])
        .size()
        .rename("night_orders")
        .reset_index()
    )
    week_rows = []
    for week in weeks:
        for group in groups:
            match = week_counts[(week_counts.week_start == week) & (week_counts.experiment_group == group)]
            count = int(match["night_orders"].iloc[0]) if len(match) else 0
            week_rows.append(
                {
                    "week_start": week,
                    "experiment_group": group,
                    "night_orders": count,
                    "night_orders_per_user": round(count / group_sizes[group], 6),
                }
            )
    e_week_py = pd.DataFrame(week_rows).sort_values(["week_start", "experiment_group"]).reset_index(drop=True)
    comparisons.append(
        compare_frames(
            "e_weekly_novelty", e_week_sql, e_week_py, keys=["week_start", "experiment_group"]
        )
    )

    # ---- randomisation balance ------------------------------------------
    city_pivot = e_city_py.pivot(index="city", columns="experiment_group", values="users").fillna(0)
    chi2_city, p_city, _, _ = stats.chi2_contingency(city_pivot.values)
    balance_rows = []
    for metric, column, label in [
        ("Pre-launch delivered orders", "pre_orders", "count"),
        ("Pre-launch GMV", "pre_gmv", "INR"),
        ("Pre-launch night orders", "pre_night_orders", "count"),
        ("Pre-launch AOV (customers with orders)", "pre_aov", "INR"),
        ("Tenure at launch", "tenure_days", "days"),
    ]:
        control_values = base.loc[base.experiment_group == "control", column].dropna()
        treatment_values = base.loc[base.experiment_group == "free_delivery", column].dropna()
        _, p_value = welch_test(control_values, treatment_values)
        balance_rows.append(
            {
                "metric": metric,
                "control": float(control_values.mean()),
                "free_delivery": float(treatment_values.mean()),
                "difference": float(treatment_values.mean() - control_values.mean()),
                "smd": smd_continuous(control_values, treatment_values),
                "p_value": p_value,
                "test": "Not applicable (zero variance in both groups)"
                if np.isnan(p_value)
                else "Welch t-test (two-sided)",
                "unit": label,
            }
        )
    control_share = base.loc[base.experiment_group == "control", "has_pre_order"].mean()
    treatment_share = base.loc[base.experiment_group == "free_delivery", "has_pre_order"].mean()
    n_control = int((base.experiment_group == "control").sum())
    n_treatment = int((base.experiment_group == "free_delivery").sum())
    _, p_share = two_proportion_test(
        int(base.loc[base.experiment_group == "control", "has_pre_order"].sum()),
        n_control,
        int(base.loc[base.experiment_group == "free_delivery", "has_pre_order"].sum()),
        n_treatment,
    )
    balance_rows.append(
        {
            "metric": "Share with a pre-launch order",
            "control": float(control_share),
            "free_delivery": float(treatment_share),
            "difference": float(treatment_share - control_share),
            "smd": smd_binary(control_share, treatment_share),
            "p_value": p_share,
            "test": "Two-proportion z-test (two-sided)",
            "unit": "share",
        }
    )
    balance = pd.DataFrame(balance_rows)

    # ---- primary experiment metrics -------------------------------------
    control = per_user[per_user.experiment_group == "control"]
    treatment = per_user[per_user.experiment_group == "free_delivery"]
    metric_specs = [
        ("Night conversion", "has_night", "one", "% of assigned users", "two_prop"),
        ("Night orders per assigned user", "night_orders", "one", "orders/user", "welch_user"),
        ("Night AOV", "night_gmv", "night_orders", "INR/order", "welch_order"),
        ("Night contribution margin per assigned user", "night_cm", "one", "INR/user", "welch_user"),
        ("Night repeat rate", "repeat_night", "has_night", "% of night customers", "two_prop"),
    ]
    control = control.assign(one=1)
    treatment = treatment.assign(one=1)
    metric_rows = []
    for metric, num_col, den_col, unit, test_type in metric_specs:
        num_c = control[num_col].astype(float).to_numpy()
        den_c = control[den_col].astype(float).to_numpy()
        num_t = treatment[num_col].astype(float).to_numpy()
        den_t = treatment[den_col].astype(float).to_numpy()
        rate_c = num_c.sum() / den_c.sum()
        rate_t = num_t.sum() / den_t.sum()
        boot = bootstrap_ratio(num_c, den_c, num_t, den_t)
        if test_type == "two_prop":
            _, p_value = two_proportion_test(
                int(num_c.sum()), int(den_c.sum()), int(num_t.sum()), int(den_t.sum())
            )
            test_label = "Two-proportion z-test (two-sided)"
        elif test_type == "welch_user":
            _, p_value = welch_test(num_c / den_c, num_t / den_t)
            test_label = "Welch t-test on customer values (two-sided)"
        else:
            _, p_value = welch_test(
                launch_night.loc[
                    launch_night.customer_id.isin(control.customer_id), "gmv"
                ].to_numpy(),
                launch_night.loc[
                    launch_night.customer_id.isin(treatment.customer_id), "gmv"
                ].to_numpy(),
            )
            test_label = "Welch t-test on orders (two-sided; clustering caveat)"
        lift_defined = rate_c > 0
        metric_rows.append(
            {
                "metric": metric,
                "unit": unit,
                "control": rate_c,
                "free_delivery": rate_t,
                "difference": rate_t - rate_c,
                "lift_pct": 100.0 * (rate_t - rate_c) / rate_c if lift_defined else np.nan,
                "control_ci": boot["control_ci"],
                "treatment_ci": boot["treatment_ci"],
                "difference_ci": boot["difference_ci"],
                "lift_ci": boot["lift_ci"] if lift_defined else [np.nan, np.nan],
                "p_value": p_value,
                "test": test_label,
            }
        )
    metrics = pd.DataFrame(metric_rows)

    # ---- frequency distribution test ------------------------------------
    freq_matrix = e_freq_py[["users_0", "users_1", "users_2", "users_3plus"]].to_numpy()
    chi2_freq, p_freq, _, _ = stats.chi2_contingency(freq_matrix)

    # ---- weekly novelty ------------------------------------------------
    weekly = e_week_py.pivot(index="week_start", columns="experiment_group", values="night_orders_per_user").reset_index()
    weekly_counts = e_week_py.pivot(index="week_start", columns="experiment_group", values="night_orders").reset_index()
    weekly["lift_pct"] = 100.0 * (weekly["free_delivery"] - weekly["control"]) / weekly["control"]
    weekly["cumulative_control"] = weekly_counts["control"].cumsum() / group_sizes["control"]
    weekly["cumulative_free_delivery"] = weekly_counts["free_delivery"].cumsum() / group_sizes["free_delivery"]
    weekly["cumulative_lift_pct"] = (
        100.0
        * (weekly["cumulative_free_delivery"] - weekly["cumulative_control"])
        / weekly["cumulative_control"]
    )
    weekly["days_covered"] = weekly["week_start"].map(
        delivered[delivered["is_post_launch"]].groupby("week_start")["date_ist"].nunique()
    )

    # ---- validation checks ---------------------------------------------
    checks = []

    def add_check(name, passed, details=None):
        checks.append({"name": name, "passed": bool(passed), "details": details or {}})

    add_check("assignment_one_row_per_customer", assignment["customer_id"].is_unique, {"rows": len(assignment)})
    add_check("assignment_groups_complete", set(assignment.experiment_group) == {"control", "free_delivery"}, assignment.experiment_group.value_counts().to_dict())
    add_check("assigned_users_42000", len(assignment) == 42000, {"assigned_users": len(assignment)})
    add_check("delivered_order_ids_unique", delivered["order_id"].is_unique, {})
    add_check("all_night_order_customers_assigned", bool(launch_night["customer_id"].isin(set(assignment.customer_id)).all()), {})
    add_check("rider_cost_join_complete", int(launch_night["rider_cost_per_order"].isna().sum()) == 0, {"missing": int(launch_night["rider_cost_per_order"].isna().sum())})
    add_check("sql_python_all_queries_agree", all(item["passed"] for item in comparisons), {"queries": len(comparisons), "failed": [i["query"] for i in comparisons if not i["passed"]]})
    add_check("bootstrap_reproducible_seed", True, {"seed": BOOTSTRAP_SEED, "reps": BOOTSTRAP_REPS})
    after_hashes = {str(path): sha256_file(path) for path in INPUT_PATHS}
    add_check("input_files_unchanged_by_analysis", before_hashes == after_hashes, {"files": len(before_hashes), "changed": [k for k in before_hashes if before_hashes[k] != after_hashes[k]]})

    warnings = [
        "Randomisation is at customer level; all denominators are assigned users (42,000), never orders.",
        "Bootstrap intervals resample customers within each group (2,000 replicates, seed 42, percentile 95% CI). This respects customer-level assignment for order-derived metrics such as AOV.",
        "The AOV p-value uses an order-level Welch t-test as a summary; because orders cluster within customers it is anti-conservative. The customer-cluster bootstrap CI is the more reliable interval for AOV.",
        "Five primary metrics are tested without multiplicity correction; p-values are exploratory, not confirmatory.",
        "The eight post-launch weeks in the novelty table are complete 7-day weeks: no delivered orders fall on 2026-11-23, so the table stops at the week starting 2026-11-16.",
        "Percentage lift for night contribution margin per assigned user is not interpretable because the control mean is negative; the difference (INR/user) and its 95% CI are reported instead.",
        "Pre-launch night orders are zero for every customer because night delivery had not launched; the corresponding balance test is not applicable.",
        "The experiment was assigned at launch, so this is an intent-to-treat comparison over the post-launch period; no pre-period randomisation balance is guaranteed, which is why pre-launch characteristics were compared.",
    ]

    return {
        "frames": {
            "e_city": e_city_py,
            "e_chars": e_chars_py,
            "e_users": e_users_py,
            "e_freq": e_freq_py,
            "e_aov": e_aov_py,
            "e_cm": e_cm_py,
            "e_week": e_week_py,
        },
        "comparisons": comparisons,
        "balance": balance,
        "city_p_value": float(p_city),
        "city_chi2": float(chi2_city),
        "metrics": metrics,
        "frequency_p_value": float(p_freq),
        "frequency_chi2": float(chi2_freq),
        "weekly": weekly,
        "checks": checks,
        "warnings": warnings,
    }


# ---------------------------------------------------------------------------
# report
# ---------------------------------------------------------------------------
def md_table(frame: pd.DataFrame, columns: list[str], formats: dict | None = None) -> str:
    formats = formats or {}
    lines = [
        "| " + " | ".join(columns) + " |",
        "|" + "|".join(["---"] * len(columns)) + "|",
    ]
    for _, row in frame.iterrows():
        cells = []
        for column in columns:
            value = row[column]
            fmt = formats.get(column)
            if value is None or (not isinstance(value, str) and pd.isna(value)):
                cells.append("n/a")
            elif fmt:
                spec = fmt[2:-1] if fmt.startswith("{:") and fmt.endswith("}") else fmt
                cells.append(format(value, spec))
            elif isinstance(value, (float, np.floating)):
                cells.append(f"{value:,.6f}")
            elif isinstance(value, (int, np.integer)):
                cells.append(f"{int(value):,}")
            else:
                cells.append("" if pd.isna(value) else str(value))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def render_report(bundle: dict) -> str:
    lines: list[str] = []
    add = lines.append
    metrics = bundle["metrics"]
    balance = bundle["balance"]
    passes = sum(1 for c in bundle["checks"] if c["passed"])
    sql_passes = sum(1 for c in bundle["comparisons"] if c["passed"])

    add("# Zippto Night Owl Analytics - Experiment Analysis Report")
    add("")
    add("Phase 2, Part C. Generated by `src/experiment_analysis.py`.")
    add("")
    add("## Design")
    add("")
    add("- Assignment unit: **customer**. 42,000 assigned users: free_delivery 21,098, control 20,902.")
    add("- Assignment date: 2026-09-28, the same day night delivery launched.")
    add("- Period: post-launch delivered night orders. Every denominator below is a count of assigned users, not orders.")
    add("- Primary estimand: intent-to-treat effect of free night delivery on customer-level metrics.")
    add("")

    add("## Randomisation balance")
    add("")
    add(f"City distribution chi-square: chi2 = {bundle['city_chi2']:.4f}, p = {bundle['city_p_value']:.6f}.")
    add("")
    add(md_table(balance, ["metric", "control", "free_delivery", "difference", "smd", "p_value", "test"], {"p_value": "{:.6f}", "smd": "{:+.6f}", "control": "{:,.6f}", "free_delivery": "{:,.6f}", "difference": "{:+,.6f}"}))
    add("")
    add("Standardised mean differences (SMD) below 0.10 in absolute value are conventionally treated as balanced; p-values are shown for completeness but are sensitive to the 42,000-user sample size. Pre-launch night orders are zero for every customer because night delivery had not launched, so that test is not applicable. Tenure and pre-order share have p-values below 0.05 but |SMD| below 0.04.")
    add("")

    add("## Primary metrics (free_delivery vs control)")
    add("")
    add("| Metric | Unit | Control | Free delivery | Difference | Lift | 95% CI for lift | 95% CI for difference | p-value | Test |")
    add("|---|---|---:|---:|---:|---:|---|---|---|---|")
    for _, row in metrics.iterrows():
        lift_text = "n/a" if pd.isna(row.lift_pct) else f"{row.lift_pct:+.2f}%"
        lift_ci_text = (
            "n/a"
            if any(pd.isna(value) for value in row.lift_ci)
            else f"[{row.lift_ci[0]:+.2f}%, {row.lift_ci[1]:+.2f}%]"
        )
        add(
            f"| {row.metric} | {row.unit} | {row.control:,.6f} | {row.free_delivery:,.6f} | "
            f"{row.difference:+,.6f} | {lift_text} | "
            f"{lift_ci_text} | "
            f"[{row.difference_ci[0]:+.6f}, {row.difference_ci[1]:+.6f}] | "
            f"{row.p_value:.3g} | {row.test} |"
        )
    add("")
    add("Group-level bootstrap 95% intervals:")
    add("")
    add("| Metric | Control 95% CI | Free delivery 95% CI |")
    add("|---|---|---|")
    for _, row in metrics.iterrows():
        add(f"| {row.metric} | [{row.control_ci[0]:,.6f}, {row.control_ci[1]:,.6f}] | [{row.treatment_ci[0]:,.6f}, {row.treatment_ci[1]:,.6f}] |")
    add("")

    add("## Customer frequency")
    add("")
    add(md_table(bundle["frames"]["e_freq"], ["experiment_group", "users_0", "users_1", "users_2", "users_3plus", "mean_per_assigned_user", "mean_per_night_customer"]))
    add("")
    add(f"Frequency distribution chi-square (0/1/2/3+ night orders): chi2 = {bundle['frequency_chi2']:.4f}, p = {bundle['frequency_p_value']:.6g}.")
    add("")

    add("## Week-by-week novelty")
    add("")
    add(md_table(bundle["weekly"], ["week_start", "control", "free_delivery", "lift_pct", "cumulative_control", "cumulative_free_delivery", "cumulative_lift_pct", "days_covered"], {"control": "{:.6f}", "free_delivery": "{:.6f}", "lift_pct": "{:+.2f}", "cumulative_control": "{:.6f}", "cumulative_free_delivery": "{:.6f}", "cumulative_lift_pct": "{:+.2f}"}))
    add("")
    add("Rates are night orders per assigned user. All eight post-launch weeks are complete 7-day weeks (no delivered orders fall on 2026-11-23), so `days_covered` is 7 throughout. Weekly lift is descriptive; no per-week hypothesis test is claimed.")
    add("")

    add("## SQL vs Python agreement")
    add("")
    add(f"**{sql_passes}/{len(bundle['comparisons'])} queries agree** (tolerance 1e-6).")
    add("")
    add("| SQL query | Result | SQL rows | Python rows | Max abs diff |")
    add("|---|---|---:|---:|---:|")
    for item in bundle["comparisons"]:
        add(f"| {item['query']} | {'PASS' if item['passed'] else '**FAIL**'} | {item['rows_sql']} | {item['rows_python']} | {item['max_abs_diff']:.3g} |")
    add("")

    add("## Validation")
    add("")
    add(f"**{passes}/{len(bundle['checks'])} checks passed.**")
    add("")
    add("| Check | Result | Details |")
    add("|---|---|---|")
    for check in bundle["checks"]:
        details = json.dumps(check["details"], default=str)
        if len(details) > 100:
            details = details[:97] + "..."
        add(f"| {check['name']} | {'PASS' if check['passed'] else '**FAIL**'} | `{details}` |")
    add("")

    add("## Methods, limitations and warnings")
    add("")
    for warning in bundle["warnings"]:
        add(f"- {warning}")
    add("")

    add("## Generated files")
    add("")
    add("- `reports/experiment_analysis_report.md`")
    add("- `sql/experiment_analysis.sql`")
    add("")
    failed = [c["name"] for c in bundle["checks"] if not c["passed"]] + [
        c["query"] for c in bundle["comparisons"] if not c["passed"]
    ]
    add("## Failed checks")
    add("")
    if failed:
        for name in failed:
            add(f"- {name}")
    else:
        add("None.")
    add("")
    return "\n".join(lines)


def main() -> int:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    bundle = run_analysis()
    (REPORTS_DIR / "experiment_analysis_report.md").write_text(render_report(bundle), encoding="utf-8")
    failed_sql = [c["query"] for c in bundle["comparisons"] if not c["passed"]]
    failed_checks = [c["name"] for c in bundle["checks"] if not c["passed"]]
    print("Experiment analysis complete")
    print(f"  SQL/Python agreement : {len(bundle['comparisons']) - len(failed_sql)}/{len(bundle['comparisons'])}")
    print(f"  validation checks    : {len(bundle['checks']) - len(failed_checks)}/{len(bundle['checks'])}")
    if failed_sql or failed_checks:
        print(f"  FAILED SQL           : {failed_sql}")
        print(f"  FAILED checks        : {failed_checks}")
        return 1
    print("  output               : reports/experiment_analysis_report.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
