import hashlib
import re
from typing import Any, Dict, List, Set, Tuple

BULLISH_GOLD_SIGNALS = {
    "rate cut": (0.45, "Dovish Fed rate cut expectations lower real yields, supporting Gold."),
    "dovish": (0.40, "Dovish central bank tone reduces opportunity cost of holding Gold."),
    "yields fall": (0.35, "Falling Treasury yields are historically supportive for Gold."),
    "yields drop": (0.35, "Declining bond yields ease pressure on non-yielding bullion."),
    "dollar falls": (0.35, "Weaker USD makes dollar-denominated Gold cheaper globally."),
    "dollar weakens": (0.35, "USD softening typically provides a tailwind for XAUUSD."),
    "geopolitical": (0.30, "Geopolitical escalation increases safe-haven demand for Gold."),
    "safe haven": (0.35, "Safe-haven flows favor Gold during risk-off episodes."),
    "central bank buying": (0.45, "Official sector Gold accumulation provides structural demand."),
    "gold reserves": (0.30, "Central bank reserve diversification supports Gold demand."),
    "stagflation": (0.40, "Stagflation risks boost defensive bullion hedging."),
    "recession": (0.30, "Growth slowdown fears tend to bring forward rate-cut pricing."),
    "bank crisis": (0.45, "Financial stability stress triggers safe-haven Gold bids."),
    "inflation cools": (0.25, "Cooling inflation gives the Fed room to ease policy."),
}

BEARISH_GOLD_SIGNALS = {
    "rate hike": (-0.45, "Rate hike expectations lift real yields, pressuring Gold."),
    "hawkish": (-0.40, "Hawkish Fed commentary strengthens USD and weighs on bullion."),
    "higher for longer": (-0.40, "Higher-for-longer rates raise the carry cost of Gold."),
    "yields surge": (-0.40, "Surging Treasury yields create headwinds for Gold."),
    "yields rise": (-0.30, "Rising bond yields compete with non-yielding Gold."),
    "dollar surges": (-0.40, "Broad USD strength typically pressures XAUUSD lower."),
    "dollar rallies": (-0.35, "Stronger US dollar acts as a direct headwind for Gold."),
    "hot inflation": (-0.25, "Sticky inflation delays Fed easing and lifts real rates."),
    "strong payrolls": (-0.30, "Resilient US labor data reduces urgency for Fed rate cuts."),
    "ceasefire": (-0.25, "De-escalation in geopolitical tensions can unwind safe-haven premia."),
    "risk-on": (-0.20, "Broad risk-on appetite reduces defensive safe-haven allocation."),
    "etf outflows": (-0.30, "Sustained Gold ETF redemptions signal institutional liquidation."),
}


def normalize_tokens(text: str) -> Set[str]:
    words = re.findall(r"[a-z0-9]{3,}", text.lower())
    stop = {"the", "and", "for", "with", "that", "this", "from", "into", "gold", "says", "amid"}
    return {w for w in words if w not in stop}


def compute_content_hash(headline: str, url: str) -> str:
    norm = f"{headline.strip().lower()}|{url.strip()}"
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def detect_claim_type(headline: str, summary: str, source: str) -> str:
    txt = f"{headline} {summary}".lower()
    src_l = source.lower()
    if any(k in src_l for k in ("federal reserve", "bureau of labor", "treasury", "bls", "bea")):
        return "official_announcement"
    if any(k in txt for k in ("rumor", "unconfirmed", "sources say", "reportedly", "speculation")):
        return "rumor"
    if any(k in txt for k in ("analyst", "strategist", "forecast", "predicts", "sees gold", "outlook", "target", "bank of america", "goldman", "jpmorgan", "ubs")):
        return "analyst_opinion"
    if any(k in txt for k in ("expected to", "consensus", "priced in", "traders bet", "markets await", "ahead of")):
        return "market_expectation"
    return "actual_news"


