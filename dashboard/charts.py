"""Plotly charts for the aggregate-only public dashboard."""
from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

TEAL = "#2DD4BF"
AMBER = "#F59E0B"
CORAL = "#F87171"
BLUE = "#60A5FA"
SLATE = "#64748B"
TEXT = "#E6F1FF"
MUTED = "#94A3B8"
GRID = "rgba(148, 163, 184, 0.14)"
CARD = "#112240"
COLORWAY = [TEAL, AMBER, BLUE, CORAL]


def _layout(fig: go.Figure, title: str | None = None, height: int = 360) -> go.Figure:
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Inter, Segoe UI, sans-serif", color=TEXT, size=13),
        title=dict(text=title or "", font=dict(size=15, color=TEXT), x=0.01, xanchor="left") if title else None,
        margin=dict(l=10, r=10, t=48 if title else 16, b=10),
        height=height,
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1, bgcolor="rgba(0,0,0,0)", font=dict(color=MUTED, size=11)),
        hoverlabel=dict(bgcolor=CARD, bordercolor=TEAL, font=dict(color=TEXT, size=12)),
        colorway=COLORWAY,
    )
    fig.update_xaxes(gridcolor=GRID, linecolor=GRID, zeroline=False, tickfont=dict(color=MUTED))
    fig.update_yaxes(gridcolor=GRID, linecolor=GRID, zeroline=False, tickfont=dict(color=MUTED))
    return fig


def empty_figure(message: str = "No verified aggregate data available") -> go.Figure:
    fig = go.Figure()
    fig.add_annotation(text=message, x=0.5, y=0.5, xref="paper", yref="paper", showarrow=False, font=dict(color=MUTED, size=14))
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False)
    return _layout(fig, height=280)


def night_day_metric(frame: pd.DataFrame, metric: str, title: str, unit: str) -> go.Figure:
    if frame.empty or metric not in frame:
        return empty_figure()
    colors = [TEAL if str(p).lower() == "night" else "#334155" for p in frame["period"]]
    fig = go.Figure(
        go.Bar(
            x=frame["period"].str.title(),
            y=frame[metric],
            marker_color=colors,
            text=[f"{v:,.2f}" for v in frame[metric]],
            textposition="outside",
            hovertemplate=f"%{{x}}: %{{y:,.2f}} {unit}<extra></extra>",
        )
    )
    fig.update_yaxes(title=unit)
    return _layout(fig, title, 300)


def waterfall(row: pd.Series, period: str) -> go.Figure:
    labels = ["Net goods", "Delivery fee", "Rider cost", "Packaging", "Night store", "Contribution margin"]
    values = [
        row["net_goods_revenue"],
        row["delivery_fee"],
        -row["rider_cost"],
        -row["packaging_cost"],
        -row["night_store_cost"],
        0,
    ]
    measures = ["absolute", "relative", "relative", "relative", "relative", "total"]
    fig = go.Figure(
        go.Waterfall(
            orientation="v",
            measure=measures,
            x=labels,
            y=values,
            text=[f"{v:,.0f}" if m != "total" else "" for v, m in zip(values, measures)],
            textposition="outside",
            connector=dict(line=dict(color=GRID, width=1)),
            increasing=dict(marker=dict(color=TEAL)),
            decreasing=dict(marker=dict(color=CORAL)),
            totals=dict(marker=dict(color=BLUE)),
            hovertemplate="%{x}: INR %{y:,.0f}<extra></extra>",
        )
    )
    fig.add_hline(y=0, line_color=SLATE, line_width=1)
    fig.update_yaxes(title="INR")
    return _layout(fig, f"{period.title()}: margin waterfall", 360)


def city_net_gmv(city: pd.DataFrame) -> go.Figure:
    if city.empty:
        return empty_figure()
    frame = city.sort_values("net_gmv")
    fig = go.Figure(
        go.Bar(
            x=frame["net_gmv"],
            y=frame["city"],
            orientation="h",
            marker_color=TEAL,
            text=[f"{value/1e6:,.1f}M" for value in frame["net_gmv"]],
            textposition="outside",
            hovertemplate="%{y}: INR %{x:,.0f}<extra></extra>",
        )
    )
    fig.update_xaxes(title="Net GMV (INR)")
    return _layout(fig, "Net GMV by city (aggregated)", 320)


def city_cm(city: pd.DataFrame) -> go.Figure:
    if city.empty:
        return empty_figure()
    frame = city.sort_values("cm_per_order")
    fig = go.Figure(
        go.Bar(
            x=frame["cm_per_order"],
            y=frame["city"],
            orientation="h",
            marker_color=[TEAL if value >= 0 else CORAL for value in frame["cm_per_order"]],
            hovertemplate="%{y}: INR %{x:,.2f}/order<extra></extra>",
        )
    )
    fig.add_vline(x=0, line_color=SLATE, line_width=1)
    fig.update_xaxes(title="CM per order (INR)")
    return _layout(fig, "Contribution margin per order by city", 320)


def hour_cm(hour: pd.DataFrame) -> go.Figure:
    if hour.empty:
        return empty_figure()
    colors = [TEAL if int(h) < 4 else BLUE for h in hour["hour_ist"]]
    fig = go.Figure(
        go.Bar(
            x=hour["hour_ist"],
            y=hour["cm_per_order"],
            marker_color=colors,
            hovertemplate="Hour %{x}: INR %{y:,.2f}/order<extra></extra>",
        )
    )
    fig.add_hline(y=0, line_color=SLATE, line_width=1)
    fig.update_xaxes(dtick=1, title="Hour of day (IST)")
    fig.update_yaxes(title="CM per order (INR)")
    return _layout(fig, "Contribution margin per order by hour (teal = night)", 340)


