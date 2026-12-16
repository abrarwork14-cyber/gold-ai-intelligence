import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.data_sources.market_data import get_latest_quotes
from app.models.entities import (
    AIPrediction,
    ETFFlow,
    EconomicEvent,
    InstitutionalPosition,
    MarketPrice,
    NewsArticle,
    SocialPost,
    TechnicalIndicator,
)


def _parse_metric_number(raw: Optional[str]) -> Optional[float]:
    if not raw:
        return None
    cleaned = str(raw).replace(",", "").strip()
    m = re.search(r"[-+]?\d+(?:\.\d+)?", cleaned)
    if not m:
        return None
    try:
        return float(m.group(0))
    except ValueError:
        return None


def _is_inverse_weakness_metric(title_lower: str) -> bool:
    return any(
        k in title_lower
        for k in ("claimant", "unemployment", "jobless")
    )


def _is_policy_or_speech(title_lower: str) -> bool:
    return any(
        k in title_lower
        for k in ("speaks", "speech", "fomc", "minutes", "meeting", "rate decision", "policy")
    )


def _build_event_trigger_rules(ev: EconomicEvent) -> Dict[str, str]:
    ev_title = ev.title
    ev_low = ev_title.lower()
    ccy = (ev.currency or ev.country or "USD").upper()
    fc_txt = ev.forecast_value or "forecast"
    is_us = ccy in ("USD", "US")

    if _is_policy_or_speech(ev_low):
        if is_us:
            up_trigger = f"If {ev_title} sounds DOVISH (hints at rate cuts / slower growth) → USD drops → Gold spikes UP (BUY)."
            down_trigger = f"If {ev_title} sounds HAWKISH (higher-for-longer rates / inflation worry) → USD rises → Gold drops DOWN (SELL)."
        else:
            up_trigger = f"If {ev_title} ({ccy}) sounds HAWKISH → {ccy} strengthens vs USD (DXY dips) → Gold can lift UP."
            down_trigger = f"If {ev_title} ({ccy}) sounds DOVISH → {ccy} weakens vs USD (DXY rises) → Gold pressured DOWN."
    elif is_us:
        if _is_inverse_weakness_metric(ev_low):
            up_trigger = f"If {ev_title} comes HIGHER than {fc_txt} (weaker US jobs) → USD weakens → Gold spikes UP (BUY)."
            down_trigger = f"If {ev_title} comes LOWER than {fc_txt} (stronger US jobs) → USD rises → Gold drops DOWN (SELL)."
        else:
            up_trigger = f"If {ev_title} comes LOWER than {fc_txt} (softer US data / lower USD) → Gold spikes UP (BUY)."
            down_trigger = f"If {ev_title} comes HIGHER than {fc_txt} (stronger US data / higher USD) → Gold drops DOWN (SELL)."
    else:
        if _is_inverse_weakness_metric(ev_low):
            up_trigger = f"If {ev_title} ({ccy}) comes LOWER than {fc_txt} (stronger {ccy} jobs) → {ccy} rises vs USD (DXY softer) → Gold leans UP."
            down_trigger = f"If {ev_title} ({ccy}) comes HIGHER than {fc_txt} (weaker {ccy} jobs) → USD rises vs {ccy} → Gold leans DOWN."
        else:
            up_trigger = f"If {ev_title} ({ccy}) comes HIGHER than {fc_txt} (stronger {ccy}) → {ccy} strengthens vs USD (DXY softer) → supportive for Gold (BUY bias)."
            down_trigger = f"If {ev_title} ({ccy}) comes LOWER than {fc_txt} (weaker {ccy}) → USD gains vs {ccy} (DXY firmer) → headwind for Gold (SELL bias)."

    return {
        "spike_up_rule": up_trigger,
        "spike_down_rule": down_trigger,
    }


