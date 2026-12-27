"""Build the final Zippto Night Owl assessment PDF from verified public aggregates.

Writes only: reports/Zippto_Night_Owl_Assessment_Report.pdf
Temporary HTML, charts and browser profile live in the OS temp directory.
"""
from __future__ import annotations

import base64
import html
import io
import json
import re
import shutil
import socket
import subprocess
import tempfile
import time
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import mistune
import pandas as pd
import requests
import websocket

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
DATA = ROOT / "data_public"
TMP = Path(tempfile.gettempdir()) / "zippto_report_build"
TMP.mkdir(parents=True, exist_ok=True)
CHROME = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
OUTPUT = REPORTS / "Zippto_Night_Owl_Assessment_Report.pdf"
REPORT_DATE = "22 December 2026"

TEAL = "#0F766E"
TEAL_LIGHT = "#99F6E4"
NAVY = "#0A192F"
AMBER = "#D97706"
CORAL = "#DC2626"
SLATE = "#64748B"
BLUE = "#2563EB"

plt.rcParams.update(
    {
        "font.family": "Segoe UI",
        "font.size": 9,
        "axes.edgecolor": "#CBD5E1",
        "axes.labelcolor": "#334155",
        "xtick.color": "#475569",
        "ytick.color": "#475569",
        "axes.titlecolor": NAVY,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "figure.facecolor": "white",
        "axes.facecolor": "white",
    }
)


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def esc(value) -> str:
    return html.escape(str(value))


def fmt_int(value) -> str:
    return "n/a" if pd.isna(value) else f"{int(value):,}"


def fmt_num(value, decimals=2) -> str:
    return "n/a" if pd.isna(value) else f"{value:,.{decimals}f}"


def fmt_inr(value) -> str:
    return "n/a" if pd.isna(value) else f"INR {value:,.2f}"


def fmt_pct(value, decimals=2) -> str:
    return "n/a" if pd.isna(value) else f"{value:,.{decimals}f}%"


def table(headers, rows, classes="", table_id=None, nowrap_columns=None) -> str:
    attrs = f' class="{classes}"' if classes else ""
    if table_id:
        attrs += f' data-table="{table_id}"'
    nowrap = set(nowrap_columns or [])
    head = "".join(f"<th>{h}</th>" for h in headers)

    def cell(index, value):
        cls = ' class="num"' if index in nowrap else ""
        return f"<td{cls}>{value}</td>"

    body = "".join(
        "<tr>" + "".join(cell(index, value) for index, value in enumerate(row)) + "</tr>"
        for row in rows
    )
    return f"<table{attrs}><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def markdown_to_html(text: str) -> str:
    try:
        renderer = mistune.create_markdown(plugins=["table", "strikethrough"])
        return renderer(text)
    except Exception:
        return mistune.html(text)


