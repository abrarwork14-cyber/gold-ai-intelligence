from datetime import datetime, timezone
from typing import Any, Dict, List
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.config import BASE_DIR
from app.data_sources.institutional_data import generate_institutional_report
from app.data_sources.market_data import get_latest_quotes
from app.data_sources.social_data import get_sentiment_summary
from app.models.entities import (
    AIPrediction,
    EconomicEvent,
    InstitutionalPosition,
    NewsArticle,
    ResearchReport,
    TechnicalIndicator,
)

REPORTS_DIR = BASE_DIR / "reports"
REPORTS_DIR.mkdir(parents=True, exist_ok=True)

REPORT_TITLES = {
    "daily_outlook": "Daily Gold (XAUUSD) Institutional Outlook",
    "weekly_outlook": "Weekly Gold Macro & Positioning Outlook",
    "upcoming_news": "Upcoming Macroeconomic Catalysts & Gold Risk Report",
    "institutional": "Institutional Positioning, CFTC COT & ETF Flows Dossier",
    "sentiment": "Global Trader & Social Sentiment Intelligence Report",
    "pre_cpi": "Pre-CPI Release Scenario & Yield Sensitivity Analysis",
    "pre_nfp": "Pre-NFP Labor Market & Gold Volatility Analysis",
    "post_fomc": "Post-FOMC Monetary Policy & Real Yield Assessment",
    "unexpected_impact": "Unexpected News & Conflicting Evidence Impact Report",
    "scenario": "Bullish vs Bearish Structural Gold Scenario Matrix",
}


