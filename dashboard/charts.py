"""Plotly chart builders for the public aggregate-only dashboard.

Semantic palette:
  night / treatment = teal, day / control = light blue,
  positive financial values = teal, negative = coral.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go

TEAL = "#2DD4BF"
TEAL_SOFT = "#99F6E4"
BLUE = "#60A5FA"
BLUE_SOFT = "#93C5FD"
GREEN = "#2DD4BF"
AMBER = "#F59E0B"
CORAL = "#F87171"
SLATE = "#64748B"
TEXT = "#E6F1FF"
MUTED = "#94A3B8"
GRID = "rgba(148, 163, 184, 0.14)"
CARD = "#112240"
COLORWAY = [TEAL, BLUE, AMBER, CORAL, SLATE]
HOUR_BAND_ORDER = [
    "00-03 Night",
    "04-07 Early morning",
    "08-11 Morning",
    "12-15 Midday",
    "16-19 Evening",
    "20-23 Late night",
]


def _signed(value: float) -> str:
    return GREEN if value >= 0 else CORAL


def _layout(fig: go.Figure, title: str | None = None, height: int = 380) -> go.Figure:
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Inter, Segoe UI, sans-serif", color=TEXT, size=12.5),
        title=dict(
            text=title or "",
            font=dict(size=16, color=TEXT),
            x=0.01,
            xanchor="left",
        )
        if title
        else None,
        margin=dict(l=24, r=24, t=62 if title else 20, b=52),
        height=height,
        bargap=0.24,
        legend=dict(
            orientation="h",
            yanchor="top",
            y=-0.18,
            xanchor="left",
            x=0,
            bgcolor="rgba(0,0,0,0)",
            font=dict(color=MUTED, size=11),
        ),
        hoverlabel=dict(bgcolor=CARD, bordercolor=TEAL, font=dict(color=TEXT, size=12)),
        colorway=COLORWAY,
    )
    fig.update_xaxes(
        gridcolor=GRID,
        linecolor=GRID,
        zeroline=False,
        tickfont=dict(color=MUTED, size=11),
        title_font=dict(color=MUTED, size=11.5),
        automargin=True,
    )
    fig.update_yaxes(
        gridcolor=GRID,
        linecolor=GRID,
        zeroline=False,
        tickfont=dict(color=MUTED, size=11),
        title_font=dict(color=MUTED, size=11.5),
        automargin=True,
    )
    return fig


def empty_figure(message: str = "No verified aggregate data available") -> go.Figure:
    fig = go.Figure()
    fig.add_annotation(
        text=message,
        x=0.5,
        y=0.5,
        xref="paper",
        yref="paper",
        showarrow=False,
        font=dict(color=MUTED, size=14),
    )
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False)
    return _layout(fig, height=300)


def night_day_metric(frame: pd.DataFrame, metric: str, title: str, unit: str) -> go.Figure:
    if frame.empty or metric not in frame:
        return empty_figure()
    signed_metric = metric in {"cm_per_order", "contribution_margin"}
    colors = [
        _signed(value) if signed_metric else (TEAL if str(period).lower() == "night" else BLUE)
        for period, value in zip(frame["period"], frame[metric])
    ]
    values = frame[metric].astype(float).tolist()
    pad = max(max(abs(v) for v in values) * 0.20, 1.0)
    fig = go.Figure(
        go.Bar(
            x=frame["period"].str.title(),
            y=values,
            marker_color=colors,
            text=[f"{v:,.2f}" for v in values],
            textposition="outside",
            cliponaxis=False,
            hovertemplate=f"%{{x}}: %{{y:,.2f}} {unit}<extra></extra>",
        )
    )
    fig.update_yaxes(title=unit, range=[min(min(values) - pad, 0), max(values) + pad])
    fig.update_layout(bargap=0.55)
    fig.update_xaxes(tickangle=0)
    return _layout(fig, title, 300)


def waterfall(row: pd.Series, period: str) -> go.Figure:
    labels = ["Goods", "Fee", "Rider", "Pack", "Store", "CM"]
    values = [
        row["net_goods_revenue"],
        row["delivery_fee"],
        -row["rider_cost"],
        -row["packaging_cost"],
        -row["night_store_cost"],
        0,
    ]
    measures = ["absolute", "relative", "relative", "relative", "relative", "total"]
    running = 0.0
    points = []
    for value, measure in zip(values, measures):
        running = value if measure == "absolute" else running + value
        points.append(running)
    total_cm = float(row["contribution_margin"])
    points.append(total_cm)
    pad = max(max(abs(point) for point in points) * 0.16, 1.0)
    text = [f"{value:,.0f}" for value in values[:-1]] + [f"{total_cm:,.0f}"]
    fig = go.Figure(
        go.Waterfall(
            orientation="v",
            measure=measures,
            x=labels,
            y=values,
            text=text,
            textposition="outside",
            cliponaxis=False,
            textfont=dict(size=11),
            connector=dict(line=dict(color=GRID, width=1.2)),
            increasing=dict(marker=dict(color=GREEN)),
            decreasing=dict(marker=dict(color=CORAL)),
            totals=dict(marker=dict(color=BLUE)),
            hovertemplate="%{x}: INR %{y:,.0f}<extra></extra>",
        )
    )
    fig.add_hline(y=0, line_color=MUTED, line_width=1.2)
    fig.update_xaxes(tickangle=0, tickfont=dict(size=11))
    fig.update_yaxes(title="INR", range=[min(0, min(points)) - pad, max(0, max(points)) + pad])
    return _layout(fig, f"{period.title()} margin bridge - final CM {total_cm:,.0f} INR", 460)


def city_net_gmv(city: pd.DataFrame) -> go.Figure:
    if city.empty:
        return empty_figure()
    frame = city.sort_values("net_gmv")
    values = frame["net_gmv"].astype(float).tolist()
    upper = max(values) * 1.22 if max(values) > 0 else 1
    fig = go.Figure(
        go.Bar(
            x=values,
            y=frame["city"],
            orientation="h",
            marker_color=TEAL,
            text=[f"{value/1e6:,.1f}M" for value in values],
            textposition="outside",
            cliponaxis=False,
            textfont=dict(size=11),
            hovertemplate="%{y}: INR %{x:,.0f}<extra></extra>",
        )
    )
    fig.update_xaxes(title="Net GMV (INR)", range=[min(min(values), 0), upper])
    fig.update_yaxes(tickfont=dict(size=11))
    return _layout(fig, "Net GMV by city (aggregated)", 360)


def city_cm(city: pd.DataFrame) -> go.Figure:
    if city.empty:
        return empty_figure()
    frame = city.sort_values("cm_per_order")
    values = frame["cm_per_order"].astype(float).tolist()
    pad = max(max(abs(v) for v in values) * 0.25, 1.0)
    fig = go.Figure(
        go.Bar(
            x=values,
            y=frame["city"],
            orientation="h",
            marker_color=[_signed(value) for value in values],
            text=[f"{value:,.2f}" for value in values],
            textposition="outside",
            cliponaxis=False,
            textfont=dict(size=11),
            hovertemplate="%{y}: INR %{x:,.2f}/order<extra></extra>",
        )
    )
    fig.add_vline(x=0, line_color=SLATE, line_width=1)
    fig.update_xaxes(
        title="CM per order (INR)",
        range=[min(values) - pad, max(values) + pad],
    )
    fig.update_yaxes(tickfont=dict(size=11))
    return _layout(fig, "Contribution margin per order by city", 360)


def hour_cm(hour: pd.DataFrame) -> go.Figure:
    if hour.empty:
        return empty_figure()
    values = hour["cm_per_order"].astype(float).tolist()
    fig = go.Figure(
        go.Bar(
            x=hour["hour_ist"],
            y=values,
            marker_color=[_signed(value) for value in values],
            hovertemplate="Hour %{x}: INR %{y:,.2f}/order<extra></extra>",
        )
    )
    fig.add_vrect(x0=-0.5, x1=3.5, fillcolor=TEAL, opacity=0.08, line_width=0)
    fig.add_hline(y=0, line_color=SLATE, line_width=1)
    fig.update_xaxes(dtick=1, title="Hour of day (IST)", tickangle=0, tickfont=dict(size=10))
    fig.update_yaxes(title="CM per order (INR)")
    return _layout(fig, "Hourly CM per order (teal band = night; bars coloured by sign)", 400)


def city_band_heatmap(band: pd.DataFrame) -> go.Figure:
    if band.empty:
        return empty_figure()
    pivot = band.pivot(index="city", columns="hour_band", values="cm_per_order")
    pivot = pivot.reindex(columns=[c for c in HOUR_BAND_ORDER if c in pivot.columns])
    short = {
        "00-03 Night": "00-03<br>Night",
        "04-07 Early morning": "04-07<br>Early",
        "08-11 Morning": "08-11<br>Morning",
        "12-15 Midday": "12-15<br>Midday",
        "16-19 Evening": "16-19<br>Evening",
        "20-23 Late night": "20-23<br>Late",
    }
    fig = go.Figure(
        go.Heatmap(
            z=pivot.values,
            x=[short.get(c, c) for c in pivot.columns],
            y=list(pivot.index),
            colorscale=[[0, CORAL], [0.5, "#0B1220"], [1, GREEN]],
            zmid=0,
            text=np.round(pivot.values, 1),
            texttemplate="%{text}",
            textfont=dict(size=11),
            hovertemplate="%{y} / %{x}: INR %{z:,.2f}/order<extra></extra>",
            colorbar=dict(
                title=dict(text="INR/order", font=dict(color=MUTED)),
                tickfont=dict(color=MUTED),
            ),
        )
    )
    fig.update_xaxes(tickangle=0)
    return _layout(fig, "CM per order by city and hour band", 420)


def cohort_metric(frame: pd.DataFrame, metric: str, title: str, unit: str) -> go.Figure:
    if frame.empty or metric not in frame:
        return empty_figure()
    values = frame[metric].astype(float).tolist()
    colors = [TEAL if str(c).lower().startswith("night") else BLUE for c in frame["cohort"]]
    pad = max(max(abs(v) for v in values) * 0.18, 0.1)
    fig = go.Figure(
        go.Bar(
            x=frame["cohort"],
            y=values,
            marker_color=colors,
            text=[f"{v:,.4f}" for v in values],
            textposition="outside",
            cliponaxis=False,
            hovertemplate=f"%{{x}}: %{{y:,.4f}} {unit}<extra></extra>",
        )
    )
    fig.update_yaxes(title=unit, range=[min(min(values) - pad, 0), max(values) + pad])
    return _layout(fig, title, 340)


def experiment_metric(
    metrics: pd.DataFrame, name: str, title: str, unit: str, groups=None
) -> go.Figure:
    if metrics.empty:
        return empty_figure()
    row = metrics[metrics["metric"].str.lower() == name.lower()]
    if row.empty:
        return empty_figure()
    row = row.iloc[0]
    selected = [
        group
        for group in ["control", "free_delivery"]
        if group in (groups or ["control", "free_delivery"])
    ]
    if not selected:
        return empty_figure()
    scale = 100.0 if unit == "%" else 1.0
    labels = {"control": "Control", "free_delivery": "Free delivery"}
    values = [row[group] * scale for group in selected]
    colors = {"control": BLUE, "free_delivery": TEAL}
    pad = max(max(abs(v) for v in values) * 0.24, 0.1)
    fig = go.Figure(
        go.Bar(
            x=values,
            y=[labels[group] for group in selected],
            orientation="h",
            marker_color=[colors[group] for group in selected],
            text=[f"{value:,.4f}" for value in values],
            textposition="outside",
            cliponaxis=False,
            hovertemplate=f"%{{y}}: %{{x:,.4f}} {unit}<extra></extra>",
        )
    )
    fig.update_xaxes(title=unit, range=[min(min(values) - pad, 0), max(values) + pad])
    fig.update_yaxes(autorange="reversed", title="")
    return _layout(fig, title, 320)


def experiment_frequency(frequency: pd.DataFrame) -> go.Figure:
    if frequency.empty:
        return empty_figure()
    fig = go.Figure()
    buckets = ["users_0", "users_1", "users_2", "users_3plus"]
    labels = ["0", "1", "2", "3+"]
    for group, color in (("control", BLUE), ("free_delivery", TEAL)):
        row = frequency[frequency["experiment_group"] == group]
        if row.empty:
            continue
        fig.add_trace(
            go.Bar(
                x=labels,
                y=[row.iloc[0][b] for b in buckets],
                name=group,
                marker_color=color,
                hovertemplate="%{x} night orders: %{y:,} users<extra></extra>",
            )
        )
    fig.update_layout(barmode="group")
    fig.update_xaxes(title="Night orders per assigned user")
    fig.update_yaxes(title="Assigned users")
    return _layout(fig, "Night-order frequency by experiment group", 360)


def weekly_novelty(weekly: pd.DataFrame, groups=None) -> go.Figure:
    if weekly.empty:
        return empty_figure()
    groups = groups or ["control", "free_delivery"]
    fig = go.Figure()
    for group, color, label in (
        ("control", BLUE, "Control"),
        ("free_delivery", TEAL, "Free delivery"),
    ):
        if group in groups and group in weekly:
            fig.add_trace(
                go.Scatter(
                    x=weekly["week_start"],
                    y=weekly[group],
                    name=f"{label} orders/user",
                    mode="lines+markers",
                    line=dict(color=color, width=2.8),
                    marker=dict(size=7),
                    fill="tonexty" if group == "free_delivery" and "control" in groups else None,
                    fillcolor="rgba(45,212,191,0.10)" if group == "free_delivery" and "control" in groups else None,
                    hovertemplate="%{x}: %{y:.4f} orders/user<extra></extra>",
                )
            )
    if {"control", "free_delivery"} <= set(groups) and "lift_pct" in weekly and not weekly.empty:
        last = weekly.iloc[-1]
        fig.add_annotation(
            x=last["week_start"],
            y=max(last["control"], last["free_delivery"]),
            text=f"Final lift {last['lift_pct']:+.2f}%",
            showarrow=False,
            yshift=18,
            font=dict(size=10, color=MUTED),
        )
    fig.update_yaxes(title_text="Orders per assigned user")
    fig.update_xaxes(
        tickangle=0,
        tickmode="array",
        tickvals=list(weekly["week_start"]),
        ticktext=[pd.Timestamp(v).strftime("%d %b") for v in weekly["week_start"]],
    )
    return _layout(fig, "Week-by-week novelty effect", 380)


def forecast_chart(history: pd.DataFrame, future: pd.DataFrame) -> go.Figure:
    if history.empty and future.empty:
        return empty_figure()
    fig = go.Figure()
    if not future.empty:
        fig.add_trace(
            go.Scatter(
                x=future["week_start"],
                y=future["upper_95"],
                mode="lines",
                line=dict(width=0),
                showlegend=False,
                hoverinfo="skip",
            )
        )
        fig.add_trace(
            go.Scatter(
                x=future["week_start"],
                y=future["lower_95"],
                mode="lines",
                line=dict(width=0),
                fill="tonexty",
                fillcolor="rgba(45,212,191,0.15)",
                name="95% interval",
                hoverinfo="skip",
            )
        )
        fig.add_trace(
            go.Scatter(
                x=future["week_start"],
                y=future["point_forecast"],
                mode="lines+markers",
                name="Forecast (naive baseline)",
                line=dict(color=TEAL, width=2.8, dash="dash"),
                marker=dict(size=7, color=TEAL),
            )
        )
    if not history.empty:
        fig.add_trace(
            go.Scatter(
                x=history["week_start"],
                y=history["actual_orders"],
                mode="lines+markers",
                name="Actual night orders",
                line=dict(color=BLUE, width=2.8),
                marker=dict(size=7, color=BLUE),
            )
        )
    if not history.empty and not future.empty:
        fig.add_vline(
            x=future["week_start"].iloc[0],
            line_color=SLATE,
            line_dash="dot",
            line_width=1,
            annotation_text="Forecast",
            annotation_font_color=MUTED,
        )
    combined = sorted(set(history["week_start"]) | set(future["week_start"]))
    fig.update_xaxes(
        title="Week starting",
        tickangle=0,
        tickmode="array",
        tickvals=combined,
        ticktext=[pd.Timestamp(v).strftime("%d %b") for v in combined],
    )
    fig.update_yaxes(title="Night orders")
    return _layout(fig, "Four-week night demand forecast (planning range, not a guarantee)", 400)


def simulator_volume(curve: pd.DataFrame, break_even: float | None) -> go.Figure:
    if curve.empty:
        return empty_figure()
    fig = go.Figure(
        go.Scatter(
            x=curve["volume"],
            y=curve["total_cm"],
            mode="lines",
            line=dict(color=BLUE, width=3),
            fill="tozeroy",
            fillcolor="rgba(37,99,235,0.12)",
            hovertemplate="%{x:,} orders: INR %{y:,.0f} CM<extra></extra>",
        )
    )
    fig.add_hline(y=0, line_color=SLATE, line_width=1)
    if break_even is not None and np.isfinite(break_even):
        fig.add_vline(
            x=break_even,
            line_color=AMBER,
            line_dash="dash",
            line_width=1.6,
            annotation_text=f"Break-even {break_even:,.0f}",
            annotation_font_color=AMBER,
        )
    fig.update_xaxes(title="Night orders")
    fig.update_yaxes(title="Contribution margin (INR)")
    return _layout(fig, "Contribution margin vs night order volume", 380)


def simulator_tornado(tornado: pd.DataFrame) -> go.Figure:
    if tornado.empty:
        return empty_figure()
    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            y=tornado["driver"],
            x=tornado["low_delta"],
            orientation="h",
            name="Driver -10%",
            marker_color=CORAL,
            hovertemplate="%{y} -10%%: INR %{x:,.0f}<extra></extra>",
        )
    )
    fig.add_trace(
        go.Bar(
            y=tornado["driver"],
            x=tornado["high_delta"],
            orientation="h",
            name="Driver +10%",
            marker_color=GREEN,
            hovertemplate="%{y} +10%%: INR %{x:,.0f}<extra></extra>",
        )
    )
    fig.add_vline(x=0, line_color=SLATE, line_width=1)
    fig.update_layout(barmode="relative")
    fig.update_xaxes(title="Change in total contribution margin (INR)")
    fig.update_yaxes(tickfont=dict(size=11), automargin=True)
    return _layout(fig, "Profitability sensitivity: +/-10% on each driver", 470)
