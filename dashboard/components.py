"""Reusable UI components for the public aggregate-only dashboard."""
from __future__ import annotations

from datetime import datetime

import numpy as np
import pandas as pd
import streamlit as st

TEAL = "#2DD4BF"
TEAL_SOFT = "#99F6E4"
BLUE = "#60A5FA"
BLUE_SOFT = "#93C5FD"
GREEN = "#2DD4BF"
AMBER = "#F59E0B"
CORAL = "#F87171"
TEXT = "#E6F1FF"
MUTED = "#94A3B8"

CSS = """
<style>
:root {
  --owl-bg: #0A192F;
  --owl-card: #112240;
  --owl-card-2: #0E1B33;
  --owl-red: #2DD4BF;
  --owl-red-soft: #99F6E4;
  --owl-blue: #60A5FA;
  --owl-blue-soft: #93C5FD;
  --owl-green: #2DD4BF;
  --owl-text: #E6F1FF;
  --owl-muted: #94A3B8;
  --owl-border: rgba(148, 163, 184, 0.16);
}
.stApp {
  background-color: var(--owl-bg);
  background-image:
    radial-gradient(1100px 500px at 10% -10%, rgba(45, 212, 191, 0.10), transparent 60%),
    radial-gradient(900px 450px at 95% 0%, rgba(96, 165, 250, 0.08), transparent 55%);
  color: var(--owl-text);
}
[data-testid="stSidebar"] {
  background: linear-gradient(180deg, #0B1730 0%, #0A1428 100%);
  border-right: 1px solid rgba(148, 163, 184, 0.14);
}
[data-testid="stSidebar"] .stRadio label {
  border-radius: 10px;
  padding: 6px 9px;
  transition: background 120ms ease, border-color 120ms ease;
  border: 1px solid transparent;
}
[data-testid="stSidebar"] .stRadio label:hover { background: rgba(96, 165, 250, 0.12); }
[data-testid="stSidebar"] .stRadio label:has(input:checked) {
  background: linear-gradient(90deg, rgba(45,212,191,0.18), rgba(96,165,250,0.14));
  border-color: rgba(45, 212, 191, 0.35);
}
[data-testid="stHeader"] { background: transparent; }
.block-container { padding-top: 1.4rem; padding-bottom: 2.7rem; max-width: 1500px; }
h1, h2, h3, h4 { color: var(--owl-text); letter-spacing: -0.02em; }
p, li, label, span { color: inherit; }
a { color: var(--owl-blue-soft); }
#MainMenu, footer { visibility: hidden; }

.brand-block { padding: .4rem 0 1.1rem 0; }
.brand-eyebrow {
  color: var(--owl-red-soft); font-size: .70rem; letter-spacing: .18em;
  text-transform: uppercase; font-weight: 800;
}
.brand-title { font-size: 1.55rem; font-weight: 850; line-height: 1.05; margin-top: .25rem; }
.brand-title span { color: var(--owl-red-soft); }
.brand-sub { color: var(--owl-muted); font-size: .80rem; margin-top: .3rem; }

.page-header {
  position: relative; overflow: hidden; border: 1px solid var(--owl-border);
  background: linear-gradient(120deg, rgba(17,34,64,.96), rgba(13,27,52,.92));
  border-radius: 18px; padding: 20px 24px 18px 24px; margin-bottom: 1.1rem;
  box-shadow: 0 16px 38px rgba(2,8,20,.28);
}
.page-eyebrow {
  color: var(--owl-red-soft); font-size: .70rem; font-weight: 800;
  letter-spacing: .17em; text-transform: uppercase;
}
.page-title { font-size: 2.1rem; font-weight: 860; line-height: 1.08; margin: .22rem 0 .3rem 0; }
.page-subtitle { color: var(--owl-muted); font-size: .95rem; max-width: 920px; line-height: 1.45; }

.kpi-grid {
  display: grid; grid-template-columns: repeat(auto-fit, minmax(185px, 1fr));
  gap: 13px; margin: .35rem 0 1.15rem 0;
}
.kpi-card {
  position: relative; overflow: hidden;
  background: linear-gradient(145deg, rgba(17,34,64,.98), rgba(13,27,52,.98));
  border: 1px solid rgba(45, 212, 191, 0.18); border-radius: 16px;
  padding: 16px 17px 14px 17px; min-height: 112px;
  box-shadow: 0 10px 28px rgba(2,8,20,.35);
}
.kpi-card::before {
  content: ""; position: absolute; left: 0; top: 0; right: 0; height: 3px;
  background: linear-gradient(90deg, var(--owl-red), var(--owl-blue));
}
.kpi-card.kpi-good::before { background: linear-gradient(90deg, var(--owl-green), #86EFAC); }
.kpi-card.kpi-bad::before { background: linear-gradient(90deg, #F87171, #F59E0B); }
.kpi-card.kpi-warn::before { background: linear-gradient(90deg, #F59E0B, #FDE68A); }
.kpi-label {
  color: var(--owl-muted); font-size: .72rem; font-weight: 700;
  letter-spacing: .07em; text-transform: uppercase;
}
.kpi-value { font-size: 1.66rem; font-weight: 820; margin-top: .35rem; line-height: 1.08; }
.kpi-value.tone-good { color: #2DD4BF; }
.kpi-value.tone-bad { color: #F87171; }
.kpi-value.tone-warn { color: #FBBF24; }
.kpi-value.tone-neutral { color: var(--owl-text); }
.kpi-help { color: var(--owl-muted); font-size: .72rem; margin-top: .4rem; line-height: 1.35; }

.section-head {
  display: flex; align-items: baseline; gap: 10px;
  margin: 1.35rem 0 .55rem 0; padding-left: 10px;
  border-left: 3px solid var(--owl-red);
}
.section-title { font-size: 1.18rem; font-weight: 820; }
.section-sub { color: var(--owl-muted); font-size: .82rem; }

.insight {
  border: 1px solid rgba(96,165,250,.25); border-left: 3px solid var(--owl-blue);
  background: rgba(96,165,250,.09); padding: .72rem .92rem; border-radius: 0 10px 10px 0;
  color: #DCE7F5; font-size: .86rem; margin: .3rem 0 .6rem 0; line-height: 1.45;
}
.insight.warn { border-color: rgba(245,158,11,.32); border-left-color: #F59E0B; background: rgba(245,158,11,.09); }
.insight.bad { border-color: rgba(248,113,113,.36); border-left-color: #F87171; background: rgba(248,113,113,.10); }
.insight.good { border-color: rgba(45,212,191,.30); border-left-color: #2DD4BF; background: rgba(45,212,191,.09); }

.empty-state {
  border: 1px dashed rgba(148,163,184,.35); border-radius: 14px;
  padding: 2rem; text-align: center; color: var(--owl-muted);
  background: rgba(13,21,38,.55); margin: .5rem 0 1rem 0;
}
.footer-note {
  color: var(--owl-muted); font-size: .71rem; border-top: 1px solid var(--owl-border);
  padding-top: .75rem; margin-top: 2.2rem; line-height: 1.5;
}
.pill-row { display: flex; flex-wrap: wrap; gap: 6px; margin: .2rem 0 .8rem 0; }
.pill {
  background: rgba(45,212,191,.10); color: #A7F3D0; border: 1px solid rgba(45,212,191,.25);
  padding: 3px 9px; border-radius: 999px; font-size: .71rem; font-weight: 650;
}
.pill.muted { background: rgba(148,163,184,.08); color: var(--owl-muted); border-color: rgba(148,163,184,.18); }

[data-testid="stDataFrame"] { border: 1px solid var(--owl-border); border-radius: 12px; overflow: hidden; }
[data-testid="stExpander"] {
  border: 1px solid var(--owl-border); border-radius: 12px;
  background: rgba(13,21,38,.55);
}
.stButton > button {
  background: linear-gradient(90deg, #0F766E, var(--owl-red));
  color: white; border: 0; border-radius: 10px; font-weight: 700;
}
.stButton > button:hover { background: linear-gradient(90deg, var(--owl-red), var(--owl-blue)); color: white; }
div[data-baseweb="select"] > div { background-color: #0F1E38; border-color: var(--owl-border); }
.stMultiSelect [data-baseweb="tag"] { background-color: rgba(45,212,191,.18); }
[data-testid="stMarkdownContainer"] code { color: #99F6E4; background: rgba(45,212,191,.10); }

@media (max-width: 900px) {
  .page-title { font-size: 1.6rem; }
  .page-header { padding: 15px 16px; }
  .kpi-grid { grid-template-columns: repeat(auto-fit, minmax(145px, 1fr)); }
  .kpi-value { font-size: 1.35rem; }
}
</style>
"""