def generate_research_report(db: Session, report_type: str = "daily_outlook") -> ResearchReport:
    now = datetime.now(timezone.utc)
    title_base = REPORT_TITLES.get(report_type, "Gold (XAUUSD) Intelligence Report")
    title = f"{title_base} — {now.strftime('%Y-%m-%d %H:%M UTC')}"

    quotes = {q["symbol"]: q for q in get_latest_quotes(db)}
    xau = quotes.get("XAUUSD", {})
    dxy = quotes.get("DX-Y.NYB", {})
    us10y = quotes.get("^TNX", {})
    real_y = quotes.get("DFII10", {})

    latest_pred = db.query(AIPrediction).order_by(desc(AIPrediction.created_at)).first()
    latest_tech = (
        db.query(TechnicalIndicator)
        .filter(TechnicalIndicator.symbol == "XAUUSD")
        .order_by(desc(TechnicalIndicator.calculated_at))
        .first()
    )
    news = db.query(NewsArticle).order_by(desc(NewsArticle.published_at)).limit(8).all()
    events = (
        db.query(EconomicEvent)
        .filter(EconomicEvent.event_time >= now)
        .order_by(EconomicEvent.event_time)
        .limit(6)
        .all()
    )
    cot = db.query(InstitutionalPosition).order_by(desc(InstitutionalPosition.report_date)).first()
    inst_rep = generate_institutional_report(db)
    sent_sum = get_sentiment_summary(db)

    bias = latest_pred.direction if latest_pred else (latest_tech.structure_bias if latest_tech else "NEUTRAL")

    if xau.get("price") is not None:
        delta_part = f" ({xau['change_pct']:+.2f}%)" if xau.get("change_pct") is not None else ""
        xau_str = f"${xau['price']:,.2f}{delta_part}"
    else:
        xau_str = "Unavailable"
    dxy_str = f"{dxy['price']:.2f}" if dxy.get("price") is not None else "Unavailable"
    us10y_str = f"{us10y['price']:.3f}%" if us10y.get("price") is not None else "Unavailable"
    real_y_str = f"{real_y['price']:.2f}%" if real_y.get("price") is not None else "Unavailable"

    exec_summary = (
        f"Gold (XAUUSD) is currently trading near {xau_str} with DXY at {dxy_str}, US 10Y nominal yield at {us10y_str}, "
        f"and 10Y TIPS real yield at {real_y_str}. Current AI directional bias is {bias} "
        f"({latest_pred.model_status if latest_pred else 'awaiting prediction run'})."
    )

    market_cond = (
        f"Spot proxy XAUUSD: {xau_str} (Source: {xau.get('source', 'N/A')}, Quality: {xau.get('data_quality', 'N/A')}). "
        f"DXY Index: {dxy_str}. US 10Y Nominal Yield: {us10y_str}. US 10Y Real Yield: {real_y_str}."
    )

    news_lines = [
        f"[{a.source} | {a.published_at.strftime('%Y-%m-%d %H:%M UTC')} | {a.sentiment.gold_bias if a.sentiment else 'N/A'}] {a.headline}"
        for a in news
    ] or ["No recent news articles currently indexed."]

    inst_lines = (
        [f"{q['question']} {q['answer']}" for q in inst_rep.get("questions", [])]
        if cot
        else ["CFTC COT and institutional flows not yet synchronized."]
    )

    sent_str = (
        f"Analyzed {sent_sum['total_posts']} filtered public posts (spam excluded: {sent_sum['filtered_spam_count']}). "
        f"Distribution: {sent_sum['bullish_pct']}% Bullish / {sent_sum['bearish_pct']}% Bearish / {sent_sum['neutral_pct']}% Neutral. "
        f"Crowd regime: {sent_sum['crowd_state']}."
        if sent_sum["total_posts"] > 0
        else "No public social sentiment posts synchronized yet."
    )

    event_lines = [
        f"{e.event_time.strftime('%Y-%m-%d %H:%M UTC')} | [{e.country}] {e.title} ({e.impact_level}) — Prev: {e.previous_value or '—'}, Fcst: {e.forecast_value or '—'}"
        for e in events
    ] or ["No upcoming macro releases currently scheduled in database."]

    tech_str = (
        f"Timeframe {latest_tech.timeframe}: Structure={latest_tech.structure_bias}, RSI(14)={latest_tech.rsi_14}, "
        f"ATR(14)=${latest_tech.atr_14}, PDH=${latest_tech.pdh}, PDL=${latest_tech.pdl}, "
        f"Resistance={latest_tech.resistance_levels}, Support={latest_tech.support_levels}."
        if latest_tech
        else "Technical indicators not yet computed."
    )

    bull_scen = (
        f"Sustained hold above immediate support ({latest_tech.support_levels[:2] if latest_tech else 'session lows'}) "
        f"paired with softer US yields/DXY or dovish macro prints opens upside liquidity toward {latest_tech.resistance_levels[:2] if latest_tech else 'prior highs'}."
    )
    bear_scen = (
        f"Rejection below {latest_tech.pdh if latest_tech else 'recent highs'} amid rising US real yields and firm USD "
        f"risks testing {latest_tech.pdl if latest_tech else 'previous day low'} and lower support zones."
    )
    neut_scen = "Range-bound consolidation between PDH and PDL ahead of scheduled tier-1 US macro releases."

    risks = [
        "Sudden yield spikes or hawkish Federal Reserve rhetoric.",
        "Crowded speculative long positioning in CFTC COT if >80th percentile.",
        "Conflicting headline flow during thin liquidity transitions.",
    ]
    if latest_pred and latest_pred.invalidation_conditions:
        risks.extend(latest_pred.invalidation_conditions)

    final_assess = (
        f"Final AI Assessment ({bias}): "
        + (
            f"Calibrated confidence {(latest_pred.confidence_score or 0)*100:.1f}% across N={latest_pred.sample_size} bars."
            if latest_pred and latest_pred.confidence_score is not None
            else "Preliminary structural & evidence synthesis (run ML calibration for validated out-of-sample probabilities)."
        )
    )

    sections = {
        "executive_summary": exec_summary,
        "market_conditions": market_cond,
        "global_news": news_lines,
        "institutional_positioning": inst_lines,
        "social_sentiment": sent_str,
        "upcoming_events": event_lines,
        "technical_analysis": tech_str,
        "bullish_scenario": bull_scen,
        "bearish_scenario": bear_scen,
        "neutral_scenario": neut_scen,
        "important_risks": risks,
        "final_assessment": final_assess,
    }

    refs: List[Dict[str, str]] = []
    for a in news[:6]:
        refs.append(
            {
                "title": a.headline,
                "source": a.source,
                "url": a.source_url,
                "timestamp": a.published_at.isoformat(),
            }
        )
    if cot and cot.source_url:
        refs.append(
            {
                "title": "CFTC Disaggregated COT — COMEX Gold",
                "source": cot.source,
                "url": cot.source_url,
                "timestamp": cot.report_date.isoformat(),
            }
        )

    # Save Markdown archive
    filename = f"{report_type}_{now.strftime('%Y%m%d_%H%M%S')}.md"
    md_path = REPORTS_DIR / filename
    md_lines = [f"# {title}", "", f"**Bias:** {bias}", ""]
    for k, v in sections.items():
        md_lines.append(f"## {k.replace('_', ' ').title()}")
        if isinstance(v, list):
            md_lines.extend([f"- {item}" for item in v])
        else:
            md_lines.append(str(v))
        md_lines.append("")
    md_lines.append("## Source References")
    for r in refs:
        md_lines.append(f"- [{r['source']}] {r['title']} ({r.get('timestamp', '')}) - {r.get('url', '')}")
    md_path.write_text("\n".join(md_lines), encoding="utf-8")

    rep = ResearchReport(
        report_type=report_type,
        title=title,
        direction_bias=bias,
        executive_summary=exec_summary,
        sections=sections,
        source_references=refs,
        markdown_path=f"reports/{filename}",
    )
    db.add(rep)
    db.commit()
    db.refresh(rep)
    return rep
