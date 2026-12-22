"""Four-week night demand forecast for Zippto Night Owl Analytics.

Method
------
Weekly delivered night orders since launch (8 complete weeks) are modelled with
a damped Holt linear-trend exponential smoother, implemented here with NumPy so
the project has no extra forecasting dependency.  A naive last-value forecast is
the baseline.  The last two weeks are held out chronologically for model
comparison (MAE); the chosen method is then refit on all weeks.

Uncertainty is a residual-based approximate interval: sigma_h = residual_sd *
sqrt(h), widened with the horizon.  With eight observations this is indicative,
not a guarantee.

Run from the project root:

    python src/forecasting.py
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ORDERS_PATH = PROJECT_ROOT / "data" / "processed" / "orders_clean.csv"
REPORT_PATH = PROJECT_ROOT / "reports" / "forecast_report.md"
LAUNCH = pd.Timestamp("2026-09-28 00:00:00")
HORIZON = 4
TEST_SIZE = 2
Z80 = 1.2815515655446004
Z95 = 1.959963984540054
ALPHAS = np.round(np.arange(0.1, 1.0, 0.1), 2)
BETAS = np.round(np.arange(0.0, 0.5, 0.1), 2)
PHIS = np.round(np.arange(0.80, 1.01, 0.05), 2)


# ---------------------------------------------------------------------------
# data
# ---------------------------------------------------------------------------
def weekly_night_orders(orders: pd.DataFrame) -> pd.Series:
    """Complete weekly series of delivered night orders since launch."""
    frame = orders.copy()
    frame["is_night"] = frame["is_night"].astype(str).str.lower().eq("true")
    frame["is_post_launch"] = frame["is_post_launch"].astype(str).str.lower().eq("true")
    frame["week_start"] = pd.to_datetime(frame["week_start"])
    night = frame[frame["is_night"] & frame["is_post_launch"]]
    counts = night.groupby("week_start").size()
    if counts.empty:
        return pd.Series(dtype=float)
    weeks = pd.date_range(counts.index.min(), counts.index.max(), freq="7D")
    return counts.reindex(weeks, fill_value=0).astype(float).sort_index()


# ---------------------------------------------------------------------------
# Holt damped trend
# ---------------------------------------------------------------------------
def holt_damped_forecast(
    series, horizon: int, alpha: float, beta: float, phi: float
) -> np.ndarray:
    """Damped Holt linear-trend forecast, clipped at zero."""
    y = np.asarray(series, dtype=float)
    if len(y) == 0:
        return np.full(horizon, np.nan)
    if len(y) == 1:
        return np.repeat(max(y[0], 0.0), horizon)
    level = y[0]
    trend = y[1] - y[0]
    for value in y[1:]:
        one_step = level + phi * trend
        new_level = alpha * value + (1 - alpha) * one_step
        new_trend = beta * (new_level - level) + (1 - beta) * phi * trend
        level, trend = new_level, new_trend
    predictions = []
    for h in range(1, horizon + 1):
        damping = sum(phi**i for i in range(1, h + 1))
        predictions.append(level + damping * trend)
    return np.maximum(np.asarray(predictions), 0.0)


def holt_sse(series, alpha: float, beta: float, phi: float) -> float:
    """One-step-ahead SSE for parameter selection."""
    y = np.asarray(series, dtype=float)
    if len(y) < 2:
        return np.inf
    level = y[0]
    trend = y[1] - y[0]
    sse = 0.0
    for value in y[1:]:
        one_step = level + phi * trend
        sse += (value - one_step) ** 2
        new_level = alpha * value + (1 - alpha) * one_step
        new_trend = beta * (new_level - level) + (1 - beta) * phi * trend
        level, trend = new_level, new_trend
    return float(sse)


def grid_search_holt(series) -> dict:
    """Deterministic coarse grid search on the training series only."""
    best = {"alpha": ALPHAS[0], "beta": BETAS[0], "phi": PHIS[-1], "sse": np.inf}
    for alpha in ALPHAS:
        for beta in BETAS:
            for phi in PHIS:
                sse = holt_sse(series, float(alpha), float(beta), float(phi))
                if sse < best["sse"]:
                    best = {
                        "alpha": float(alpha),
                        "beta": float(beta),
                        "phi": float(phi),
                        "sse": float(sse),
                    }
    return best


def holt_one_step_residuals(series, alpha: float, beta: float, phi: float) -> np.ndarray:
    y = np.asarray(series, dtype=float)
    if len(y) < 2:
        return np.array([])
    level = y[0]
    trend = y[1] - y[0]
    residuals = []
    for value in y[1:]:
        one_step = level + phi * trend
        residuals.append(value - one_step)
        new_level = alpha * value + (1 - alpha) * one_step
        new_trend = beta * (new_level - level) + (1 - beta) * phi * trend
        level, trend = new_level, new_trend
    return np.asarray(residuals, dtype=float)


# ---------------------------------------------------------------------------
# validation and forecasting
# ---------------------------------------------------------------------------
def chronological_split(series: pd.Series, test_size: int = TEST_SIZE):
    if len(series) <= test_size:
        raise ValueError("series too short for the requested test size")
    return series.iloc[:-test_size], series.iloc[-test_size:]


def mae(actual, predicted) -> float:
    actual = np.asarray(actual, dtype=float)
    predicted = np.asarray(predicted, dtype=float)
    return float(np.mean(np.abs(actual - predicted)))


def naive_forecast(series, horizon: int) -> np.ndarray:
    y = np.asarray(series, dtype=float)
    if len(y) == 0:
        return np.full(horizon, np.nan)
    return np.repeat(y[-1], horizon)


def evaluate_forecast(train: pd.Series, test: pd.Series) -> dict:
    params = grid_search_holt(train)
    candidate = holt_damped_forecast(
        train, len(test), params["alpha"], params["beta"], params["phi"]
    )
    baseline = naive_forecast(train, len(test))
    return {
        "params": params,
        "candidate_predictions": candidate,
        "baseline_predictions": baseline,
        "candidate_mae": mae(test, candidate),
        "baseline_mae": mae(test, baseline),
    }


def forecast_night_demand(
    series: pd.Series, horizon: int = HORIZON, test_size: int = TEST_SIZE
) -> dict:
    series = series.sort_index()
    train, test = chronological_split(series, test_size)
    evaluation = evaluate_forecast(train, test)

    use_holt = evaluation["candidate_mae"] < evaluation["baseline_mae"]
    method = "Damped Holt linear trend" if use_holt else "Naive last value (baseline)"
    if use_holt:
        params = grid_search_holt(series)
        point = holt_damped_forecast(
            series, horizon, params["alpha"], params["beta"], params["phi"]
        )
        residuals = holt_one_step_residuals(
            series, params["alpha"], params["beta"], params["phi"]
        )
    else:
        params = evaluation["params"]
        point = naive_forecast(series, horizon)
        residuals = np.diff(np.asarray(series, dtype=float))

    sigma = float(np.std(residuals, ddof=1)) if len(residuals) > 1 else 0.0
    steps = np.arange(1, horizon + 1)
    se = sigma * np.sqrt(steps)
    future_weeks = pd.date_range(series.index[-1] + pd.Timedelta(days=7), periods=horizon, freq="7D")
    forecast = pd.DataFrame(
        {
            "week_start": future_weeks,
            "forecast_orders": point,
            "se": se,
            "lower_80": np.maximum(point - Z80 * se, 0),
            "upper_80": point + Z80 * se,
            "lower_95": np.maximum(point - Z95 * se, 0),
            "upper_95": point + Z95 * se,
        }
    )
    return {
        "series": series,
        "train": train,
        "test": test,
        "evaluation": evaluation,
        "method": method,
        "use_holt": use_holt,
        "params": params,
        "residual_sd": sigma,
        "forecast": forecast,
    }


# ---------------------------------------------------------------------------
# report
# ---------------------------------------------------------------------------
def render_report(result: dict) -> str:
    series = result["series"]
    evaluation = result["evaluation"]
    forecast = result["forecast"]
    params = result["params"]
    lines = []
    add = lines.append

    add("# Zippto Night Owl - Four-Week Night Demand Forecast")
    add("")
    add("Generated by `src/forecasting.py` from `data/processed/orders_clean.csv`.")
    add("")
    add("## Bottom line")
    add("")
    last = forecast.iloc[-1]
    add(
        f"- Eight complete post-launch weeks are available. The selected method is **{result['method']}** "
        f"after a chronological two-week holdout."
    )
    add(
        f"- The four-week point forecast is **{forecast['forecast_orders'].iloc[0]:,.0f} night orders per week**; "
        f"the week-4 95% planning range is **{last['lower_95']:,.0f} to {last['upper_95']:,.0f}**."
    )
    add("- Use this for capacity and cost planning only. It is not a guarantee and does not model the experiment or future pricing.")
    add("")
    add("## Method")
    add("")
    add("- Weekly **delivered night orders** (00:00-04:00 IST) since launch.")
    add("- Candidate: **damped Holt linear-trend** exponential smoothing (NumPy implementation).")
    add("- Baseline: **naive last value** (repeat the last observed week).")
    add("- Chronological split: the last two weeks are held out for evaluation; no future value is used in training.")
    add("- The method with the lower held-out MAE is refit on all weeks and used for the four-week forecast.")
    add("- Uncertainty: approximate residual-based interval, `sigma_h = residual_sd * sqrt(h)` (80% and 95%).")
    add("")
    add("## Historical weekly night orders")
    add("")
    add("| Week starting | Night orders |")
    add("|---|---:|")
    for week, value in series.items():
        add(f"| {week:%Y-%m-%d} | {int(value):,} |")
    add("")
    add("## Chronological validation")
    add("")
    add(f"- Training weeks: {len(result['train'])} ({result['train'].index.min():%Y-%m-%d} to {result['train'].index.max():%Y-%m-%d})")
    add(f"- Test weeks: {len(result['test'])} ({result['test'].index.min():%Y-%m-%d} to {result['test'].index.max():%Y-%m-%d})")
    add("")
    add("| Model on the test weeks | MAE (orders/week) |")
    add("|---|---:|")
    add(f"| Damped Holt linear trend | {evaluation['candidate_mae']:.2f} |")
    add(f"| Naive last value (baseline) | {evaluation['baseline_mae']:.2f} |")
    add("")
    add(f"Selected method: **{result['method']}**.")
    add("")
    if result["use_holt"]:
        add(
            f"Refit parameters: alpha={params['alpha']:.2f}, beta={params['beta']:.2f}, "
            f"phi={params['phi']:.2f}."
        )
    else:
        add("The candidate did not beat the baseline on the held-out weeks, so the baseline is used.")
    add(f"Residual standard deviation used for uncertainty: {result['residual_sd']:.2f} orders.")
    add("")
    add("## Four-week forecast")
    add("")
    add("| Week starting | Point forecast | 80% interval | 95% interval |")
    add("|---|---:|---|---|")
    for _, row in forecast.iterrows():
        add(
            f"| {row.week_start:%Y-%m-%d} | {row.forecast_orders:,.1f} | "
            f"[{row.lower_80:,.1f}, {row.upper_80:,.1f}] | "
            f"[{row.lower_95:,.1f}, {row.upper_95:,.1f}] |"
        )
    add("")
    add("## Limitations")
    add("")
    add("- Only eight complete post-launch weeks are available; this is a very short series.")
    add("- Night delivery launched on 2026-09-28, so pre-launch weeks are structurally zero and are excluded.")
    add("- The model has no day-of-week or city-level structure; it forecasts total weekly night orders.")
    add("- Intervals reflect residual noise only; they do not include model-selection or structural-change uncertainty.")
    add("- The experiment's free-delivery period and any future pricing changes are not modelled.")
    add("- This is a planning estimate, **not a guarantee**; monitor actuals weekly and refit.")
    add("")
    return "\n".join(lines)


def main() -> int:
    orders = pd.read_csv(ORDERS_PATH)
    series = weekly_night_orders(orders)
    if series.empty:
        raise SystemExit("No post-launch night orders available to forecast.")
    result = forecast_night_demand(series)
    REPORT_PATH.write_text(render_report(result), encoding="utf-8")
    print("Forecast complete")
    print(f"  weeks used            : {len(series)}")
    print(f"  selected method       : {result['method']}")
    print(f"  test MAE candidate    : {result['evaluation']['candidate_mae']:.2f}")
    print(f"  test MAE baseline     : {result['evaluation']['baseline_mae']:.2f}")
    for _, row in result["forecast"].iterrows():
        print(f"  {row.week_start:%Y-%m-%d}: {row.forecast_orders:,.1f} (95% [{row.lower_95:,.1f}, {row.upper_95:,.1f}])")
    print(f"  report                : {REPORT_PATH.relative_to(PROJECT_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