def city_band_heatmap(band: pd.DataFrame) -> go.Figure:
    if band.empty:
        return empty_figure()
    pivot = band.pivot(index="city", columns="hour_band", values="cm_per_order")
    order = ["00-03 Night", "04-07 Early morning", "08-11 Morning", "12-15 Midday", "16-19 Evening", "20-23 Late night"]
    pivot = pivot.reindex(columns=[c for c in order if c in pivot.columns])
    fig = go.Figure(
        go.Heatmap(
            z=pivot.values,
            x=list(pivot.columns),
            y=list(pivot.index),
            colorscale=[[0, CORAL], [0.5, "#1E293B"], [1, TEAL]],
            zmid=0,
            text=np.round(pivot.values, 1),
            texttemplate="%{text}",
            hovertemplate="%{y} / %{x}: INR %{z:,.2f}/order<extra></extra>",
            colorbar=dict(title="INR/order", tickfont=dict(color=MUTED)),
        )
    )
    return _layout(fig, "CM per order by city and hour band", 380)


def experiment_metric(metrics: pd.DataFrame, name: str, title: str, unit: str) -> go.Figure:
    if metrics.empty:
        return empty_figure()
    row = metrics[metrics["metric"].str.lower() == name.lower()]
    if row.empty:
        return empty_figure()
    row = row.iloc[0]
    scale = 100.0 if unit == "%" else 1.0
    values = [row["control"] * scale, row["free_delivery"] * scale]
    fig = go.Figure(
        go.Bar(
            x=["Control", "Free delivery"],
            y=values,
            marker_color=["#334155", TEAL],
            text=[f"{value:,.4f}" for value in values],
            textposition="outside",
            hovertemplate=f"%{{x}}: %{{y:,.4f}} {unit}<extra></extra>",
        )
    )
    fig.update_yaxes(title=unit)
    return _layout(fig, title, 300)


def experiment_frequency(frequency: pd.DataFrame) -> go.Figure:
    if frequency.empty:
        return empty_figure()
    fig = go.Figure()
    buckets = ["users_0", "users_1", "users_2", "users_3plus"]
    labels = ["0", "1", "2", "3+"]
    for group, color in (("control", "#64748B"), ("free_delivery", TEAL)):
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
    return _layout(fig, "Night-order frequency by experiment group", 320)


def weekly_novelty(weekly: pd.DataFrame) -> go.Figure:
    if weekly.empty:
        return empty_figure()
    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_trace(
        go.Bar(
            x=weekly["week_start"],
            y=weekly["lift_pct"],
            name="Weekly lift %",
            marker_color="rgba(45,212,191,0.28)",
            hovertemplate="%{x}: %{y:+.2f}% lift<extra></extra>",
        ),
        secondary_y=True,
    )
    for group, color in (("control", "#94A3B8"), ("free_delivery", TEAL)):
        if group in weekly:
            fig.add_trace(
                go.Scatter(
                    x=weekly["week_start"],
                    y=weekly[group],
                    name=f"{group} orders/user",
                    mode="lines+markers",
                    line=dict(color=color, width=2.5),
                    marker=dict(size=6),
                    hovertemplate="%{x}: %{y:.4f} orders/user<extra></extra>",
                ),
                secondary_y=False,
            )
    fig.update_yaxes(title_text="Orders per assigned user", secondary_y=False)
    fig.update_yaxes(title_text="Lift (%)", secondary_y=True, showgrid=False)
    return _layout(fig, "Week-by-week novelty effect", 360)


def forecast_chart(history: pd.DataFrame, future: pd.DataFrame) -> go.Figure:
    if history.empty or future.empty:
        return empty_figure()
    fig = go.Figure()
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
            x=history["week_start"],
            y=history["actual_orders"],
            mode="lines+markers",
            name="Actual night orders",
            line=dict(color="#94A3B8", width=2.5),
            marker=dict(size=6),
        )
    )
    fig.add_trace(
        go.Scatter(
            x=future["week_start"],
            y=future["point_forecast"],
            mode="lines+markers",
            name="Forecast (naive baseline)",
            line=dict(color=TEAL, width=2.5, dash="dash"),
            marker=dict(size=7),
        )
    )
    fig.update_xaxes(title="Week starting")
    fig.update_yaxes(title="Night orders")
    return _layout(fig, "Four-week night demand forecast (planning range, not a guarantee)", 380)


def simulator_volume(curve: pd.DataFrame, break_even: float | None) -> go.Figure:
    if curve.empty:
        return empty_figure()
    fig = go.Figure(
        go.Scatter(
            x=curve["volume"],
            y=curve["total_cm"],
            mode="lines",
            line=dict(color=TEAL, width=3),
            fill="tozeroy",
            fillcolor="rgba(45,212,191,0.10)",
            hovertemplate="%{x:,} orders: INR %{y:,.0f} CM<extra></extra>",
        )
    )
    fig.add_hline(y=0, line_color=SLATE, line_width=1)
    if break_even is not None and np.isfinite(break_even):
        fig.add_vline(
            x=break_even,
            line_color=AMBER,
            line_dash="dash",
            line_width=1.5,
            annotation_text=f"Break-even {break_even:,.0f}",
            annotation_font_color=AMBER,
        )
    fig.update_xaxes(title="Night orders")
    fig.update_yaxes(title="Contribution margin (INR)")
    return _layout(fig, "Contribution margin vs night order volume", 340)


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
            marker_color=TEAL,
            hovertemplate="%{y} +10%%: INR %{x:,.0f}<extra></extra>",
        )
    )
    fig.add_vline(x=0, line_color=SLATE, line_width=1)
    fig.update_layout(barmode="relative")
    fig.update_xaxes(title="Change in total contribution margin (INR)")
    return _layout(fig, "Profitability sensitivity: +/-10% on each driver", 380)