def fig_base64(fig) -> str:
    buffer = io.BytesIO()
    fig.savefig(buffer, format="png", dpi=190, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return base64.b64encode(buffer.getvalue()).decode("ascii")


def image(fig, caption: str) -> str:
    encoded = fig_base64(fig)
    return (
        f'<figure class="chart"><img src="data:image/png;base64,{encoded}" alt="{esc(caption)}">'
        f"<figcaption>{esc(caption)}</figcaption></figure>"
    )


# ---------------------------------------------------------------------------
# data
# ---------------------------------------------------------------------------
AGG = {path.stem: pd.read_csv(path) for path in sorted(DATA.glob("*.csv"))}
ANSWERS = pd.read_csv(REPORTS / "answer_table.csv")
SUBMISSION = (REPORTS / "submission_summary.md").read_text(encoding="utf-8")
THREE_LINE = SUBMISSION.split("## Three-line project description (for submission)")[1].strip()
M7_TEXT = SUBMISSION.split("## M7 - AI Judgment and Validation")[1].split("## Known limitations")[0]
M7_HTML = markdown_to_html("## M7 - AI Judgment and Validation" + M7_TEXT)
MEMO = (REPORTS / "cfo_decision_memo.md").read_text(encoding="utf-8")
MEMO_HTML = markdown_to_html(MEMO)
FORECAST_REPORT = (REPORTS / "forecast_report.md").read_text(encoding="utf-8")


def answer(question: str, group: str | None = None, metric: str | None = None) -> float:
    rows = ANSWERS[ANSWERS["question_id"] == question]
    if group is not None:
        rows = rows[rows["group"].astype(str) == group]
    if metric is not None:
        rows = rows[rows["metric"].astype(str) == metric]
    return float(rows["value"].iloc[0])


# ---------------------------------------------------------------------------
# charts
# ---------------------------------------------------------------------------
def chart_night_day_cm() -> str:
    frame = AGG["ue_night_day"]
    fig, ax = plt.subplots(figsize=(7.2, 2.7))
    colors = [TEAL if str(p).lower() == "night" else "#334155" for p in frame["period"]]
    bars = ax.bar(frame["period"].str.title(), frame["cm_per_order"], color=colors, width=0.5)
    for bar, value in zip(bars, frame["cm_per_order"]):
        if value >= 0:
            ax.text(bar.get_x() + bar.get_width() / 2, value + 3, f"{value:,.2f}", ha="center", va="bottom", fontsize=9, fontweight="bold", color=NAVY)
        else:
            ax.text(bar.get_x() + bar.get_width() / 2, value / 2, f"{value:,.2f}", ha="center", va="center", fontsize=9, fontweight="bold", color="white")
    ax.axhline(0, color="#94A3B8", linewidth=1)
    values = frame["cm_per_order"].tolist()
    ax.set_ylim(min(min(values) - 10, -30), max(values) + 18)
    ax.set_ylabel("CM per order (INR)")
    ax.set_title("Contribution margin per order: night vs day", loc="left", fontweight="bold")
    return image(fig, "Night orders carry a negative contribution margin while day orders are strongly positive.")


def chart_city_night_cm() -> str:
    rows = ANSWERS[(ANSWERS["question_id"] == "Q7")].sort_values("value")
    fig, ax = plt.subplots(figsize=(7.2, 2.8))
    colors = [CORAL if v < 0 else TEAL for v in rows["value"]]
    bars = ax.barh(rows["group"], rows["value"], color=colors)
    for bar, value in zip(bars, rows["value"]):
        if value < 0:
            ax.text(value / 2, bar.get_y() + bar.get_height() / 2, f"{value:,.2f}", va="center", ha="center", fontsize=9, fontweight="bold", color="white")
        else:
            ax.text(value + 1, bar.get_y() + bar.get_height() / 2, f"{value:,.2f}", va="center", ha="left", fontsize=9, fontweight="bold", color=NAVY)
    ax.axvline(0, color="#94A3B8", linewidth=1)
    ax.set_xlim(min(rows["value"]) - 8, 5)
    ax.set_xlabel("Night CM per order (INR)")
    ax.set_title("Night contribution margin per order by city", loc="left", fontweight="bold")
    return image(fig, "Hyderabad and Gurugram carry the most negative night margin per order.")


def chart_experiment_weekly() -> str:
    frame = AGG["experiment_weekly"]
    fig, ax = plt.subplots(figsize=(7.2, 2.9))
    ax.plot(frame["week_start"], frame["control"], marker="o", color="#64748B", linewidth=2, label="Control")
    ax.plot(frame["week_start"], frame["free_delivery"], marker="o", color=TEAL, linewidth=2, label="Free delivery")
    ax.fill_between(frame["week_start"], frame["control"], frame["free_delivery"], color=TEAL, alpha=0.10)
    ax.set_ylabel("Night orders per assigned user")
    ax.set_xticks(range(len(frame)))
    ax.set_xticklabels([pd.Timestamp(v).strftime("%d %b") for v in frame["week_start"]], fontsize=8.5)
    ax.legend(frameon=False, ncol=2)
    ax.set_title("Weekly night orders per assigned user", loc="left", fontweight="bold")
    return image(fig, "The free-delivery advantage narrows to almost zero by the final week.")


def chart_forecast() -> str:
    frame = AGG["forecast"]
    history = frame[frame["record_type"] == "history"]
    future = frame[frame["record_type"] == "forecast"]
    fig, ax = plt.subplots(figsize=(7.2, 2.9))
    ax.plot(history["week_start"], history["actual_orders"], marker="o", color="#64748B", linewidth=2, label="Actual")
    ax.plot(future["week_start"], future["point_forecast"], marker="o", color=TEAL, linestyle="--", linewidth=2, label="Forecast")
    ax.fill_between(future["week_start"], future["lower_95"], future["upper_95"], color=TEAL, alpha=0.15, label="95% interval")
    ax.set_ylabel("Night orders per week")
    combined = pd.concat([history["week_start"], future["week_start"]], ignore_index=True)
    ax.set_xticks(range(len(combined)))
    ax.set_xticklabels([pd.Timestamp(v).strftime("%d %b") for v in combined], fontsize=8.5)
    ax.legend(frameon=False, ncol=3)
    ax.set_title("Four-week night demand forecast", loc="left", fontweight="bold")
    return image(fig, "The naive baseline is flat at 3,538 orders/week; the interval widens with the horizon.")


def chart_quality_funnel() -> str:
    labels = ["Raw rows", "After dedupe", "Business records"]
    values = [340249, 336547, 335647]
    fig, ax = plt.subplots(figsize=(7.2, 2.3))
    bars = ax.barh(labels[::-1], values[::-1], color=["#334155", BLUE, TEAL])
    for bar, value in zip(bars, values[::-1]):
        ax.text(value + 3000, bar.get_y() + bar.get_height() / 2, f"{value:,}", va="center", fontsize=9, fontweight="bold")
    ax.set_xlim(0, 380000)
    ax.set_xlabel("Rows")
    ax.set_title("Cleaning funnel", loc="left", fontweight="bold")
    return image(fig, "3,702 duplicate extras were removed before test orders were excluded from business metrics.")


# ---------------------------------------------------------------------------
# HTML sections
# ---------------------------------------------------------------------------
ANSWER_QUESTIONS = {
    "Q1": "How many delivered orders are there after cleaning (all 16 weeks)?",
    "Q2": "What is the net GMV (GMV minus refunds) by city since launch? Rank the cities.",
    "Q3": "What share of orders since launch are night orders (%)?",
    "Q4": "What is the average order value (GMV) of night orders and of day orders since launch?",
    "Q5": "What is the on-time % (delivered within the promised minutes) for night and for day orders since launch?",
    "Q6": "What is the contribution margin per order for night and for day orders since launch (net revenue after discounts, minus rider cost, packaging and night store cost, including store-nights with no orders)?",
    "Q7": "Which city has the most negative contribution margin per night order?",
    "Q8": "What is the night repeat rate: of customers with at least one night order since launch, what % placed 2 or more?",
    "Q9": "What is the refund rate (refunded GMV as % of GMV) for night and for day orders since launch?",
    "Q10": "How many duplicate order rows did you remove?",
    "Q11": "How many raw rows have timestamps stamped in UTC?",
    "Q12": "Experiment: how many night orders per assigned user did the free-delivery group and the control group place since launch, and what is the % lift?",
}


def question_value(metric: str, unit: str, value) -> str:
    if pd.isna(value):
        return ""
    if metric in {"delivered_orders", "duplicate_extra_rows_removed", "raw_utc_timestamp_rows"} or unit in {"orders", "rows"}:
        return f"{int(value):,}"
    if unit in {"INR", "INR/order", "INR/user"}:
        return f"{value:,.2f}"
    return f"{value:,.6f}"


def question_component(value) -> str:
    if pd.isna(value):
        return ""
    if float(value).is_integer():
        return f"{int(value):,}"
    return f"{value:,.2f}"


def question_blocks() -> str:
    parts = []
    for qid in [f"Q{i}" for i in range(1, 13)]:
        rows = ANSWERS[ANSWERS["question_id"] == qid]
        body_rows = []
        for _, row in rows.iterrows():
            body_rows.append(
                [
                    esc(row["metric"]),
                    esc(row["group"]),
                    esc(question_value(str(row["metric"]), str(row["unit"]), row["value"])),
                    esc(row["unit"]),
                    esc(question_component(row["numerator"])),
                    esc(question_component(row["denominator"])),
                    esc("" if pd.isna(row["rank"]) else int(row["rank"])),
                ]
            )
        parts.append(
            f'<div class="question-block" data-question="{qid}">'
            f'<h3>{qid}. {esc(ANSWER_QUESTIONS[qid])}</h3>'
            + table(
                ["Metric", "Group", "Value", "Unit", "Numerator", "Denominator", "Rank"],
                body_rows,
                "compact",
                nowrap_columns=[2, 4, 5, 6],
            )
            + "</div>"
        )
    return "".join(parts)


def build_html() -> str:
    night = AGG["ue_night_day"].set_index("period")
    city = AGG["ue_city"].copy()
    metrics = AGG["experiment_metrics"]
    balance = AGG["experiment_balance"]
    frequency = AGG["experiment_frequency"]
    tests = AGG["experiment_tests"].set_index("test")
    weekly = AGG["experiment_weekly"]
    forecast = AGG["forecast"]
    simulator = AGG["simulator_defaults"].iloc[0]

    kpi_cards = f"""
    <div class="kpi-grid">
      <div class="kpi"><div class="kpi-label">Delivered orders</div><div class="kpi-value">316,981</div><div class="kpi-help">16 weeks, cleaned</div></div>
      <div class="kpi"><div class="kpi-label">Night order share</div><div class="kpi-value">16.89%</div><div class="kpi-help">29,343 of 173,726</div></div>
      <div class="kpi"><div class="kpi-label">Night CM / order</div><div class="kpi-value negative">INR -22.78</div><div class="kpi-help">Day: INR +97.17</div></div>
      <div class="kpi"><div class="kpi-label">Night repeat rate</div><div class="kpi-value">85.72%</div><div class="kpi-help">7,687 of 8,968</div></div>
      <div class="kpi"><div class="kpi-label">Experiment orders / user</div><div class="kpi-value positive">+14.85%</div><div class="kpi-help">Free delivery vs control</div></div>
    </div>
    """

    # ---- section 1
    section1 = f"""
    <h2 class="section-title" id="s1">1. Executive summary</h2>
    <p>Zippto launched night delivery in week 9 (28 September 2026) across Bengaluru, Mumbai, Gurugram and Hyderabad. Management needs to know whether night operations are commercially viable, whether free night delivery should continue, which city needs attention first, and what should be measured before expanding. This report answers those questions from the verified cleaning, business-analysis and experiment outputs.</p>
    {kpi_cards}
    <h3>Main findings</h3>
    <ul>
      <li><b>Night delivery is operationally stronger but economically weaker.</b> Night on-time is 80.31% versus 66.58% by day, but night AOV is lower (INR 475.08 vs 575.30) and night contribution margin is negative: INR -668,313 (-22.78/order) versus INR +14,030,314 (+97.17/order) by day.</li>
      <li><b>The fixed store pool is the swing factor.</b> Before the INR 2,097,600 night store cost, night orders contribute INR +48.71/order. Break-even is about 43,063 night orders versus 29,343 actual; even at the control group's INR 25 night fee it is about 33,760.</li>
      <li><b>Free delivery is not a durable growth lever.</b> It raised night orders per assigned user by 14.85% (p=1.66e-10) and repeat rate by 4.85 percentage points (+5.83% relative) (p=5.15e-11), but conversion (+1.67%, p=0.377) and AOV (+0.21%, p=0.707) did not move, contribution margin per assigned user fell INR 19.30 (p=4.08e-175), and weekly lift decayed from +36.57% to -0.03%.</li>
      <li><b>City priority is Hyderabad, then Gurugram.</b> Night CM/order is -53.96 and -52.41 there versus -10.43 in Mumbai and -2.68 in Bengaluru. The same INR 524,400 store pool is spread over fewer night orders in Hyderabad and Gurugram.</li>
      <li><b>Refunds are a separate risk.</b> Night refund rate is 2.72% versus 1.81% by day. At the 22% goods-margin rate, refunds would lower night CM by a further INR 83,380 to INR -751,693 (-25.62/order) - a sensitivity, not the official result.</li>
    </ul>
    <div class="callout"><b>Final recommendation:</b> continue night operations for four weeks at current scale, do not expand yet, stop blanket free night delivery, prioritise Hyderabad and Gurugram fixed-cost density, and require four consecutive weeks of non-negative night CM/order (or break-even volume) before expansion.</div>
    """

    # ---- section 2
    issue_rows = [
        ["Mixed timestamp formats", "238,025 app rows were naive IST; 102,224 legacy_pos rows ended in Z (UTC).", "Convert legacy_pos UTC to Asia/Kolkata; keep app rows as IST."],
        ["Cross-source duplicates", "3,702 extra order rows: 1,133 exact, 1,022 city-only, 775 cross-source timestamp, 772 cross-source + city. 1,547 order IDs appeared in both systems.", "Normalise timestamp and city, then dedupe on order_id."],
        ["City spelling variants", "13 raw spellings for 4 cities (e.g. BLR, Bangalore, Bombay, Gurgaon, Hyd, trailing spaces).", "Map to Bengaluru, Mumbai, Gurugram, Hyderabad."],
        ["Test orders", "917 raw test rows with GMV 1.00; 900 unique orders after dedupe.", "Exclude from all business metrics."],
        ["Refunds as separate rows", "10,128 raw refund rows ending in -R; 10,005 unique after dedupe; all linked to a delivered base order, timestamp exactly +6h, 20-100% of original GMV.", "Keep in refunds_clean; attribute to original order timestamp/date; net only in net GMV and refund rate."],
        ["Missing delivered minutes", "18,921 missing values, exactly all refunded and cancelled rows.", "No imputation; delivered rows are complete."],
        ["Discount anomalies", "Discount > GMV occurred only on refund rows (negative GMV) and test orders.", "No correction needed for delivered non-test orders."],
        ["Hours 04-05", "No delivered orders; only refund rows occupy those hours.", "Document; do not fabricate orders."],
        ["Store allocation rounding", "Allocated CSV total 2,097,599.999157 vs pool 2,097,600 (INR 0.000843).", "Document rounding; totals reconcile within INR 0.01."],
    ]
    section2 = f"""
    <h2 class="section-title" id="s2">2. Data quality and cleaning</h2>
    <p>The raw order file has 340,249 rows and 15 columns from two source systems. After normalisation and dedupe there are 336,547 unique order IDs; after test exclusion the business files contain 335,647 records (316,981 delivered, 10,005 refunds, 8,661 cancelled).</p>
    <h3>Planted issues and cleaning decisions</h3>
    {table(["Issue", "Evidence", "Decision"], issue_rows, "compact")}
    <h3>Duplicate removal and timezone normalisation</h3>
    <p>All 3,702 duplicate groups collapsed to one identical business record after converting timestamps to IST and mapping city aliases. The duplicate breakdown is 1,133 exact duplicates, 1,022 city-spelling-only, 775 cross-source timestamp and 772 cross-source-plus-city. No duplicate group had conflicting GMV, status, customer or fee values.</p>
    <p>The legacy system wrote 102,224 rows in UTC with a trailing Z; the app wrote 238,025 rows in IST. After conversion the IST range is 2026-08-03 06:00:31 to 2026-11-23 05:03:47. Cross-source duplicate pairs were checked to agree on the same instant after conversion.</p>
    {chart_quality_funnel()}
    <h3>Validation results</h3>
    <ul>
      <li>Phase 1 data-quality validations: <b>73/73 passed</b>.</li>
      <li>Phase 2 business SQL-vs-Python: <b>16/16 agreed</b>; experiment SQL-vs-Python: <b>7/7 agreed</b>.</li>
      <li>Public aggregate release: <b>24 public-release tests</b> passed, covering 12 answers, SQL presence, aggregate loading, simulator arithmetic, forecast intervals and all nine dashboard pages.</li>
      <li>Raw input hashes and output hashes were unchanged after the analysis; the public release contains no customer-level data.</li>
    </ul>
    """

    # ---- section 3
    night_day = AGG["ue_night_day"].set_index("period")
    revenue_rows = [
        ["Orders", fmt_int(night_day.loc["day", "orders"]), fmt_int(night_day.loc["night", "orders"])],
        ["GMV (INR)", fmt_num(night_day.loc["day", "gmv"], 2), fmt_num(night_day.loc["night", "gmv"], 2)],
        ["Discount (INR)", fmt_num(night_day.loc["day", "discount"], 2), fmt_num(night_day.loc["night", "discount"], 2)],
        ["Net goods revenue (INR)", fmt_num(night_day.loc["day", "net_goods_revenue"], 2), fmt_num(night_day.loc["night", "net_goods_revenue"], 2)],
        ["Delivery fee (INR)", fmt_num(night_day.loc["day", "delivery_fee"], 2), fmt_num(night_day.loc["night", "delivery_fee"], 2)],
    ]
    cost_rows = [
        ["Rider cost (INR)", fmt_num(night_day.loc["day", "rider_cost"], 2), fmt_num(night_day.loc["night", "rider_cost"], 2)],
        ["Packaging (INR)", fmt_num(night_day.loc["day", "packaging_cost"], 2), fmt_num(night_day.loc["night", "packaging_cost"], 2)],
        ["Night store cost (INR)", fmt_num(night_day.loc["day", "night_store_cost"], 2), fmt_num(night_day.loc["night", "night_store_cost"], 2)],
        ["Contribution margin (INR)", fmt_num(night_day.loc["day", "contribution_margin"], 2), fmt_num(night_day.loc["night", "contribution_margin"], 2)],
        ["CM per order (INR)", fmt_num(night_day.loc["day", "cm_per_order"], 2), fmt_num(night_day.loc["night", "cm_per_order"], 2)],
    ]
    city_scale_rows = []
    city_margin_rows = []
    for _, row in AGG["ue_city"].sort_values("cm_per_order").iterrows():
        city_scale_rows.append(
            [row["city"], fmt_int(row["orders"]), fmt_num(row["gmv"], 2), fmt_num(row["delivery_fee"], 2)]
        )
        city_margin_rows.append(
            [
                row["city"],
                fmt_num(row["rider_cost"], 2),
                fmt_num(row["packaging_cost"], 2),
                fmt_num(row["night_store_cost"], 2),
                fmt_num(row["contribution_margin"], 2),
                fmt_num(row["cm_per_order"], 2),
            ]
        )
    city_night_rows = [
        [row["group"], fmt_num(row["value"], 2), fmt_num(row["denominator"], 0)]
        for _, row in ANSWERS[ANSWERS["question_id"] == "Q7"].iterrows()
    ]
    section3 = f"""
    <h2 class="section-title" id="s3">3. Unit economics</h2>
    <div class="formula">Net goods revenue = 22% x (GMV - discount)<br>
    Net revenue = net goods revenue + delivery fee<br>
    Contribution margin = net revenue - rider cost - INR 7 packaging - allocated night store cost</div>
    <p>The 22% margin and INR 7 packaging come from <code>cost_sheet.json</code>. Rider cost comes from the IST hour grid: INR 58 at hours 00-03, INR 42 at 04-05 and 22-23, INR 34 otherwise. Night store cost is INR 2,300 per night-enabled store per night: 16 stores x 57 nights = <b>912 store-nights</b> and <b>INR 2,097,600</b>, including 16 empty nights.</p>
    <h3>Complete contribution-margin calculation, since launch (INR)</h3>
    <h4>Revenue and order volume</h4>
    {table(["Component", "Day", "Night"], revenue_rows, "compact", nowrap_columns=[1, 2])}
    <h4>Costs and margin</h4>
    {table(["Component", "Day", "Night"], cost_rows, "compact", nowrap_columns=[1, 2])}
    {chart_night_day_cm()}
    <h3>City-level profitability (full 16 weeks, delivered orders)</h3>
    <h4>Scale, GMV and delivery fees</h4>
    {table(["City", "Orders", "GMV", "Delivery fee"], city_scale_rows, "compact", nowrap_columns=[1, 2, 3])}
    <h4>Costs and margin</h4>
    {table(["City", "Rider", "Packaging", "Night store", "CM", "CM/order"], city_margin_rows, "compact", nowrap_columns=[1, 2, 3, 4, 5])}
    <h3>Night margin per order by city (since launch)</h3>
    {table(["City", "Night CM/order", "Night orders"], city_night_rows, "compact")}
    {chart_city_night_cm()}
    <h3>Break-even and refund sensitivity</h3>
    {table(["Scenario", "Per-order contribution before fixed cost", "Break-even night orders"], [["Observed blended fee (INR 11.58)", "48.71", "43,063"], ["Free delivery (fee 0)", "37.13", "56,491"], ["Control night fee (INR 25)", "62.13", "33,760"]], "compact")}
    <p>A INR 100,000 reduction in the store pool lowers break-even by about 2,053 orders. Each 1,000 additional night orders at the observed contribution adds about INR 48,710 before fixed costs.</p>
    {table(["Treatment", "Night CM", "Night CM/order", "Day CM", "Day CM/order"], [["Official (refunds excluded)", "-668,313.43", "-22.78", "14,030,313.76", "97.17"], ["Refund at 22% goods-margin rate", "-751,693.05", "-25.62", "13,699,481.55", "94.88"], ["Full refund reversal (upper bound)", "-1,047,311.71", "-35.69", "12,526,531.01", "86.76"]], "compact")}
    <div class="callout warn"><b>Assumption note:</b> the store pool is an allocated fixed cost, not observed rent. If cancelled night orders shared it, the average allocation would be INR 66.70 rather than INR 71.48 per delivered night order. Refunds are excluded from Q6 margin by the approved definition; the table above is a sensitivity only.</div>
    """

    # ---- section 4
    section4 = f"""
    <h2 class="section-title" id="s4">4. All 12 business questions</h2>
    <p>These are the verified Phase 2 answers. Values, units, numerators, denominators and ranks are preserved from <code>answer_table.csv</code>; nothing is recalculated in this public report.</p>
    {question_blocks()}
    """

    # ---- section 5
    metric_primary_rows = []
    metric_effect_rows = []
    for _, row in metrics.iterrows():
        metric_primary_rows.append(
            [
                esc(row["metric"]),
                esc(row["unit"]),
                fmt_num(row["control"], 4),
                fmt_num(row["free_delivery"], 4),
                fmt_num(row["difference"], 4),
                f"{row['p_value']:.3g}" if not pd.isna(row["p_value"]) else "n/a",
            ]
        )
        metric_effect_rows.append(
            [
                esc(row["metric"]),
                "n/a" if pd.isna(row["lift_pct"]) else f"{row['lift_pct']:+.2f}%",
                f"[{row['lift_ci_low']:+.2f}%, {row['lift_ci_high']:+.2f}%]" if not pd.isna(row["lift_ci_low"]) else "n/a",
                f"[{row['diff_ci_low']:+.4f}, {row['diff_ci_high']:+.4f}]",
            ]
        )
    balance_rows = [
        [row["metric"], fmt_num(row["control"], 4), fmt_num(row["free_delivery"], 4), fmt_num(row["difference"], 4), fmt_num(row["smd"], 4), f"{row['p_value']:.3g}" if not pd.isna(row["p_value"]) else "n/a"]
        for _, row in balance.iterrows()
    ]
    freq_rows = [
        [row["experiment_group"], fmt_int(row["users_0"]), fmt_int(row["users_1"]), fmt_int(row["users_2"]), fmt_int(row["users_3plus"]), fmt_num(row["mean_per_assigned_user"], 4), fmt_num(row["mean_per_night_customer"], 4)]
        for _, row in frequency.iterrows()
    ]
    section5 = f"""
    <h2 class="section-title" id="s5">5. Experiment analysis</h2>
    <h3>Hypothesis and design</h3>
    <p><b>Hypothesis:</b> free night delivery increases night order frequency and repeat behaviour without reducing contribution margin per assigned user.</p>
    <p>The experiment was assigned at customer level on 2026-09-28: <b>42,000 assigned users</b> (free delivery 21,098; control 20,902). Every denominator is a count of assigned users, not orders. The analysis is intent-to-treat over post-launch delivered night orders.</p>
    <h3>Randomisation balance</h3>
    <p>City distribution chi-square: chi2 = {fmt_num(tests.loc['city_distribution_chi_square','statistic'], 4)}, p = {fmt_num(tests.loc['city_distribution_chi_square','p_value'], 6)}. All pre-launch standardised mean differences are below 0.04 in absolute value.</p>
    {table(["Metric", "Control", "Free delivery", "Difference", "SMD", "p-value"], balance_rows, "compact", nowrap_columns=[1, 2, 3, 4, 5])}
    <h3>Treatment and control results</h3>
    {table(["Metric", "Unit", "Control", "Free delivery", "Difference", "p-value"], metric_primary_rows, "compact", nowrap_columns=[2, 3, 4, 5])}
    <h3>Effect size and uncertainty</h3>
    {table(["Metric", "Lift", "95% CI lift", "95% CI difference"], metric_effect_rows, "compact", nowrap_columns=[1, 2, 3])}
    <h3>Customer frequency</h3>
    {table(["Group", "0 orders", "1", "2", "3+", "Mean / assigned user", "Mean / night customer"], freq_rows, "compact", nowrap_columns=[1, 2, 3, 4, 5, 6])}
    <h3>Week-by-week novelty</h3>
    {chart_experiment_weekly()}
    {table(["Week", "Control", "Free delivery", "Lift %"], [[row.week_start, fmt_num(row.control, 4), fmt_num(row.free_delivery, 4), f"{row.lift_pct:+.2f}"] for _, row in weekly.iterrows()], "compact", nowrap_columns=[1, 2, 3])}
    <h3>Statistical methods, significance and uncertainty</h3>
    <p>Two-sided two-proportion z-tests were used for conversion and repeat rate; Welch t-tests for per-user means; and customer-cluster bootstrap intervals (2,000 replicates, seed 42) in the Phase 2 report. The dashboard shows analytic intervals for responsiveness. The effect on nightly order frequency is statistically significant, as are the repeat-rate gain and the margin decline. Conversion and AOV are not statistically significant. P-values are exploratory and uncorrected for multiple testing; the AOV p-value is order-level and does not account for customer clustering.</p>
    <div class="callout"><b>Business interpretation:</b> free delivery increased how often existing night customers ordered, not how many users tried night delivery. It also waived fee revenue, so contribution margin per assigned user fell. The weekly lift decay is consistent with novelty; continuing the blanket policy is not supported by the evidence.</div>
    """

    # ---- section 6
    dashboard_rows = [
        ["Executive Overview", "Headline KPIs, night/day scorecard, city net GMV and computed insights."],
        ["Business Questions", "All 12 verified answers with units, denominators and SQL expanders."],
        ["Unit Economics", "Night/day waterfall, full calculation table, hour and city margin, city-hour heatmap."],
        ["City Performance", "City orders, GMV, AOV, CM/order, night orders, night share and net GMV rank."],
        ["Experiment Analysis", "Group-level metrics, 95% intervals, p-values, balance, frequency and weekly novelty."],
        ["Forecast", "Four-week night demand with residual-based 80% and 95% planning intervals."],
        ["Simulator", "User-adjustable night volume, net AOV, margin, fee, rider, packaging and fixed cost; break-even and tornado sensitivity."],
    ]
    section6 = f"""
    <h2 class="section-title" id="s6">6. Dashboard</h2>
    <p>The public dashboard is a nine-page Streamlit application built only on aggregate data. It reads 11 small aggregate tables plus the answer table and SQL text. It does not include customer identifiers or individual records.</p>
    {table(["Page", "Purpose"], dashboard_rows, "compact")}
    <div class="callout warn"><b>Public-version disclosure:</b> the dashboard uses aggregate data only. It does not support city/week/hour/experiment-group filters, customer-level drill-downs, or recomputation on arbitrary selections. Those require the private customer-level dataset, which is intentionally withheld. The simulator's assumptions are user inputs and are displayed separately from observed history.</div>
    """

    # ---- section 7
    section7 = f"""
    <h2 class="section-title memo-title" id="s7">7. CFO decision memo</h2>
    <div class="memo">{MEMO_HTML}</div>
    """

    # ---- section 8
    section8 = f"""
    <h2 class="section-title" id="s8">8. AI judgment (M7)</h2>
    {M7_HTML}
    """

    # ---- section 9
    forecast_table_rows = [
        [
            row.week_start,
            fmt_num(row.point_forecast, 1),
            f"[{row.lower_80:,.1f}, {row.upper_80:,.1f}]",
            f"[{row.lower_95:,.1f}, {row.upper_95:,.1f}]",
        ]
        for _, row in forecast[forecast["record_type"] == "forecast"].iterrows()
    ]
    section9 = f"""
    <h2 class="section-title" id="s9">9. Bonus analysis: forecast and simulator</h2>
    <h3>Four-week night demand forecast</h3>
    <p>Weekly delivered night orders since launch (8 complete weeks) were modelled with a damped Holt linear-trend candidate against a naive last-value baseline, using a chronological two-week holdout. The candidate's test MAE was 124.13 versus 84.50 for the baseline, so the baseline was selected. The forecast is <b>3,538 night orders per week</b>; the week-4 95% planning range is <b>3,089-3,987</b>. Intervals are residual-based and do not include model-selection uncertainty. This is a planning estimate, not a guarantee.</p>
    {chart_forecast()}
    {table(["Week starting", "Point forecast", "80% interval", "95% interval"], forecast_table_rows, "compact")}
    <h3>Simulator insight</h3>
    <p>The simulator starts from verified night aggregates: <b>{fmt_int(simulator['volume'])} orders</b>, net AOV <b>{fmt_inr(simulator['net_aov'])}</b>, gross margin <b>{fmt_num(simulator['gross_margin_pct'], 1)}%</b>, delivery fee <b>{fmt_inr(simulator['delivery_fee'])}</b>, rider <b>{fmt_inr(simulator['rider_cost'])}</b>, packaging <b>{fmt_inr(simulator['packaging_cost'])}</b> and fixed store cost <b>{fmt_inr(simulator['fixed_cost'])}</b>. At those inputs the observed contribution margin is <b>{fmt_inr(simulator['observed_cm'])}</b> ({fmt_inr(simulator['observed_cm_per_order'])}/order) and break-even is about <b>43,063 orders</b>. A INR 100,000 fixed-cost reduction lowers break-even by about 2,053 orders; each extra 1,000 orders adds about INR 48,710 before fixed costs.</p>
    """

    toc_items = [
        ("s1", "1. Executive summary"),
        ("s2", "2. Data quality and cleaning"),
        ("s3", "3. Unit economics"),
        ("s4", "4. All 12 business questions"),
        ("s5", "5. Experiment analysis"),
        ("s6", "6. Dashboard"),
        ("s7", "7. CFO decision memo"),
        ("s8", "8. AI judgment (M7)"),
        ("s9", "9. Bonus analysis: forecast and simulator"),
    ]
    toc = "".join(f'<li><a href="#{anchor}">{esc(label)}</a></li>' for anchor, label in toc_items)

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Zippto Night Owl Analytics - Assessment Report</title>
<style>
  @page {{ size: A4; }}
  * {{ box-sizing: border-box; }}
  body {{ font-family: 'Segoe UI', Arial, sans-serif; font-size: 9.7pt; line-height: 1.38; color: #1F2937; margin: 0; }}
  h1, h2, h3, h4 {{ color: {NAVY}; }}
  h2.section-title {{ font-size: 19pt; border-bottom: 2px solid {TEAL}; padding-bottom: 4pt; margin: 0 0 10pt 0; page-break-before: always; }}
  h3 {{ font-size: 12pt; margin: 13pt 0 5pt 0; }}
  p {{ margin: 0 0 6pt 0; }}
  ul {{ margin: 0 0 7pt 15pt; padding: 0; }}
  li {{ margin-bottom: 3pt; }}
  code {{ background: #F1F5F9; padding: 1px 3px; border-radius: 3px; font-size: 8.5pt; }}
  .cover {{ height: 245mm; display: flex; flex-direction: column; justify-content: center; page-break-after: always; }}
  .cover-eyebrow {{ color: {TEAL}; font-size: 10pt; letter-spacing: .18em; text-transform: uppercase; font-weight: 700; }}
  .cover-title {{ font-size: 34pt; line-height: 1.05; color: {NAVY}; font-weight: 850; margin: 8pt 0 4pt 0; }}
  .cover-sub {{ font-size: 17pt; color: #334155; font-weight: 400; }}
  .cover-date {{ color: {SLATE}; margin-top: 14pt; font-size: 10pt; }}
  .cover-badge {{ display: inline-block; margin-top: 12pt; background: #E6FFFB; color: #115E59; border: 1px solid #99F6E4; padding: 4pt 9pt; border-radius: 999px; font-size: 8.5pt; font-weight: 700; }}
  .cover-desc {{ margin-top: 28pt; border-left: 3px solid {TEAL}; padding-left: 10pt; color: #334155; font-size: 9.6pt; max-width: 150mm; }}
  .cover-desc p {{ margin: 0 0 5pt 0; }}
  .cover-clarify {{ margin-top: 10pt; color: {SLATE}; font-size: 8.6pt; max-width: 150mm; }}
  .toc-page {{ page-break-after: always; }}
  .toc-title {{ font-size: 20pt; color: {NAVY}; margin: 0 0 12pt 0; }}
  ul.toc {{ font-size: 11pt; line-height: 1.9; margin-left: 0; padding-left: 16pt; }}
  ul.toc li {{ margin-bottom: 2pt; }}
  ul.toc a {{ color: #1F2937; text-decoration: none; }}
  .kpi-grid {{ display: grid; grid-template-columns: repeat(5, 1fr); gap: 7pt; margin: 10pt 0 12pt 0; }}
  .kpi {{ background: #F8FAFC; border: 1px solid #E2E8F0; border-top: 3px solid {TEAL}; border-radius: 5pt; padding: 7pt; }}
  .kpi-label {{ color: {SLATE}; font-size: 7.3pt; text-transform: uppercase; letter-spacing: .05em; font-weight: 700; }}
  .kpi-value {{ font-size: 14.5pt; font-weight: 800; color: {NAVY}; margin-top: 2pt; }}
  .kpi-value.negative {{ color: {CORAL}; }}
  .kpi-value.positive {{ color: {TEAL}; }}
  .kpi-help {{ color: {SLATE}; font-size: 7.2pt; margin-top: 2pt; }}
  .callout {{ border-left: 3px solid {TEAL}; background: #F0FDFA; padding: 7pt 9pt; margin: 8pt 0; border-radius: 0 4pt 4pt 0; font-size: 9.1pt; }}
  .callout.warn {{ border-left-color: {AMBER}; background: #FFFBEB; }}
  .formula {{ background: #F8FAFC; border: 1px solid #E2E8F0; padding: 8pt 10pt; border-radius: 5pt; font-family: Consolas, monospace; font-size: 8.8pt; margin: 6pt 0 10pt 0; }}
  table {{ width: 100%; border-collapse: collapse; margin: 6pt 0 10pt 0; font-size: 8.4pt; page-break-inside: avoid; }}
  th {{ background: {NAVY}; color: white; text-align: left; padding: 4pt 5pt; font-weight: 650; }}
  td {{ border-bottom: 1px solid #E2E8F0; padding: 3.2pt 5pt; vertical-align: top; }}
  tr:nth-child(even) td {{ background: #F8FAFC; }}
  table.compact {{ font-size: 8.3pt; }}
  table.small {{ font-size: 8.0pt; }}
  table.small th, table.small td {{ padding: 2.6pt 3pt; }}
  td.num {{ white-space: nowrap; font-variant-numeric: tabular-nums; }}
  .question-block {{ page-break-inside: avoid; margin-bottom: 10pt; }}
  .question-block h3 {{ font-size: 10.5pt; margin: 8pt 0 4pt 0; }}
  .chart {{ margin: 8pt 0 12pt 0; page-break-inside: avoid; text-align: center; }}
  .chart img {{ max-width: 100%; }}
  .chart figcaption {{ color: {SLATE}; font-size: 8pt; margin-top: 3pt; }}
  .memo-title {{ page-break-before: always; }}
  .memo {{ font-size: 9.5pt; line-height: 1.25; page-break-after: always; }}
  .memo h1 {{ font-size: 15pt; margin: 0 0 4pt 0; }}
  .memo h2 {{ font-size: 10pt; margin: 6pt 0 2pt 0; color: {NAVY}; }}
  .memo p {{ margin: 0 0 3pt 0; }}
  .memo ul {{ margin: 0 0 4pt 13pt; }}
  .memo li {{ margin-bottom: 1pt; }}
  .memo table {{ font-size: 7.6pt; margin: 3pt 0 5pt 0; }}
  .memo th, .memo td {{ padding: 2pt 4pt; }}
  .memo-page-break {{ page-break-after: always; }}
</style>
</head>
<body>
  <div class="cover">
    <div class="cover-eyebrow">India AI Open - Round 2 - Data Analyst (Build)</div>
    <div class="cover-title">Zippto Night Owl Analytics</div>
    <div class="cover-sub">Final Assessment Report</div>
    <div class="cover-date">{REPORT_DATE}</div>
    <div><span class="cover-badge">Public aggregate release - no customer-level data</span></div>
    <div class="cover-desc">{markdown_to_html(THREE_LINE)}</div>
    <div class="cover-clarify">The full analytical dashboard has nine pages; the privacy-safe public aggregate release described in section 6 also has nine.</div>
  </div>
  <div class="toc-page">
    <h2 class="toc-title">Contents</h2>
    <ul class="toc">{toc}</ul>
  </div>
  <section>{section1}</section>
  <section>{section2}</section>
  <section>{section3}</section>
  <section>{section4}</section>
  <section>{section5}</section>
  <section>{section6}</section>
  <section>{section7}</section>
  <section>{section8}</section>
  <section>{section9}</section>
</body>
</html>"""


# ---------------------------------------------------------------------------
# Chrome DevTools print
# ---------------------------------------------------------------------------
FOOTER = """
<div style="width:100%; font-family:'Segoe UI',Arial,sans-serif; font-size:8px; color:#64748B; padding:0 16mm; display:flex; justify-content:space-between;">
  <span>Zippto Night Owl Analytics - Assessment Report - 22 December 2026</span>
  <span>Page <span class="pageNumber"></span> of <span class="totalPages"></span></span>
</div>
"""


def free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def chrome_print(html_path: Path, pdf_path: Path) -> dict:
    port = free_port()
    profile = TMP / f"chrome_profile_{port}"
    process = subprocess.Popen(
        [
            str(CHROME),
            "--headless=new",
            "--disable-gpu",
            "--no-first-run",
            "--no-default-browser-check",
            f"--user-data-dir={profile}",
            f"--remote-debugging-port={port}",
            "about:blank",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    ws = None
    try:
        endpoint = f"http://127.0.0.1:{port}/json/version"
        for _ in range(150):
            try:
                requests.get(endpoint, timeout=1)
                break
            except Exception:
                time.sleep(0.2)
        targets = requests.get(f"http://127.0.0.1:{port}/json/list", timeout=5).json()
        page_target = next(t for t in targets if t.get("type") == "page")
        ws = websocket.create_connection(page_target["webSocketDebuggerUrl"], timeout=60)
        counter = {"id": 0}

        def send(method, params=None):
            counter["id"] += 1
            message_id = counter["id"]
            ws.send(json.dumps({"id": message_id, "method": method, "params": params or {}}))
            while True:
                message = json.loads(ws.recv())
                if message.get("id") == message_id:
                    if "error" in message:
                        raise RuntimeError(f"{method}: {message['error']}")
                    return message.get("result", {})

        send("Page.enable")
        send("Runtime.enable")
        send("Page.navigate", {"url": html_path.as_uri()})
        for _ in range(100):
            state = send("Runtime.evaluate", {"expression": "document.readyState", "returnByValue": True})
            if state["result"].get("value") == "complete":
                break
            time.sleep(0.2)
        send("Emulation.setEmulatedMedia", {"media": "print"})
        diagnostics_expr = """
        (() => {
          const pageContentHeightPx = (297 - 20 - 22) * 96 / 25.4;
          const memo = document.querySelector('.memo');
          const memoHeight = memo ? memo.getBoundingClientRect().height : null;
          const wideElements = [...document.querySelectorAll('table, img, .kpi-grid')]
             .map((el, index) => ({index: index, tag: el.tagName, cls: el.className, width: Math.round(el.getBoundingClientRect().width), firstHeader: el.querySelector ? (el.querySelector('th')?.innerText || '') : ''}))
             .filter(el => el.width > document.documentElement.clientWidth + 1);
          const wide = wideElements.length;
          const images = [...document.images];
          const tooTall = [...document.querySelectorAll('table, img, .question-block')]
             .map(el => ({tag: el.tagName, cls: el.className, height: Math.round(el.getBoundingClientRect().height)}))
             .filter(el => el.height > pageContentHeightPx + 1);
          const emptyTables = [...document.querySelectorAll('table')]
             .filter(t => t.querySelectorAll('tbody tr').length === 0).length;
          const numericOverflow = [...document.querySelectorAll('td.num')]
             .filter(el => el.scrollWidth > el.clientWidth + 1)
             .map(el => ({text: el.innerText.slice(0, 40), scroll: el.scrollWidth, client: el.clientWidth}));
          const memoText = document.querySelector('.memo')?.innerText || '';
          return {
            memoHeightPx: memoHeight,
            pageContentHeightPx: pageContentHeightPx,
            memoFitsOnePage: memoHeight !== null && memoHeight <= pageContentHeightPx,
            memoHasDecisionAndRecommendation: memoText.includes('Decision required') && memoText.includes('Recommendation'),
            horizontallyOverflowing: wide,
            wideElements: wideElements,
            tooTall: tooTall,
            emptyTables: emptyTables,
            numericCellOverflow: numericOverflow,
            tocItems: document.querySelectorAll('ul.toc li').length,
            tables: document.querySelectorAll('table').length,
            charts: images.length,
            chartsLoaded: images.every(img => img.complete && img.naturalWidth > 0),
            questions: document.querySelectorAll('[data-question]').length,
            sections: document.querySelectorAll('h2.section-title').length,
            scrollWidth: document.documentElement.scrollWidth,
            clientWidth: document.documentElement.clientWidth
          };
        })()
        """
        diagnostics = send(
            "Runtime.evaluate", {"expression": diagnostics_expr, "returnByValue": True}
        )["result"]["value"]
        printed = send(
            "Page.printToPDF",
            {
                "printBackground": True,
                "displayHeaderFooter": True,
                "headerTemplate": "<div></div>",
                "footerTemplate": FOOTER,
                "paperWidth": 8.27,
                "paperHeight": 11.69,
                "marginTop": 0.79,
                "marginBottom": 0.87,
                "marginLeft": 0.63,
                "marginRight": 0.63,
                "preferCSSPageSize": False,
                "scale": 1.0,
            },
        )
        pdf_path.write_bytes(base64.b64decode(printed["data"]))
        return diagnostics
    finally:
        if ws is not None:
            try:
                ws.close()
            except Exception:
                pass
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
        shutil.rmtree(profile, ignore_errors=True)


def pdf_pages(pdf_path: Path) -> int:
    raw = pdf_path.read_bytes()
    counts = [int(m.group(1)) for m in re.finditer(rb"/Count\s+(\d+)", raw)]
    page_objects = len(re.findall(rb"/Type\s*/Page\b", raw))
    if counts and max(counts) != page_objects:
        print(f"WARNING: /Count={max(counts)} but page objects={page_objects}")
    return page_objects


def main() -> int:
    html_text = build_html()
    html_path = TMP / "Zippto_Night_Owl_Assessment_Report.html"
    html_path.write_text(html_text, encoding="utf-8")

    diagnostics = chrome_print(html_path, OUTPUT)
    print("LAYOUT DIAGNOSTICS:", json.dumps(diagnostics, indent=2))
    pages = pdf_pages(OUTPUT)
    raw = OUTPUT.read_bytes()
    valid = raw.startswith(b"%PDF-") and raw.rstrip().endswith(b"%%EOF") and pages > 0
    print(f"PDF: {OUTPUT}")
    print(f"pages: {pages}")
    print(f"size_bytes: {len(raw):,}")
    print(f"structurally_valid: {valid}")
    print(f"html_tables: {html_text.count('<table')}")
    print(f"html_questions: {html_text.count('data-question=')}")
    identifier_hits = re.findall(r"\bC\d{6}\b|\bO\d{7}(-R)?\b|\bR[A-Z]{3}\d{3}\b", html_text)
    print(f"identifier_hits: {identifier_hits if identifier_hits else 'none'}")
    checks = {
        "pdf_valid": valid,
        "memo_one_page": diagnostics["memoFitsOnePage"],
        "memo_content": diagnostics["memoHasDecisionAndRecommendation"],
        "no_horizontal_overflow": diagnostics["horizontallyOverflowing"] == 0,
        "no_too_tall_elements": not diagnostics["tooTall"],
        "no_empty_tables": diagnostics["emptyTables"] == 0,
        "no_numeric_cell_overflow": not diagnostics["numericCellOverflow"],
        "toc_complete": diagnostics["tocItems"] == 9,
        "charts_loaded": diagnostics["chartsLoaded"],
        "all_12_questions": diagnostics["questions"] == 12,
        "all_9_sections": diagnostics["sections"] == 9,
    }
    print("VALIDATION:", json.dumps(checks, indent=2))
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