def _event_keywords(ev: EconomicEvent) -> List[str]:
    title_low = (ev.title or "").lower()
    ccy = (ev.currency or ev.country or "USD").upper()
    ccy_tokens = {
        "USD": ["usd", "dollar", "dxy", "fed", "fomc", "powell", "treasury", "us "],
        "EUR": ["eur", "euro", "ecb", "eurozone", "germany", "lagarde"],
        "GBP": ["gbp", "pound", "boe", "bank of england", "uk "],
        "JPY": ["jpy", "yen", "boj", "bank of japan", "japan", "tankan"],
        "CAD": ["cad", "loonie", "boc", "bank of canada", "canada"],
        "AUD": ["aud", "aussie", "rba", "australia"],
        "CHF": ["chf", "franc", "snb", "swiss"],
        "NZD": ["nzd", "kiwi", "rbnz", "new zealand"],
        "CNY": ["cny", "yuan", "china", "pboc", "beijing"],
    }.get(ccy, [ccy.lower()])

    metric_tokens = []
    for kw in (
        "ppi", "producer price", "cpi", "consumer price", "inflation",
        "payroll", "nfp", "employment", "unemployment", "claimant", "jobs",
        "retail sales", "gdp", "pmi", "ism", "tankan", "industrial production",
        "interest rate", "rate decision", "fomc", "fed", "housing",
    ):
        if kw in title_low:
            metric_tokens.append(kw)
    if not metric_tokens:
        words = [w for w in re.findall(r"[a-z]{4,}", title_low) if w not in ("index", "change", "official", "large")]
        metric_tokens.extend(words[:3])
    return list(dict.fromkeys(metric_tokens + ccy_tokens))


def compute_dynamic_big_banks_signal(db: Session) -> Dict[str, Any]:
    """
    Combine weekly CFTC COT positioning with live daily ETF flows (GLD/IAU/GLDM/SGOL)
    and live institutional macro pressure (US 10Y yields, DXY, intraday Gold move)
    so Big Banks & Funds updates dynamically instead of staying frozen on weekly COT.
    """
    cot = db.query(InstitutionalPosition).order_by(desc(InstitutionalPosition.report_date)).first()
    etfs = db.query(ETFFlow).order_by(desc(ETFFlow.as_of_date)).limit(4).all()
    quotes = {q["symbol"]: q for q in get_latest_quotes(db)}

    if not cot:
        return {"action": "WAIT", "note": "CFTC positioning not synced.", "mm_net": None}

    mm_net = cot.managed_money_net or 0
    wk = cot.weekly_change_mm_net
    etf_in = sum(1 for e in etfs if e.flow_direction == "INFLOW")
    etf_out = sum(1 for e in etfs if e.flow_direction == "OUTFLOW")
    latest_etf = etfs[0] if etfs else None

    score = 0
    # 1. Weekly CFTC COT positioning
    if mm_net > 0 and (wk is None or wk > 0):
        score += 1
    elif mm_net < 0 or (wk is not None and wk < -3000):
        score -= 1

    # 2. Daily Gold ETF flow pressure
    if latest_etf and latest_etf.flow_direction == "INFLOW" and etf_in > etf_out:
        score += 1
    elif (latest_etf and latest_etf.flow_direction == "OUTFLOW") or etf_out > etf_in:
        score -= 1

    # 3. Live institutional macro drivers (DXY + 10Y Yields + Gold intraday flow)
    dxy_chg = (quotes.get("DX-Y.NYB") or {}).get("change_pct")
    tnx_chg = (quotes.get("^TNX") or {}).get("change_pct")
    xau_chg = (quotes.get("XAUUSD") or {}).get("change_pct")

    macro_parts = []
    if (dxy_chg is not None and dxy_chg >= 0.15) or (tnx_chg is not None and tnx_chg >= 0.4) or (xau_chg is not None and xau_chg <= -0.45):
        score -= 1
        if xau_chg is not None and xau_chg <= -0.45:
            macro_parts.append(f"Gold {xau_chg:+.2f}%")
        if dxy_chg is not None and abs(dxy_chg) >= 0.1:
            macro_parts.append(f"DXY {dxy_chg:+.2f}%")
        if tnx_chg is not None and abs(tnx_chg) >= 0.25:
            macro_parts.append(f"10Y {tnx_chg:+.2f}%")
    elif (dxy_chg is not None and dxy_chg <= -0.15) or (tnx_chg is not None and tnx_chg <= -0.4) or (xau_chg is not None and xau_chg >= 0.45):
        score += 1
        if xau_chg is not None and xau_chg >= 0.45:
            macro_parts.append(f"Gold {xau_chg:+.2f}%")
        if dxy_chg is not None and abs(dxy_chg) >= 0.1:
            macro_parts.append(f"DXY {dxy_chg:+.2f}%")

    if score >= 2:
        action = "BUY"
    elif score <= -1:
        action = "SELL"
    else:
        action = "WAIT"

    wk_str = f" ({wk:+,.0f} w/w)" if wk is not None else ""
    macro_str = f" • Live flow: {', '.join(macro_parts)}" if macro_parts else ""
    note = (
        f"CFTC Weekly: {mm_net:,.0f} net BUY{wk_str} • "
        f"ETFs: {etf_in} inflow/{etf_out} outflow"
        f"{macro_str}"
    )
    return {"action": action, "note": note, "mm_net": mm_net}


