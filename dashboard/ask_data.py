
"""Deterministic Ask Data assistant using public aggregate tables only."""

def answer_question(data: dict, question: str) -> tuple[str, str]:
    """Return an answer and its source. Unsupported questions are not guessed."""
    q = question.lower().strip()
    tables = data["aggregates"]

    def table(name):
        return tables[name].copy()

    def money(value):
        return f"₹{value:,.2f}"

    # Overall day vs night economics
    if any(word in q for word in ["night margin", "night profitable", "night loss", "night delivery", "night operations"]):
        df = table("ue_night_day")
        row = df.loc[df["period"].str.lower() == "night"].iloc[0]
        return (
            f"Night operations recorded a contribution margin of "
            f"{money(row['contribution_margin'])}, or "
            f"{money(row['cm_per_order'])} per order across "
            f"{row['orders']:,.0f} orders. This is contribution-negative "
            f"under the costs included in the analysis.",
            "data_public/ue_night_day.csv"
        )

    if any(word in q for word in ["day margin", "day profitable", "day economics"]):
        df = table("ue_night_day")
        row = df.loc[df["period"].str.lower() == "day"].iloc[0]
        return (
            f"Day operations recorded a contribution margin of "
            f"{money(row['contribution_margin'])}, or "
            f"{money(row['cm_per_order'])} per order across "
            f"{row['orders']:,.0f} orders.",
            "data_public/ue_night_day.csv"
        )

    # City-level aggregate economics
    cities = table("ue_city")
    for _, row in cities.iterrows():
        city = str(row["city"]).strip()
        if city.lower() in q and any(w in q for w in ["city", "margin", "orders", "performance", "economics"]):
            return (
                f"{city}: {row['orders']:,.0f} orders, contribution margin "
                f"{money(row['contribution_margin'])}, and "
                f"{money(row['cm_per_order'])} contribution margin per order. "
                "These are city-level aggregate figures, not night-only figures.",
                "data_public/ue_city.csv"
            )

    # Delivery-fee experiment
    exp = table("experiment_metrics")
    if (
    any(w in q for w in ["orders per user", "order frequency", "orders lift"])
    or ("free" in q and "delivery" in q)
    or ("waived" in q and "fee" in q)
    or ("delivery fee" in q and "impact" in q)
):
    
        row = exp.loc[exp["metric"] == "Night orders per assigned user"].iloc[0]
        return (
            f"Free delivery changed night orders per assigned user from "
            f"{row['control']:.4f} to {row['free_delivery']:.4f}, "
            f"a lift of {row['lift_pct']:.2f}%. The reported p-value is "
            f"{row['p_value']:.3g}.",
            "data_public/experiment_metrics.csv"
        )

    if "conversion" in q:
        row = exp.loc[exp["metric"] == "Night conversion"].iloc[0]
        return (
            f"Night conversion was {row['control']:.2%} in control and "
            f"{row['free_delivery']:.2%} with free delivery. "
            f"The p-value is {row['p_value']:.3f}; this result is not "
            "statistically significant at the 5% level.",
            "data_public/experiment_metrics.csv"
        )

    if "repeat" in q:
        row = exp.loc[exp["metric"] == "Night repeat rate"].iloc[0]
        return (
            f"Night repeat rate was {row['control']:.2%} in control and "
            f"{row['free_delivery']:.2%} with free delivery: "
            f"{row['difference']:.2%} higher, or {row['lift_pct']:.2f}% "
            "relative lift. The reported p-value is "
            f"{row['p_value']:.3g}.",
            "data_public/experiment_metrics.csv"
        )

    if any(w in q for w in ["margin per user", "experiment margin", "free delivery margin"]):
        row = exp.loc[
            exp["metric"] == "Night contribution margin per assigned user"
        ].iloc[0]
        return (
            f"Contribution margin per assigned user was "
            f"{money(row['control'])} in control and "
            f"{money(row['free_delivery'])} with free delivery, "
            f"a difference of {money(row['difference'])}.",
            "data_public/experiment_metrics.csv"
        )

    if any(w in q for w in ["novelty", "weekly trend", "weekly lift", "decay"]):
        df = table("experiment_weekly")
        first, last = df.iloc[0], df.iloc[-1]
        return (
            f"The weekly lift moved from {first['lift_pct']:.2f}% "
            f"on {first['week_start']} to {last['lift_pct']:.2f}% "
            f"on {last['week_start']}. This suggests the initial effect "
            "weakened over the observed weeks; it does not by itself prove "
            "why the effect changed.",
            "data_public/experiment_weekly.csv"
        )

    # Night-user daytime behaviour
        # Night-user daytime behaviour
    if any(w in q for w in [
        "daytime",
        "day orders",
        "night users day",
        "night users during day",
        "behave during the day",
        "night users behave",
        "during the day",
    ]):
        df = table("night_day_cohorts")
        row = df.loc[df["cohort"] == "Night users"].iloc[0]
        return (
            f"Among {row['customers']:,.0f} night users, "
            f"{row['day_active_customers']:,.0f} also placed daytime orders "
            f"({row['pct_with_day_orders']:.2f}%). They averaged "
            f"{row['avg_day_orders_per_customer']:.2f} daytime orders "
            "per customer over the measured period.",
            "data_public/night_day_cohorts.csv"
        )
    # Forecast
    if "forecast" in q:
        df = table("forecast")
        future = df.loc[df["record_type"].str.lower() != "history"].dropna(
            subset=["point_forecast"]
        ).head(4)
        if future.empty:
            return "No forecast rows are available in the public forecast table.", "data_public/forecast.csv"
        lines = [
            f"{r.week_start}: {r.point_forecast:,.0f} orders "
            f"(80% range {r.lower_80:,.0f}–{r.upper_80:,.0f})"
            for r in future.itertuples()
        ]
        return "The next forecast periods are:\n" + "\n".join(lines), "data_public/forecast.csv"

    return (
        "I can't answer that reliably from the available public aggregate tables. "
        "Try asking about night/day margin, a city's aggregate performance, "
        "the free-delivery experiment, repeat rate, weekly experiment trends, "
        "daytime activity of night users, or the four-week forecast.",
        "No matching aggregate source"
    )
