"""Reusable UI components for the public aggregate-only dashboard."""
from __future__ import annotations

from datetime import datetime

import numpy as np
import pandas as pd
import streamlit as st

CSS = """
<style>
:root { --navy:#0A192F; --card:#112240; --teal:#2DD4BF; --text:#E6F1FF; --muted:#94A3B8; }
.stApp {
  background:
    radial-gradient(1100px 500px at 10% -10%, rgba(45,212,191,0.10), transparent 60%),
    radial-gradient(900px 450px at 95% 0%, rgba(96,165,250,0.08), transparent 55%), #0A192F;
  color: var(--text);
}
[data-testid="stSidebar"] { background: linear-gradient(180deg,#0B1730,#0A1428); border-right:1px solid rgba(148,163,184,0.14); }
[data-testid="stHeader"] { background: transparent; }
.block-container { padding-top:1.3rem; padding-bottom:2.5rem; max-width:1450px; }
h1,h2,h3,h4 { color:var(--text); letter-spacing:-0.02em; }
#MainMenu, footer { visibility:hidden; }
.brand-eyebrow { color:var(--teal); font-size:.72rem; letter-spacing:.16em; text-transform:uppercase; font-weight:700; }
.brand-title { font-size:1.45rem; font-weight:800; line-height:1.1; margin-top:.2rem; }
.brand-sub { color:var(--muted); font-size:.82rem; margin-top:.25rem; }
.page-eyebrow { color:var(--teal); font-size:.72rem; font-weight:700; letter-spacing:.16em; text-transform:uppercase; }
.page-title { font-size:2rem; font-weight:850; line-height:1.1; margin:.18rem 0 .25rem 0; }
.page-subtitle { color:var(--muted); font-size:.95rem; max-width:950px; }
.kpi-grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(180px,1fr)); gap:14px; margin:.35rem 0 1.1rem 0; }
.kpi-card { background:linear-gradient(145deg,rgba(17,34,64,.98),rgba(13,27,52,.98)); border:1px solid rgba(45,212,191,.18); border-radius:16px; padding:16px 18px 14px; box-shadow:0 10px 28px rgba(2,8,20,.35); min-height:108px; }
.kpi-label { color:var(--muted); font-size:.74rem; font-weight:650; letter-spacing:.06em; text-transform:uppercase; }
.kpi-value { font-size:1.55rem; font-weight:800; margin-top:.32rem; line-height:1.1; }
.kpi-help { color:var(--muted); font-size:.72rem; margin-top:.35rem; }
.section-head { margin:1.1rem 0 .45rem 0; }
.section-title { font-size:1.2rem; font-weight:800; }
.section-sub { color:var(--muted); font-size:.82rem; margin-left:8px; }
.insight { border-left:3px solid var(--teal); background:rgba(45,212,191,.07); padding:.7rem .9rem; border-radius:0 10px 10px 0; color:#D8E6F5; font-size:.86rem; margin:.3rem 0 .55rem 0; }
.insight.warn { border-left-color:#F59E0B; background:rgba(245,158,11,.08); }
.insight.bad { border-left-color:#F87171; background:rgba(248,113,113,.08); }
.insight.good { border-left-color:#2DD4BF; background:rgba(45,212,191,.07); }
.empty-state { border:1px dashed rgba(148,163,184,.35); border-radius:14px; padding:2rem; text-align:center; color:var(--muted); background:rgba(17,34,64,.35); margin:.5rem 0 1rem 0; }
.footer-note { color:var(--muted); font-size:.72rem; border-top:1px solid rgba(148,163,184,.14); padding-top:.7rem; margin-top:2rem; }
.pill-row { display:flex; flex-wrap:wrap; gap:6px; margin:.2rem 0 .8rem 0; }
.pill { background:rgba(45,212,191,.10); color:#A7F3D0; border:1px solid rgba(45,212,191,.25); padding:3px 9px; border-radius:999px; font-size:.72rem; font-weight:600; }
.pill.muted { background:rgba(148,163,184,.08); color:var(--muted); border-color:rgba(148,163,184,.18); }
[data-testid="stDataFrame"] { border:1px solid rgba(148,163,184,.16); border-radius:12px; }
</style>
"""


def inject_theme() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def brand_block(container=None) -> None:
    container = container or st
    container.markdown(
        '<div style="padding:.35rem 0 1rem 0">'
        '<div class="brand-eyebrow">Zippto Analytics</div>'
        '<div class="brand-title">Night Owl</div>'
        '<div class="brand-sub">Public aggregate release</div></div>',
        unsafe_allow_html=True,
    )


def page_header(title: str, subtitle: str, eyebrow: str = "Zippto Night Owl Analytics") -> None:
    st.markdown(
        f'<div><div class="page-eyebrow">{eyebrow}</div>'
        f'<div class="page-title">{title}</div>'
        f'<div class="page-subtitle">{subtitle}</div></div>',
        unsafe_allow_html=True,
    )


def section(title: str, subtitle: str | None = None) -> None:
    sub = f'<span class="section-sub">{subtitle}</span>' if subtitle else ""
    st.markdown(f'<div class="section-head"><span class="section-title">{title}</span>{sub}</div>', unsafe_allow_html=True)


def kpi_grid(cards: list[dict]) -> None:
    html = ['<div class="kpi-grid">']
    for card in cards:
        help_text = f'<div class="kpi-help">{card["help"]}</div>' if card.get("help") else ""
        html.append(
            f'<div class="kpi-card"><div class="kpi-label">{card["label"]}</div>'
            f'<div class="kpi-value">{card["value"]}</div>{help_text}</div>'
        )
    html.append("</div>")
    st.markdown("".join(html), unsafe_allow_html=True)


def insight(text: str, tone: str = "info") -> None:
    st.markdown(f'<div class="insight {tone if tone != "info" else ""}">{text}</div>', unsafe_allow_html=True)


def pills(items: list[str], muted: list[str] | None = None, container=None) -> None:
    container = container or st
    html = ['<div class="pill-row">']
    for item in items:
        html.append(f'<span class="pill">{item}</span>')
    for item in muted or []:
        html.append(f'<span class="pill muted">{item}</span>')
    html.append("</div>")
    container.markdown("".join(html), unsafe_allow_html=True)


def data_table(frame: pd.DataFrame, height: int = 340, column_config: dict | None = None) -> None:
    if frame.empty:
        st.markdown('<div class="empty-state">No verified aggregate rows available.</div>', unsafe_allow_html=True)
        return
    st.dataframe(frame, height=height, width="stretch", hide_index=True, column_config=column_config)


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
