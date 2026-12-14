import hashlib
import re
from typing import Any, Dict, List, Tuple

BULL_TERMS = {
    "buy": 0.25,
    "long": 0.25,
    "bullish": 0.35,
    "breakout": 0.30,
    "rally": 0.25,
    "moon": 0.20,
    "accumulate": 0.30,
    "safe haven": 0.35,
    "higher": 0.15,
    "support holding": 0.25,
    "ath": 0.25,
    "3000": 0.20,
    "4000": 0.20,
    "5000": 0.20,
}

BEAR_TERMS = {
    "sell": -0.25,
    "short": -0.30,
    "bearish": -0.35,
    "crash": -0.30,
    "dump": -0.30,
    "overbought": -0.25,
    "bubble": -0.25,
    "top": -0.20,
    "rejection": -0.25,
    "pullback": -0.20,
    "correction": -0.20,
    "breakdown": -0.30,
}

NARRATIVE_PATTERNS = {
    "fed_policy": ("fed", "fomc", "powell", "rate cut", "rate hike", "yield"),
    "usd_macro": ("dollar", "dxy", "usd", "treasury"),
    "inflation_hedge": ("inflation", "cpi", "pce", "debt", "deficit", "stagflation"),
    "geopolitics": ("war", "tariff", "sanction", "conflict", "geopolit"),
    "central_banks": ("central bank", "brics", "reserves", "china", "pboc"),
    "technical_levels": ("support", "resistance", "breakout", "rsi", "fvg", "liquidity"),
}


def compute_post_hash(platform: str, url: str, content: str) -> str:
    base = f"{platform}|{url}|{content[:160].strip().lower()}"
    return hashlib.sha256(base.encode("utf-8")).hexdigest()


def is_spam_or_bot(text: str, author: str | None) -> Tuple[bool, str | None]:
    low = text.lower()
    if len(low.strip()) < 20:
        return True, "too_short"
    spam_markers = (
        "join my telegram",
        "whatsapp me",
        "guaranteed profit",
        "100% win rate",
        "dm for signals",
        "free forex signals",
        "airdrop",
        "crypto giveaway",
    )
    for m in spam_markers:
        if m in low:
            return True, f"promo_spam:{m}"
    if author and "bot" in author.lower() and "automoderator" in author.lower():
        return True, "automoderator"
    if len(re.findall(r"https?://", low)) >= 4:
        return True, "excessive_links"
    return False, None


def classify_social_post(text: str, author_type: str = "retail") -> Dict[str, Any]:
    low = text.lower()
    score = 0.0
    for term, w in BULL_TERMS.items():
        if term in low:
            score += w
    for term, w in BEAR_TERMS.items():
        if term in low:
            score += w
    score = max(-1.0, min(1.0, score))

    horizon = "long" if any(k in low for k in ("year", "long term", "2026", "2027", "macro", "decade")) else (
        "short" if any(k in low for k in ("today", "scalp", "intraday", "5m", "15m", "1h", "session")) else "general"
    )

    if score >= 0.2:
        if horizon == "short":
            cls = "SHORT_BULLISH"
        elif horizon == "long":
            cls = "LONG_BULLISH"
        else:
            cls = "BULLISH"
    elif score <= -0.2:
        if horizon == "short":
            cls = "SHORT_BEARISH"
        elif horizon == "long":
            cls = "LONG_BEARISH"
        else:
            cls = "BEARISH"
    else:
        cls = "NEUTRAL"

    emotions: List[str] = []
    if any(k in low for k in ("fomo", "all in", "skyrocket", "never going down", "to the moon")):
        emotions.append("fomo")
    if any(k in low for k in ("panic", "crash", "bloodbath", "capitulation", "wiped")):
        emotions.append("panic")
    if any(k in low for k in ("contrarian", "fade the crowd", "everyone is bullish", "crowded")):
        emotions.append("contrarian")

    narratives: List[str] = []
    for tag, keys in NARRATIVE_PATTERNS.items():
        if any(k in low for k in keys):
            narratives.append(tag)

    return {
        "classification": cls,
        "sentiment_score": round(score, 3),
        "confidence": round(min(0.85, 0.3 + abs(score) * 0.55), 3),
        "emotion_flags": emotions,
        "narrative_tags": narratives or ["general_gold"],
    }