def _compute_event_gold_move(db: Session, event_time: datetime) -> Optional[float]:
    pre = (
        db.query(MarketPrice)
        .filter(
            MarketPrice.symbol == "XAUUSD",
            MarketPrice.timeframe == "1h",
            MarketPrice.timestamp <= event_time,
            MarketPrice.timestamp >= event_time - timedelta(hours=3),
        )
        .order_by(desc(MarketPrice.timestamp))
        .first()
    )
    post = (
        db.query(MarketPrice)
        .filter(
            MarketPrice.symbol == "XAUUSD",
            MarketPrice.timeframe == "1h",
            MarketPrice.timestamp >= event_time + timedelta(hours=1),
            MarketPrice.timestamp <= event_time + timedelta(hours=4),
        )
        .order_by(MarketPrice.timestamp.asc())
        .first()
    )
    if pre and post:
        return round(post.close - pre.close, 2)
    return None


def build_event_intelligence(db: Session, ev: Optional[EconomicEvent]) -> Optional[Dict[str, Any]]:
    """
    Build event-specific pre-news AI prediction, forecast-vs-previous analysis,
    historical reaction stats, and what traders/big players/analysts are doing
    ahead of a specific upcoming HIGH-impact economic release.
    """
    if ev is None:
        return None

    now = datetime.now(timezone.utc)
    ccy = (ev.currency or ev.country or "USD").upper()
    ev_low = (ev.title or "").lower()
    is_us = ccy in ("USD", "US")
    inverse_metric = _is_inverse_weakness_metric(ev_low)
    is_speech = _is_policy_or_speech(ev_low)

    fc_num = _parse_metric_number(ev.forecast_value)
    prev_num = _parse_metric_number(ev.previous_value)

    # 1. Forecast vs Previous expectation shift & Gold polarity
    if fc_num is not None and prev_num is not None:
        diff = fc_num - prev_num
        if abs(diff) < 1e-9:
            exp_shift = "UNCHANGED"
            exp_gold_bias = "WAIT"
            exp_summary = f"Forecast ({ev.forecast_value}) equals Previous ({ev.previous_value}) — market expects no change unless actual surprises."
        elif diff < 0:
            exp_shift = "LOWER_THAN_PREV"
            if is_speech:
                exp_gold_bias = "WAIT"
            elif is_us:
                exp_gold_bias = "SELL" if inverse_metric else "BUY"
            else:
                exp_gold_bias = "BUY" if inverse_metric else "SELL"
            exp_summary = (
                f"Forecast ({ev.forecast_value}) is LOWER than Previous ({ev.previous_value})"
                + (
                    " → softer US inflation/growth expected, which supports Gold (BUY lean)."
                    if (is_us and not inverse_metric)
                    else (
                        " → tighter US jobs expected, supporting USD (SELL lean)."
                        if (is_us and inverse_metric)
                        else f" → softer {ccy} data expected vs USD (DXY support / cautious Gold)."
                    )
                )
            )
        else:
            exp_shift = "HIGHER_THAN_PREV"
            if is_speech:
                exp_gold_bias = "WAIT"
            elif is_us:
                exp_gold_bias = "BUY" if inverse_metric else "SELL"
            else:
                exp_gold_bias = "SELL" if inverse_metric else "BUY"
            exp_summary = (
                f"Forecast ({ev.forecast_value}) is HIGHER than Previous ({ev.previous_value})"
                + (
                    " → weaker US jobs expected, which supports Gold (BUY lean)."
                    if (is_us and inverse_metric)
                    else (
                        " → hotter US inflation/growth expected, lifting USD & yields (SELL lean)."
                        if is_us
                        else f" → stronger {ccy} data expected vs USD (pulls DXY softer / supportive for Gold)."
                    )
                )
            )
    elif ev.forecast_value:
        exp_shift = "FORECAST_ONLY"
        exp_gold_bias = "WAIT"
        exp_summary = f"Market consensus expects {ev.forecast_value} (no prior baseline for comparison)."
    else:
        exp_shift = "PENDING"
        exp_gold_bias = "WAIT"
        exp_summary = "Consensus forecast not published yet — watch for consensus updates or trade actual surprise at release."

    # 2. Historical similar / same-currency HIGH-impact reactions (prioritize same currency first)
    past_candidates = (
        db.query(EconomicEvent)
        .filter(
            EconomicEvent.id != ev.id,
            EconomicEvent.impact_level == "HIGH",
            (EconomicEvent.event_time < now) | (EconomicEvent.actual_value.isnot(None)),
        )
        .order_by(desc(EconomicEvent.event_time))
        .limit(80)
        .all()
    )
    kws = _event_keywords(ev)
    core_kws = [k for k in kws if len(k) >= 3 and k not in ("us ", "uk ", "usd", "eur", "gbp", "jpy", "cad", "aud", "chf", "nzd", "cny")]
    ccy_kws = [k for k in kws if k not in core_kws]

    same_ccy_metric_past: List[Dict[str, Any]] = []
    same_ccy_past: List[Dict[str, Any]] = []
    cross_ccy_metric_past: List[Dict[str, Any]] = []
    for pe in past_candidates:
        mv = _compute_event_gold_move(db, pe.event_time)
        pe_low = (pe.title or "").lower()
        pe_ccy = (pe.currency or pe.country or "").upper()
        entry = {
            "id": pe.id,
            "title": pe.title,
            "country": pe.country,
            "currency": pe_ccy,
            "event_time": pe.event_time.isoformat(),
            "actual_value": pe.actual_value,
            "forecast_value": pe.forecast_value,
            "previous_value": pe.previous_value,
            "surprise_direction": pe.surprise_direction,
            "gold_move_usd": mv,
        }
        has_metric = bool(core_kws and any(k in pe_low for k in core_kws))
        if pe_ccy == ccy and has_metric:
            same_ccy_metric_past.append(entry)
        elif pe_ccy == ccy:
            same_ccy_past.append(entry)
        elif has_metric and is_us:
            cross_ccy_metric_past.append(entry)

    hist_rows = (same_ccy_metric_past or same_ccy_past or cross_ccy_metric_past)[:5]
    hist_moves = [r["gold_move_usd"] for r in hist_rows if r["gold_move_usd"] is not None]
    hist_avg_move = round(sum(abs(x) for x in hist_moves) / len(hist_moves), 2) if hist_moves else None
    hist_up_count = sum(1 for x in hist_moves if x > 0)
    hist_down_count = sum(1 for x in hist_moves if x < 0)

    # 3. What Participants Are Doing Ahead of This News (Dynamic CFTC + Daily ETF + Live DXY/Yields)
    bp_info = compute_dynamic_big_banks_signal(db)
    bp_action = bp_info["action"]
    bp_note = bp_info["note"]
    cot = db.query(InstitutionalPosition).order_by(desc(InstitutionalPosition.report_date)).first()

    # Public crowd & retail posts (excluding Chart Analysts / TradingView ideas)
    all_posts = (
        db.query(SocialPost)
        .filter(SocialPost.is_filtered_spam == False, SocialPost.author_type == "retail")  # noqa: E712
        .order_by(desc(SocialPost.published_at))
        .limit(80)
        .all()
    )

    matched_posts = [
        p for p in all_posts
        if any(k in f"{p.title or ''} {p.content or ''}".lower() for k in kws)
    ]

    if all_posts:
        r_bull = sum(1 for p in all_posts if p.sentiment and "BULL" in p.sentiment.classification)
        r_bear = sum(1 for p in all_posts if p.sentiment and "BEAR" in p.sentiment.classification)
        public_action = "BUY" if r_bull > r_bear + 1 else ("SELL" if r_bear > r_bull + 1 else "WAIT")
        public_note = f"Public trader posts: {r_bull} BUY vs {r_bear} SELL ({len(all_posts)} posts)."
        r_total = max(1, r_bull + r_bear)
        crowd_buy_r = r_bull / r_total
        crowd_sell_r = r_bear / r_total
    else:
        r_bull = r_bear = 0
        public_action = "WAIT"
        public_note = "Public forum feed currently offline — relying on Big Banks, Forecast & News."
        crowd_buy_r = 0.5
        crowd_sell_r = 0.5

    # Event-relevant headlines (require currency mention for non-USD events so US CPI isn't misattributed to CAD CPI)
    all_articles = (
        db.query(NewsArticle)
        .order_by(desc(NewsArticle.published_at))
        .limit(60)
        .all()
    )
    if is_us:
        matched_articles = [
            a for a in all_articles
            if any(k in f"{a.headline or ''} {a.summary or ''}".lower() for k in kws)
        ]
    else:
        matched_articles = [
            a for a in all_articles
            if any(k in f"{a.headline or ''} {a.summary or ''}".lower() for k in (ccy_kws or kws))
        ]
    news_pool = matched_articles if matched_articles else [a for a in all_articles if a.importance_level == "HIGH"][:15]
    n_bull = sum(1 for a in news_pool if a.sentiment and "BULL" in a.sentiment.gold_bias)
    n_bear = sum(1 for a in news_pool if a.sentiment and "BEAR" in a.sentiment.gold_bias)
    if n_bull > n_bear:
        news_action = "BUY"
    elif n_bear > n_bull:
        news_action = "SELL"
    else:
        news_action = "WAIT"
    news_note = (
        f"{len(matched_articles)} headlines mention {ccy}/event: {n_bull} bullish vs {n_bear} bearish for Gold."
        if matched_articles
        else f"Recent high-impact macro headlines: {n_bull} bullish vs {n_bear} bearish for Gold."
    )

    # Calibrated ML 1h prediction context
    pred_1h = (
        db.query(AIPrediction)
        .filter(AIPrediction.timeframe == "1h")
        .order_by(desc(AIPrediction.created_at))
        .first()
    )
    if pred_1h and pred_1h.direction != "NO_PREDICTION":
        d_up = pred_1h.direction.upper()
        ml_action = "BUY" if "BULL" in d_up else ("SELL" if "BEAR" in d_up else "WAIT")
    else:
        ml_action = "WAIT"

    # Combine transparent participant votes specifically for THIS event (4 pillars, no Chart Analysts)
    pillar_votes = [exp_gold_bias, bp_action, news_action, public_action]
    buy_v = sum(1 for v in pillar_votes if v == "BUY")
    sell_v = sum(1 for v in pillar_votes if v == "SELL")
    wait_v = sum(1 for v in pillar_votes if v == "WAIT")

    # Continuous score anchored to consensus + big funds + headlines + public + ML
    ml_bull_r = pred_1h.bullish_probability if (pred_1h and pred_1h.bullish_probability is not None) else 0.5
    ml_bear_r = pred_1h.bearish_probability if (pred_1h and pred_1h.bearish_probability is not None) else 0.5

    raw_buy = (buy_v / 4.0) * 0.55 + crowd_buy_r * 0.15 + ml_bull_r * 0.30
    raw_sell = (sell_v / 4.0) * 0.55 + crowd_sell_r * 0.15 + ml_bear_r * 0.30
    raw_wait = max(0.10, 1.0 - raw_buy - raw_sell)
    norm = raw_buy + raw_sell + raw_wait
    buy_pct = round((raw_buy / norm) * 100.0, 1)
    sell_pct = round((raw_sell / norm) * 100.0, 1)
    wait_pct = round(max(0.0, 100.0 - buy_pct - sell_pct), 1)

    # Final Pre-News Event Verdict: combine Consensus vs Previous + Participant Split + 1H Gold Price AI
    if (
        (exp_gold_bias == "BUY" and ((buy_v >= sell_v and ml_action == "BUY") or (buy_v > sell_v and buy_pct >= sell_pct)))
        or (buy_v >= 3 and sell_v == 0)
    ):
        pre_news_verdict = "BUY"
    elif (
        (exp_gold_bias == "SELL" and ((sell_v >= buy_v and ml_action == "SELL") or (sell_v > buy_v and sell_pct >= buy_pct)))
        or (sell_v >= 3 and buy_v == 0)
    ):
        pre_news_verdict = "SELL"
    elif buy_v >= 2 and sell_v == 0 and buy_pct > sell_pct + 5:
        pre_news_verdict = "BUY"
    elif sell_v >= 2 and buy_v == 0 and sell_pct > buy_pct + 5:
        pre_news_verdict = "SELL"
    else:
        pre_news_verdict = "WAIT"

    triggers = _build_event_trigger_rules(ev)
    squeeze_warning = None
    if all_posts and (r_bear / max(1, r_bull + r_bear)) >= 0.60 and (exp_gold_bias == "BUY" or (cot and (cot.managed_money_net or 0) > 0)):
        squeeze_warning = (
            f"CROWD TRAP WARNING: {round((r_bear / max(1, r_bull + r_bear)) * 100)}% of public traders are leaning SELL, "
            f"while big funds remain net LONG and/or forecast leans supportive for Gold. "
            f"If {ev.title} surprises Gold-positive, sellers can get squeezed UP fast."
        )
    elif all_posts and (r_bull / max(1, r_bull + r_bear)) >= 0.60 and exp_gold_bias == "SELL":
        squeeze_warning = (
            f"CROWD TRAP WARNING: {round((r_bull / max(1, r_bull + r_bear)) * 100)}% of public traders lean BUY while forecast points stronger {ccy}/USD. "
            f"A hot print can drop Gold fast."
        )

    verdict_reason = (
        f"Pre-News Verdict for {ev.title} ({ccy}): {pre_news_verdict}. "
        f"{exp_summary} "
        f"Participant split: {buy_v} BUY, {wait_v} WAIT, {sell_v} SELL ({buy_pct}% BUY / {wait_pct}% WAIT / {sell_pct}% SELL)."
    )

    tech_snap = (
        db.query(TechnicalIndicator)
        .filter(TechnicalIndicator.symbol == "XAUUSD")
        .order_by(desc(TechnicalIndicator.calculated_at))
        .first()
    )
    atr_1h = round(float(tech_snap.atr_14), 2) if (tech_snap and tech_snap.atr_14) else None
    sl_buf = round(max(8.0, min(25.0, (atr_1h or 14.0) * 0.85)), 1)
    tp_tgt = round(sl_buf * 2.0, 1)
    expected_spike = hist_avg_move or (round(atr_1h * 1.4, 1) if atr_1h else None)

    return {
        "id": ev.id,
        "title": ev.title,
        "country": ev.country,
        "currency": ccy,
        "event_time": ev.event_time.isoformat(),
        "impact_level": ev.impact_level,
        "forecast_value": ev.forecast_value,
        "previous_value": ev.previous_value,
        "bullish_scenario": triggers["spike_up_rule"],
        "bearish_scenario": triggers["spike_down_rule"],
        "pre_news_prediction": {
            "verdict": pre_news_verdict,
            "expectation_shift": exp_shift,
            "expectation_gold_bias": exp_gold_bias,
            "expectation_summary": exp_summary,
            "verdict_summary": verdict_reason,
            "ml_1h_action": ml_action,
            "ml_bull_prob": round(float(ml_bull_r), 4),
            "ml_bear_prob": round(float(ml_bear_r), 4),
            "buy_rule": triggers["spike_up_rule"],
            "sell_rule": triggers["spike_down_rule"],
            "whipsaw_rule": "At release minute, spreads widen & price whipsaws both ways. Wait 5–15 minutes for one candle to close before entering.",
        },
        "spike_trade_guide": {
            "atr_1h_usd": atr_1h,
            "expected_spike_usd": expected_spike,
            "stop_buffer_usd": sl_buf,
            "target_usd": tp_tgt,
            "pdh": round(float(tech_snap.pdh), 2) if (tech_snap and tech_snap.pdh) else None,
            "pdl": round(float(tech_snap.pdl), 2) if (tech_snap and tech_snap.pdl) else None,
            "step_1": "Before release: mark the last 15m candle High & Low (do NOT enter blindly right at :00 second).",
            "step_2": "Wait 3–5 minutes for the initial spread jump & fake wick to finish, then enter ONLY on a clean 5m candle close breaking High (if Actual favors Gold) or Low (if Actual hurts Gold).",
            "step_3": f"Risk management: use ~${sl_buf:.1f} Stop Loss behind the spike wick and target ~${tp_tgt:.1f} (1:2 R:R); move SL to breakeven once +${sl_buf:.1f} in profit.",
        },
        "participants": {
            "buy_pct": buy_pct,
            "wait_pct": wait_pct,
            "sell_pct": sell_pct,
            "buy_votes": buy_v,
            "wait_votes": wait_v,
            "sell_votes": sell_v,
            "squeeze_warning": squeeze_warning,
            "pillars": [
                {"id": "consensus", "label": "Forecast vs Previous", "action": exp_gold_bias, "note": exp_summary},
                {"id": "big_players", "label": "Big Banks & Funds", "action": bp_action, "note": bp_note},
                {"id": "macro_news", "label": f"{ccy} & Gold Headlines", "action": news_action, "note": news_note},
                {"id": "public_crowd", "label": "Public Traders", "action": public_action, "note": public_note},
            ],
        },
        "historical_reaction": {
            "sample_count": len(hist_moves),
            "avg_move_usd": hist_avg_move,
            "up_count": hist_up_count,
            "down_count": hist_down_count,
            "recent_examples": hist_rows[:3],
        },
        "matched_news": [
            {
                "id": a.id,
                "headline": a.headline,
                "source": a.source,
                "source_url": a.source_url,
                "published_at": a.published_at.isoformat(),
                "signal": "BUY" if (a.sentiment and "BULL" in a.sentiment.gold_bias) else ("SELL" if (a.sentiment and "BEAR" in a.sentiment.gold_bias) else "WAIT"),
            }
            for a in matched_articles[:4]
        ],
        "matched_posts": [
            {
                "id": p.id,
                "platform": p.platform,
                "author": p.author,
                "title": p.title or p.content[:100],
                "source_url": p.source_url,
                "signal": "BUY" if (p.sentiment and "BULL" in p.sentiment.classification) else ("SELL" if (p.sentiment and "BEAR" in p.sentiment.classification) else "WAIT"),
            }
            for p in matched_posts[:4]
        ],
    }