def inject_theme() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def brand_block(container=None) -> None:
    container = container or st
    container.markdown(
        '<div class="brand-block">'
        '<div class="brand-eyebrow">Zippto Analytics</div>'
        '<div class="brand-title">Night <span>Owl</span></div>'
        '<div class="brand-sub">Public aggregate release</div></div>',
        unsafe_allow_html=True,
    )


def page_header(title: str, subtitle: str, eyebrow: str = "Zippto Night Owl Analytics") -> None:
    st.markdown(
        f'<div class="page-header"><div class="page-eyebrow">{eyebrow}</div>'
        f'<div class="page-title">{title}</div>'
        f'<div class="page-subtitle">{subtitle}</div></div>',
        unsafe_allow_html=True,
    )


def section(title: str, subtitle: str | None = None) -> None:
    sub = f'<span class="section-sub">{subtitle}</span>' if subtitle else ""
    st.markdown(
        f'<div class="section-head"><span class="section-title">{title}</span>{sub}</div>',
        unsafe_allow_html=True,
    )


def kpi_grid(cards: list[dict]) -> None:
    html = ['<div class="kpi-grid">']
    for card in cards:
        tone = card.get("tone", "neutral")
        help_text = f'<div class="kpi-help">{card["help"]}</div>' if card.get("help") else ""
        html.append(
            f'<div class="kpi-card kpi-{tone}">'
            f'<div class="kpi-label">{card["label"]}</div>'
            f'<div class="kpi-value tone-{tone}">{card["value"]}</div>'
            f"{help_text}</div>"
        )
    html.append("</div>")
    st.markdown("".join(html), unsafe_allow_html=True)


