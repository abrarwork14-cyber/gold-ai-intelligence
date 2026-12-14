import re
from typing import Any, Dict, Optional


def parse_numeric_value(raw: Optional[str]) -> Optional[float]:
    if not raw:
        return None
    cleaned = raw.strip().replace(",", "").replace("%", "").replace("K", "").replace("M", "").replace("B", "")
    match = re.search(r"-?\d+(?:\.\d+)?", cleaned)
    if not match:
        return None
    val = float(match.group(0))
    upper = raw.upper()
    if "B" in upper:
        val *= 1_000_000_000
    elif "M" in upper:
        val *= 1_000_000
    elif "K" in upper:
        val *= 1_000
    return val


def build_pre_event_scenarios(
    title: str,
    previous_value: Optional[str],
    forecast_value: Optional[str],
    dxy_trend: str = "NEUTRAL",
    yield_trend: str = "NEUTRAL",
    gold_trend: str = "NEUTRAL",
) -> Dict[str, Any]:
    tl = title.lower()
    is_inflation_or_rate = any(k in tl for k in ("cpi", "pce", "ppi", "fed", "fomc", "rate"))
    is_labor_or_growth = any(k in tl for k in ("nfp", "payroll", "gdp", "retail", "ism", "pmi"))
    is_claims = "claims" in tl or "unemployment" in tl

    context_note = f"Current context: Gold={gold_trend}, DXY={dxy_trend}, US10Y={yield_trend}."

    if is_claims:
        bull_cond = f"Higher-than-forecast {title} (softer labor market) pulling US yields and DXY lower. {context_note}"
        bear_cond = f"Lower-than-forecast {title} (tight labor market) reinforcing hawkish Fed pricing. {context_note}"
    elif is_inflation_or_rate:
        bull_cond = f"Cooler-than-expected {title} vs forecast ({forecast_value or 'consensus'}) or dovish policy guidance, driving real yields lower."
        bear_cond = f"Hotter-than-expected {title} vs forecast ({forecast_value or 'consensus'}) or hawkish dot-plot/guidance lifting real yields & USD."
    elif is_labor_or_growth:
        bull_cond = f"Weaker {title} vs forecast ({forecast_value or 'consensus'}), increasing Fed rate-cut odds and softening DXY."
        bear_cond = f"Stronger {title} vs forecast ({forecast_value or 'consensus'}), supporting US exceptionalism and higher Treasury yields."
    else:
        bull_cond = f"Soft macro print on {title} relative to {forecast_value or 'consensus'} weakening USD and Treasury yields."
        bear_cond = f"Firm macro print on {title} relative to {forecast_value or 'consensus'} lifting DXY and nominal yields."

    return {
        "bullish_scenario": bull_cond,
        "bullish_invalidation": "Invalidated if US 10Y yields and DXY reverse higher despite a soft print, or if simultaneous revisions offset the headline.",
        "bearish_scenario": bear_cond,
        "bearish_invalidation": "Invalidated if safe-haven demand or stagflation fears trigger Gold buying even alongside firmer yields.",
        "neutral_scenario": f"In-line print near {forecast_value or previous_value or 'consensus'} yields two-way liquidity sweeps around session highs/lows without trend continuation.",
    }


def analyze_post_event(
    title: str,
    previous_value: Optional[str],
    forecast_value: Optional[str],
    actual_value: Optional[str],
) -> Dict[str, Any]:
    act_num = parse_numeric_value(actual_value)
    fc_num = parse_numeric_value(forecast_value)
    if act_num is None or fc_num is None:
        return {
            "surprise": None,
            "surprise_direction": None,
            "summary": "Awaiting both actual and forecast numerical values to compute release surprise.",
        }

    diff = round(act_num - fc_num, 4)
    direction = "INLINE" if abs(diff) < 1e-6 else ("BEAT" if diff > 0 else "MISS")
    summary = (
        f"{title}: Actual ({actual_value}) vs Forecast ({forecast_value}) produced a {direction} "
        f"surprise of {diff:+.4g}. Evaluate concurrent US 10Y yield and DXY reaction before attributing directional Gold follow-through."
    )
    return {
        "surprise": diff,
        "surprise_direction": direction,
        "summary": summary,
    }