def classify_category(headline: str, summary: str, source: str) -> str:
    txt = f"{headline} {summary} {source}".lower()
    if any(k in txt for k in ("fed", "fomc", "powell", "ecb", "central bank", "interest rate", "monetary")):
        return "central_bank"
    if any(k in txt for k in ("cpi", "pce", "inflation", "payrolls", "nfp", "gdp", "jobs", "unemployment", "ppi")):
        return "inflation"
    if any(k in txt for k in ("war", "tariff", "sanction", "middle east", "geopolit", "conflict", "election")):
        return "geopolitics"
    if any(k in txt for k in ("gold", "xau", "bullion", "silver", "comex", "etf")):
        return "commodities"
    return "markets"


def extract_instruments(headline: str, summary: str) -> List[str]:
    txt = f"{headline} {summary}".lower()
    found = []
    checks = [
        ("XAUUSD", ("gold", "xau", "bullion", "comex")),
        ("DXY", ("dollar", "dxy", "greenback", "usd")),
        ("US10Y", ("treasury", "yield", "bond", "10-year")),
        ("XAGUSD", ("silver", "xag")),
        ("FED_FUNDS", ("fed", "fomc", "powell", "rate")),
    ]
    for sym, keys in checks:
        if any(k in txt for k in keys):
            found.append(sym)
    return found or ["XAUUSD"]


def classify_news_article(headline: str, summary: str, source: str) -> Dict[str, Any]:
    txt = f"{headline} {summary}".lower()
    bull_hits: List[Tuple[float, str]] = []
    bear_hits: List[Tuple[float, str]] = []

    for kw, (score, reason) in BULLISH_GOLD_SIGNALS.items():
        if kw in txt:
            bull_hits.append((score, reason))

    for kw, (score, reason) in BEARISH_GOLD_SIGNALS.items():
        if kw in txt:
            bear_hits.append((score, reason))

    bull_sum = sum(s for s, _ in bull_hits)
    bear_sum = sum(s for s, _ in bear_hits)
    net = max(-1.0, min(1.0, bull_sum + bear_sum))

    claim_type = detect_claim_type(headline, summary, source)
    category = classify_category(headline, summary, source)

    if bull_hits and bear_hits and abs(net) < 0.2:
        gold_bias = "MIXED"
        rationale = "Conflicting drivers detected: " + "; ".join(
            [r for _, r in (bull_hits[:1] + bear_hits[:1])]
        )
    elif net >= 0.15:
        gold_bias = "BULLISH_GOLD"
        rationale = " ".join(r for _, r in bull_hits[:2])
    elif net <= -0.15:
        gold_bias = "BEARISH_GOLD"
        rationale = " ".join(r for _, r in bear_hits[:2])
    else:
        gold_bias = "NEUTRAL"
        rationale = "No strong directional catalyst for Gold detected in headline/summary text."

    if claim_type == "analyst_opinion":
        rationale += " [Classified as analyst opinion — not confirmed factual macro data.]"
    elif claim_type == "rumor":
        rationale += " [Unconfirmed rumor/report — treat with caution.]"

    usd_impact = "BEARISH_USD" if net > 0.15 else ("BULLISH_USD" if net < -0.15 else "NEUTRAL")
    importance = (
        "HIGH"
        if (
            abs(net) >= 0.25
            or category in ("central_bank", "inflation", "geopolitics")
            or any(k in txt for k in ("cpi", "nfp", "fomc", "powell", "payroll", "rate cut", "rate hike"))
        )
        else "MEDIUM"
    )

    facts = []
    if summary:
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", summary) if len(s.strip()) > 20]
        facts = sentences[:2]

    return {
        "category": category,
        "claim_type": claim_type,
        "affected_instruments": extract_instruments(headline, summary),
        "important_facts": facts,
        "importance_level": importance,
        "gold_bias": gold_bias,
        "usd_impact": usd_impact,
        "sentiment_score": round(net, 3),
        "confidence": round(min(0.85, 0.35 + abs(net) * 0.6), 3),
        "rationale": rationale,
    }