def build_news_spike_intelligence(db: Session, target_event: Optional[EconomicEvent] = None) -> Dict[str, Any]:
    """
    Build pre-news, during-news spike, and post-news crowd positioning intelligence:
    Answers:
      1) What are traders & institutions doing right now (BUY vs SELL)?
      2) When news drops, which direction will Gold spike under Beat vs Miss vs In-line?
      3) How big are recent news spikes based on real historical bars?
    """
    now = datetime.now(timezone.utc)

    # 1. Pick target or next HIGH-impact upcoming event ONLY
    if target_event is not None:
        next_event = target_event
    else:
        upcoming = (
            db.query(EconomicEvent)
            .filter(
                EconomicEvent.event_time >= now,
                EconomicEvent.impact_level == "HIGH",
            )
            .order_by(EconomicEvent.event_time.asc())
            .limit(20)
            .all()
        )
        next_event = upcoming[0] if upcoming else None

    # 2. Crowd Positioning BEFORE News: Big Players vs Public Traders (excluding Chart Analysts)
    cot = db.query(InstitutionalPosition).order_by(desc(InstitutionalPosition.report_date)).first()
    etfs = db.query(ETFFlow).order_by(desc(ETFFlow.as_of_date)).limit(4).all()
    posts = (
        db.query(SocialPost)
        .filter(SocialPost.is_filtered_spam == False, SocialPost.author_type == "retail")  # noqa: E712
        .order_by(desc(SocialPost.published_at))
        .limit(80)
        .all()
    )
    tech = (
        db.query(TechnicalIndicator)
        .filter(TechnicalIndicator.symbol == "XAUUSD")
        .order_by(desc(TechnicalIndicator.calculated_at))
        .first()
    )
    latest_news = (
        db.query(NewsArticle)
        .filter(NewsArticle.importance_level == "HIGH")
        .order_by(desc(NewsArticle.published_at))
        .limit(20)
        .all()
    )
    pred_5m = (
        db.query(AIPrediction)
        .filter(AIPrediction.timeframe == "5m")
        .order_by(desc(AIPrediction.created_at))
        .first()
    )

    # Big players breakdown
    mm_net = cot.managed_money_net if cot else None
    wk_chg = cot.weekly_change_mm_net if cot else None
    etf_in = sum(1 for e in etfs if e.flow_direction == "INFLOW")
    etf_out = sum(1 for e in etfs if e.flow_direction == "OUTFLOW")

    if mm_net is not None:
        if mm_net > 0 and (wk_chg is None or wk_chg >= 0) and etf_in >= etf_out:
            bp_action = "BUY"
            bp_desc = f"Hedge funds hold {mm_net:,.0f} net BUY contracts (+{wk_chg or 0:,.0f} w/w) with {etf_in} ETF inflows."
        elif mm_net > 0:
            bp_action = "WAIT"
            bp_desc = (
                f"Hedge funds still hold {mm_net:,.0f} net BUY contracts, but trimmed {wk_chg or 0:+,.0f} this week "
                f"with {etf_out} Gold ETF outflow signals."
            )
        else:
            bp_action = "SELL"
            bp_desc = f"Hedge funds are net SHORT ({mm_net:,.0f} contracts) with ETF outflows."
    else:
        bp_action = "WAIT"
        bp_desc = "CFTC big-player report not synced yet."

    # Public / Internet crowd breakdown
    total_posts = len(posts)
    crowd_buy = sum(1 for p in posts if p.sentiment and "BULL" in p.sentiment.classification)
    crowd_sell = sum(1 for p in posts if p.sentiment and "BEAR" in p.sentiment.classification)
    crowd_wait = max(0, total_posts - crowd_buy - crowd_sell)
    crowd_buy_pct = round((crowd_buy / total_posts) * 100.0, 1) if total_posts else 0.0
    crowd_sell_pct = round((crowd_sell / total_posts) * 100.0, 1) if total_posts else 0.0
    crowd_wait_pct = round(max(0.0, 100.0 - crowd_buy_pct - crowd_sell_pct), 1) if total_posts else 0.0

    if crowd_buy_pct > crowd_sell_pct + 12:
        crowd_action = "BUY"
    elif crowd_sell_pct > crowd_buy_pct + 12:
        crowd_action = "SELL"
    else:
        crowd_action = "WAIT"

    # Squeeze / Trap warning when public crowd is one-sided
    squeeze_warning = None
    if total_posts >= 5:
        if crowd_sell_pct >= 55 and (mm_net or 0) > 0:
            squeeze_warning = (
                f"SHORT-SQUEEZE ALERT: {crowd_sell_pct:.0f}% of public/chart traders are on SELL while Big Funds remain net LONG ({mm_net:,.0f}). "
                "If US news comes soft/dovish, Gold can spike sharply UP as sellers get trapped."
            )
        elif crowd_buy_pct >= 55:
            squeeze_warning = (
                f"LONG-SQUEEZE ALERT: {crowd_buy_pct:.0f}% of public/chart traders are crowded on BUY. "
                "If US news comes hot/hawkish, Gold can drop sharply as buyers liquidate."
            )

    # Pre-news immediate price pressure (last 1h / 5m)
    scalp_action = "WAIT"
    if pred_5m:
        d = pred_5m.direction.upper()
        scalp_action = "BUY" if "BULL" in d else ("SELL" if "BEAR" in d else "WAIT")
    elif tech:
        scalp_action = "BUY" if tech.structure_bias == "BULLISH" else ("SELL" if tech.structure_bias == "BEARISH" else "WAIT")

    # 3. Historical Realized News Spike Volatility from DB (HIGH impact ONLY)
    past_events = (
        db.query(EconomicEvent)
        .filter(
            EconomicEvent.impact_level == "HIGH",
            (EconomicEvent.event_time < now) | (EconomicEvent.actual_value.isnot(None)),
        )
        .order_by(desc(EconomicEvent.event_time))
        .limit(25)
        .all()
    )
    past_moves: List[Dict[str, Any]] = []
    abs_moves: List[float] = []
    for ev in past_events:
        mv = _compute_event_gold_move(db, ev.event_time)
        if mv is not None:
            abs_moves.append(abs(mv))
        past_moves.append(
            {
                "id": ev.id,
                "title": ev.title,
                "country": ev.country,
                "impact_level": ev.impact_level,
                "event_time": ev.event_time.isoformat(),
                "actual_value": ev.actual_value,
                "forecast_value": ev.forecast_value,
                "previous_value": ev.previous_value,
                "surprise_direction": ev.surprise_direction,
                "gold_move_usd": mv,
            }
        )

    avg_spike_usd = round(sum(abs_moves) / len(abs_moves), 2) if abs_moves else (
        round(tech.atr_14 * 0.9, 2) if (tech and tech.atr_14) else None
    )
    max_spike_usd = round(max(abs_moves), 2) if abs_moves else (
        round(tech.atr_14 * 1.8, 2) if (tech and tech.atr_14) else None
    )

    # 4. News Spike Playbook for the next event
    if next_event:
        triggers = _build_event_trigger_rules(next_event)
        spike_playbook = {
            "event_title": next_event.title,
            "country": next_event.country,
            "currency": next_event.currency,
            "impact_level": next_event.impact_level,
            "event_time": next_event.event_time.isoformat(),
            "forecast": next_event.forecast_value,
            "previous": next_event.previous_value,
            "spike_up_rule": triggers["spike_up_rule"],
            "spike_down_rule": triggers["spike_down_rule"],
            "whipsaw_rule": "If number is In-Line or mixed, Gold often spikes BOTH UP & DOWN first (liquidity sweep) before choosing direction — wait for 5m/15m candle close.",
        }
    else:
        spike_playbook = None

    # News headline sentiment count
    bull_news = sum(1 for a in latest_news if a.sentiment and "BULL" in a.sentiment.gold_bias)
    bear_news = sum(1 for a in latest_news if a.sentiment and "BEAR" in a.sentiment.gold_bias)

    return {
        "crowd_positioning": {
            "total_analyzed_posts": total_posts,
            "crowd_buy_pct": crowd_buy_pct,
            "crowd_sell_pct": crowd_sell_pct,
            "crowd_wait_pct": crowd_wait_pct,
            "crowd_action": crowd_action,
            "crowd_buy_count": crowd_buy,
            "crowd_sell_count": crowd_sell,
            "big_players_action": bp_action,
            "big_players_summary": bp_desc,
            "scalp_momentum_action": scalp_action,
            "news_headline_bull": bull_news,
            "news_headline_bear": bear_news,
            "squeeze_warning": squeeze_warning,
        },
        "spike_playbook": spike_playbook,
        "volatility_stats": {
            "avg_news_spike_usd": avg_spike_usd,
            "max_news_spike_usd": max_spike_usd,
            "current_1h_atr": tech.atr_14 if tech else None,
            "sample_events": len(abs_moves),
        },
        "recent_news_reactions": past_moves[:8],
    }