def insight(text: str, tone: str = "info") -> None:
    st.markdown(
        f'<div class="insight {tone if tone != "info" else ""}">{text}</div>',
        unsafe_allow_html=True,
    )


def pills(items: list[str], muted: list[str] | None = None, container=None) -> None:
    container = container or st
    html = ['<div class="pill-row">']
    for item in items:
        html.append(f'<span class="pill">{item}</span>')
    for item in muted or []:
        html.append(f'<span class="pill muted">{item}</span>')
    html.append("</div>")
    container.markdown("".join(html), unsafe_allow_html=True)


def _style_table(frame: pd.DataFrame):
    numeric = frame.select_dtypes(include="number").columns
    if len(numeric) == 0:
        return frame

    def cell(value, column):
        if pd.isna(value):
            return ""
        name = str(column).lower()
        financial = any(
            key in name
            for key in ["cm", "margin", "gmv", "fee", "cost", "difference", "lift", "revenue", "profit", "discount", "rider", "packaging", "forecast"]
        )
        if value < 0 and financial:
            return "color: #F87171; font-weight: 650"
        if value > 0 and any(key in name for key in ["cm", "margin", "difference", "lift"]):
            return "color: #2DD4BF; font-weight: 650"
        return ""

    styler = frame.style
    for column in numeric:
        styler = styler.map(lambda value, col=column: cell(value, col), subset=[column])
    return styler


def data_table(frame: pd.DataFrame, height: int = 340, column_config: dict | None = None) -> None:
    if frame.empty:
        st.markdown(
            '<div class="empty-state">No verified aggregate rows available.</div>',
            unsafe_allow_html=True,
        )
        return
    st.dataframe(
        _style_table(frame),
        height=height,
        width="stretch",
        hide_index=True,
        column_config=column_config,
    )


def footer(refresh_ts: datetime) -> None:
    rendered = datetime.now(refresh_ts.tzinfo)
    st.markdown(
        f'<div class="footer-note">Aggregate data refreshed: <b>{refresh_ts:%d %b %Y, %H:%M} IST</b> '
        f"&nbsp;|&nbsp; Page rendered: {rendered:%d %b %Y, %H:%M} IST &nbsp;|&nbsp; "
        "No customer-level records are included in this public release.</div>",
        unsafe_allow_html=True,
    )


def fmt_int(value) -> str:
    return "n/a" if value is None or pd.isna(value) else f"{int(value):,}"


def fmt_inr(value, compact: bool = False) -> str:
    if value is None or pd.isna(value):
        return "n/a"
    if compact:
        if abs(value) >= 1e7:
            return f"INR {value/1e7:,.2f} Cr"
        if abs(value) >= 1e5:
            return f"INR {value/1e5:,.2f} L"
    return f"INR {value:,.2f}"


def fmt_pct(value, decimals: int = 2) -> str:
    return "n/a" if value is None or pd.isna(value) else f"{value:,.{decimals}f}%"


def fmt_num(value, decimals: int = 2) -> str:
    return "n/a" if value is None or pd.isna(value) else f"{value:,.{decimals}f}"
