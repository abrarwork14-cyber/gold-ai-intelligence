from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.ai_engine.quant_models import get_training_metadata, train_and_calibrate_models
from app.analysis.technical import compute_technical_snapshot
from app.data_sources.base import ensure_data_source_catalog
from app.data_sources.calendar_data import sync_economic_calendar
from app.data_sources.institutional_data import (
    generate_institutional_report,
    sync_institutional_all,
)
from app.data_sources.market_data import (
    get_candles,
    get_dollar_strength,
    get_gold_day_stats,
    get_latest_quotes,
    get_major_pairs_mood,
    refresh_live_pulse,
    sync_market_data,
)
from app.data_sources.news_data import sync_news_feeds
from app.data_sources.social_data import get_sentiment_summary, sync_social_sentiment
from app.database.session import get_db
from app.models.entities import (
    AIPrediction,
    CentralBankData,
    CommunityPollVote,
    DataSourceStatus,
    ETFFlow,
    EconomicEvent,
    GroupSignalEntry,
    InstitutionalPosition,
    MarketPrice,
    NewsArticle,
    Notification,
    ResearchReport,
    SocialPost,
    TechnicalIndicator,
    UserSettings,
)
from app.notifications.alerts import create_notification
from app.intelligence.group_polls import (
    add_group_signal,
    build_community_polls_summary,
    sync_all_public_channels,
    sync_public_telegram_channel,
)
from app.intelligence.news_spike import (
    build_event_intelligence,
    build_news_spike_intelligence,
)
from app.prediction.ensemble import (
    _serialize_prediction,
    compute_performance_report,
    evaluate_matured_predictions,
    generate_ensemble_prediction,
)
from app.reports.generator import generate_research_report

router = APIRouter(prefix="/api")


@router.get("/health")
def health_check():
    return {
        "status": "ok",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "independent_mode": True,
        "broker_execution": "disabled",
    }


def build_overview_payload(db: Session) -> Dict[str, Any]:
    quotes = get_latest_quotes(db)
    latest_pred = db.query(AIPrediction).order_by(desc(AIPrediction.created_at)).first()
    latest_tech = (
        db.query(TechnicalIndicator)
        .filter(TechnicalIndicator.symbol == "XAUUSD")
        .order_by(desc(TechnicalIndicator.calculated_at))
        .first()
    )
    latest_news = (
        db.query(NewsArticle)
        .order_by(desc(NewsArticle.published_at))
        .limit(6)
        .all()
    )
    upcoming_events = (
        db.query(EconomicEvent)
        .filter(EconomicEvent.event_time >= datetime.now(timezone.utc))
        .order_by(EconomicEvent.event_time)
        .limit(6)
        .all()
    )
    inst = db.query(InstitutionalPosition).order_by(desc(InstitutionalPosition.report_date)).first()
    sent_sum = get_sentiment_summary(db)

    # Charts
    candles_1h = get_candles(db, "XAUUSD", "1h", 180)
    candles_4h = get_candles(db, "XAUUSD", "4h", 120)
    candles_1d = get_candles(db, "XAUUSD", "1d", 180)

    dxy_series = [
        {"time": c["time"], "value": c["close"]} for c in get_candles(db, "DX-Y.NYB", "1d", 120)
    ]
    yield_series = [
        {"time": c["time"], "value": c["close"]} for c in get_candles(db, "^TNX", "1d", 120)
    ]

    posts_hist = (
        db.query(SocialPost)
        .filter(SocialPost.is_filtered_spam == False)  # noqa: E712
        .order_by(SocialPost.published_at.asc())
        .limit(120)
        .all()
    )
    sent_history = [
        {"time": int(p.published_at.timestamp()), "value": p.sentiment.sentiment_score}
        for p in posts_hist
        if p.sentiment
    ]

    preds_hist = db.query(AIPrediction).order_by(AIPrediction.created_at.asc()).limit(100).all()
    pred_history = [
        {
            "time": int(p.created_at.timestamp()),
            "bull": p.bullish_probability if p.bullish_probability is not None else 0.5,
            "bear": p.bearish_probability if p.bearish_probability is not None else 0.5,
        }
        for p in preds_hist
    ]

    return {
        "quotes": quotes,
        "latest_prediction": _serialize_prediction(latest_pred) if latest_pred else None,
        "technical": (
            {
                "structure_bias": latest_tech.structure_bias,
                "rsi_14": latest_tech.rsi_14,
                "atr_14": latest_tech.atr_14,
                "pdh": latest_tech.pdh,
                "pdl": latest_tech.pdl,
            }
            if latest_tech
            else None
        ),
        "latest_news": [
            {
                "id": a.id,
                "headline": a.headline,
                "source": a.source,
                "source_url": a.source_url,
                "published_at": a.published_at.isoformat(),
                "gold_bias": a.sentiment.gold_bias if a.sentiment else "NEUTRAL",
            }
            for a in latest_news
        ],
        "upcoming_events": [
            {
                "id": e.id,
                "title": e.title,
                "impact_level": e.impact_level,
                "event_time": e.event_time.isoformat(),
                "forecast_value": e.forecast_value,
                "previous_value": e.previous_value,
            }
            for e in upcoming_events
        ],
        "institutional_summary": (
            {
                "report_date": inst.report_date.isoformat(),
                "managed_money_net": inst.managed_money_net,
                "weekly_change_mm_net": inst.weekly_change_mm_net,
                "long_short_ratio": inst.long_short_ratio,
                "bias": inst.bias,
            }
            if inst
            else None
        ),
        "sentiment_summary": {
            "total_posts": sent_sum["total_posts"],
            "retail_bullish_pct": sent_sum["bullish_pct"],
            "retail_bearish_pct": sent_sum["bearish_pct"],
            "analyst_bias": sent_sum["retail_bias"],
        },
        "charts": {
            "1h": candles_1h,
            "4h": candles_4h,
            "1d": candles_1d,
            "dxy_series": dxy_series,
            "yield_series": yield_series,
            "sentiment_history": sent_history,
            "prediction_history": pred_history,
        },
    }


@router.get("/overview")
def get_overview(db: Session = Depends(get_db)):
    return build_overview_payload(db)


@router.get("/market/quotes")
def market_quotes(db: Session = Depends(get_db)):
    return {"quotes": get_latest_quotes(db)}


@router.get("/market/candles")
def market_candles(
    symbol: str = "XAUUSD",
    timeframe: str = "1h",
    limit: int = Query(200, ge=10, le=1000),
    db: Session = Depends(get_db),
):
    return {"symbol": symbol, "timeframe": timeframe, "candles": get_candles(db, symbol, timeframe, limit)}


@router.post("/market/sync")
def sync_market(db: Session = Depends(get_db)):
    res = sync_market_data(db)
    compute_technical_snapshot(db, "XAUUSD", "1h")
    return res


@router.get("/technical")
def get_technical(timeframe: str = "1h", db: Session = Depends(get_db)):
    snap = compute_technical_snapshot(db, "XAUUSD", timeframe)
    return {"technical": snap}


@router.get("/predictions")
def list_predictions(timeframe: Optional[str] = None, db: Session = Depends(get_db)):
    q = db.query(AIPrediction)
    if timeframe:
        q = q.filter(AIPrediction.timeframe == timeframe)
    rows = q.order_by(desc(AIPrediction.created_at)).limit(50).all()
    return {
        "predictions": [_serialize_prediction(p) for p in rows],
        "training_summary": get_training_metadata(),
    }


@router.post("/predictions/generate")
def run_prediction(timeframe: str = "1h", db: Session = Depends(get_db)):
    prev = db.query(AIPrediction).filter(AIPrediction.timeframe == timeframe).order_by(desc(AIPrediction.created_at)).first()
    pred = generate_ensemble_prediction(db, timeframe)
    if prev and prev.direction != pred.direction and pred.direction != "NO_PREDICTION":
        create_notification(
            db,
            "bias_change",
            f"Gold AI Bias Shift ({timeframe.upper()}): {prev.direction} → {pred.direction}",
            f"Ensemble model shifted directional bias at reference price ${pred.reference_price or 0:,.2f}.",
            severity="WARNING",
        )
    return {"prediction": _serialize_prediction(pred)}


@router.post("/predictions/train")
def train_models(db: Session = Depends(get_db)):
    return train_and_calibrate_models(db)


@router.post("/predictions/evaluate")
def evaluate_predictions(db: Session = Depends(get_db)):
    return evaluate_matured_predictions(db)


@router.get("/performance")
def get_performance(db: Session = Depends(get_db)):
    return compute_performance_report(db)


@router.get("/news")
def get_news(
    category: Optional[str] = None,
    bias: Optional[str] = None,
    limit: int = Query(60, ge=1, le=200),
    db: Session = Depends(get_db),
):
    q = db.query(NewsArticle)
    if category:
        q = q.filter(NewsArticle.category == category)
    if bias:
        q = q.join(NewsArticle.sentiment).filter_by(gold_bias=bias)
    rows = q.order_by(desc(NewsArticle.published_at)).limit(limit).all()
    return {
        "articles": [
            {
                "id": a.id,
                "headline": a.headline,
                "summary": a.summary,
                "source": a.source,
                "source_url": a.source_url,
                "category": a.category,
                "claim_type": a.claim_type,
                "published_at": a.published_at.isoformat(),
                "affected_instruments": a.affected_instruments or [],
                "important_facts": a.important_facts or [],
                "importance_level": a.importance_level,
                "is_conflicting": a.is_conflicting,
                "duplicate_group_id": a.duplicate_group_id,
                "gold_bias": a.sentiment.gold_bias if a.sentiment else "NEUTRAL",
                "usd_impact": a.sentiment.usd_impact if a.sentiment else "NEUTRAL",
                "sentiment_score": a.sentiment.sentiment_score if a.sentiment else 0.0,
                "confidence": a.sentiment.confidence if a.sentiment else 0.0,
                "rationale": a.sentiment.rationale if a.sentiment else "",
            }
            for a in rows
        ]
    }


@router.post("/news/sync")
def sync_news(db: Session = Depends(get_db)):
    return sync_news_feeds(db)


@router.get("/calendar")
def get_calendar(impact: Optional[str] = None, db: Session = Depends(get_db)):
    q = db.query(EconomicEvent)
    if impact:
        q = q.filter(EconomicEvent.impact_level == impact.upper())
    rows = q.order_by(EconomicEvent.event_time.asc()).limit(100).all()
    return {
        "events": [
            {
                "id": e.id,
                "title": e.title,
                "country": e.country,
                "currency": e.currency,
                "category": e.category,
                "event_time": e.event_time.isoformat(),
                "impact_level": e.impact_level,
                "previous_value": e.previous_value,
                "forecast_value": e.forecast_value,
                "actual_value": e.actual_value,
                "surprise": e.surprise,
                "surprise_direction": e.surprise_direction,
                "source": e.source,
                "source_url": e.source_url,
                "data_quality": e.data_quality,
            }
            for e in rows
        ]
    }


@router.post("/calendar/sync")
def sync_calendar(db: Session = Depends(get_db)):
    return sync_economic_calendar(db)


@router.get("/calendar/{event_id}/analysis")
def get_event_analysis(event_id: int, db: Session = Depends(get_db)):
    ev = db.query(EconomicEvent).filter(EconomicEvent.id == event_id).first()
    if not ev:
        raise HTTPException(status_code=404, detail="Economic event not found")
    return {
        "id": ev.id,
        "title": ev.title,
        "pre_event_scenarios": ev.pre_event_scenarios,
        "post_event_analysis": ev.post_event_analysis,
    }


@router.get("/institutional")
def get_institutional(db: Session = Depends(get_db)):
    cftc = (
        db.query(InstitutionalPosition)
        .order_by(desc(InstitutionalPosition.report_date))
        .limit(52)
        .all()
    )
    etfs = db.query(ETFFlow).order_by(desc(ETFFlow.as_of_date)).limit(20).all()
    cbs = db.query(CentralBankData).order_by(desc(CentralBankData.reported_date)).limit(20).all()
    return {
        "cftc_positions": [
            {
                "report_date": c.report_date.isoformat(),
                "release_date": c.release_date.isoformat() if c.release_date else None,
                "commodity": c.commodity,
                "managed_money_long": c.managed_money_long,
                "managed_money_short": c.managed_money_short,
                "managed_money_net": c.managed_money_net,
                "commercial_long": c.commercial_long,
                "commercial_short": c.commercial_short,
                "commercial_net": c.commercial_net,
                "non_commercial_long": c.non_commercial_long,
                "non_commercial_short": c.non_commercial_short,
                "non_commercial_net": c.non_commercial_net,
                "open_interest": c.open_interest,
                "weekly_change_mm_net": c.weekly_change_mm_net,
                "long_short_ratio": c.long_short_ratio,
                "crowding_percentile": c.crowding_percentile,
                "bias": c.bias,
                "source": c.source,
                "source_url": c.source_url,
                "data_quality": c.data_quality,
            }
            for c in cftc
        ],
        "etf_flows": [
            {
                "ticker": e.ticker,
                "fund_name": e.fund_name,
                "as_of_date": e.as_of_date.isoformat(),
                "close_price": e.close_price,
                "volume": e.volume,
                "dollar_volume": e.dollar_volume,
                "estimated_flow_usd_m": e.estimated_flow_usd_m,
                "holdings_tonnes": e.holdings_tonnes,
                "holdings_change_tonnes": e.holdings_change_tonnes,
                "flow_direction": e.flow_direction,
                "source": e.source,
                "source_url": e.source_url,
                "data_quality": e.data_quality,
            }
            for e in etfs
        ],
        "central_banks": [
            {
                "country": cb.country,
                "central_bank": cb.central_bank,
                "period": cb.period,
                "reported_date": cb.reported_date.isoformat(),
                "net_purchase_tonnes": cb.net_purchase_tonnes,
                "total_reserves_tonnes": cb.total_reserves_tonnes,
                "pct_of_reserves": cb.pct_of_reserves,
                "action": cb.action,
                "summary": cb.summary,
                "source": cb.source,
                "source_url": cb.source_url,
                "data_quality": cb.data_quality,
            }
            for cb in cbs
        ],
        "report": generate_institutional_report(db),
    }


@router.post("/institutional/sync")
def sync_institutional(db: Session = Depends(get_db)):
    return sync_institutional_all(db)


@router.get("/sentiment")
def get_sentiment(platform: Optional[str] = None, db: Session = Depends(get_db)):
    q = db.query(SocialPost).filter(SocialPost.is_filtered_spam == False)  # noqa: E712
    if platform:
        q = q.filter(SocialPost.platform == platform)
    posts = q.order_by(desc(SocialPost.published_at)).limit(80).all()
    return {
        "posts": [
            {
                "id": p.id,
                "platform": p.platform,
                "author": p.author,
                "author_type": p.author_type,
                "title": p.title,
                "content": p.content,
                "source_url": p.source_url,
                "published_at": p.published_at.isoformat(),
                "engagement_score": p.engagement_score,
                "classification": p.sentiment.classification if p.sentiment else "NEUTRAL",
                "narrative_tags": p.sentiment.narrative_tags if p.sentiment else [],
                "emotion_flags": p.sentiment.emotion_flags if p.sentiment else [],
                "sentiment_score": p.sentiment.sentiment_score if p.sentiment else 0.0,
                "confidence": p.sentiment.confidence if p.sentiment else 0.0,
            }
            for p in posts
        ],
        "summary": get_sentiment_summary(db),
    }


@router.post("/sentiment/sync")
def sync_sentiment(db: Session = Depends(get_db)):
    return sync_social_sentiment(db)


@router.get("/reports")
def list_reports(db: Session = Depends(get_db)):
    rows = db.query(ResearchReport).order_by(desc(ResearchReport.created_at)).limit(30).all()
    return {
        "reports": [
            {
                "id": r.id,
                "report_type": r.report_type,
                "title": r.title,
                "created_at": r.created_at.isoformat(),
                "direction_bias": r.direction_bias,
                "executive_summary": r.executive_summary,
                "sections": r.sections,
                "source_references": r.source_references or [],
                "markdown_path": r.markdown_path,
            }
            for r in rows
        ]
    }


@router.post("/reports/generate")
def create_report(report_type: str = "daily_outlook", db: Session = Depends(get_db)):
    r = generate_research_report(db, report_type)
    return {
        "report": {
            "id": r.id,
            "report_type": r.report_type,
            "title": r.title,
            "created_at": r.created_at.isoformat(),
            "direction_bias": r.direction_bias,
            "executive_summary": r.executive_summary,
            "sections": r.sections,
            "source_references": r.source_references or [],
            "markdown_path": r.markdown_path,
        }
    }


@router.get("/sources")
def list_data_sources(db: Session = Depends(get_db)):
    ensure_data_source_catalog(db)
    rows = db.query(DataSourceStatus).order_by(DataSourceStatus.category, DataSourceStatus.source_name).all()
    return {
        "sources": [
            {
                "source_name": s.source_name,
                "category": s.category,
                "provider_type": s.provider_type,
                "is_configured": s.is_configured,
                "status": s.status,
                "freshness": s.freshness,
                "last_success_at": s.last_success_at.isoformat() if s.last_success_at else None,
                "last_attempt_at": s.last_attempt_at.isoformat() if s.last_attempt_at else None,
                "last_error": s.last_error,
                "rate_limit_status": s.rate_limit_status,
                "limitations": s.limitations,
                "docs_url": s.docs_url,
            }
            for s in rows
        ]
    }


@router.post("/sources/check")
def check_sources(db: Session = Depends(get_db)):
    ensure_data_source_catalog(db)
    sync_market_data(db)
    sync_news_feeds(db)
    sync_economic_calendar(db)
    sync_institutional_all(db)
    sync_social_sentiment(db)
    return list_data_sources(db)


@router.get("/notifications")
def list_notifications(db: Session = Depends(get_db)):
    rows = db.query(Notification).order_by(desc(Notification.created_at)).limit(40).all()
    return {
        "notifications": [
            {
                "id": n.id,
                "created_at": n.created_at.isoformat(),
                "event_type": n.event_type,
                "severity": n.severity,
                "title": n.title,
                "message": n.message,
                "channel": n.channel,
                "is_read": n.is_read,
            }
            for n in rows
        ]
    }


@router.post("/notifications/read-all")
def mark_all_read(db: Session = Depends(get_db)):
    db.query(Notification).filter(Notification.is_read == False).update({"is_read": True})  # noqa: E712
    db.commit()
    return {"status": "ok"}


@router.get("/settings")
def get_user_settings(db: Session = Depends(get_db)):
    row = db.query(UserSettings).filter(UserSettings.key == "preferences").first()
    if not row:
        return {
            "timezone": "UTC",
            "theme": "dark",
            "alerts_enabled": True,
            "telegram_enabled": False,
            "email_enabled": False,
            "high_impact_minutes_before": 60,
        }
    return row.value


@router.put("/settings")
def update_user_settings(payload: Dict[str, Any], db: Session = Depends(get_db)):
    row = db.query(UserSettings).filter(UserSettings.key == "preferences").first()
    if not row:
        row = UserSettings(key="preferences", value=payload)
        db.add(row)
    else:
        merged = dict(row.value or {})
        merged.update(payload)
        row.value = merged
    db.commit()
    return row.value


@router.post("/sync/all")
def sync_everything(db: Session = Depends(get_db)):
    ensure_data_source_catalog(db)
    m = sync_market_data(db)
    t = compute_technical_snapshot(db, "XAUUSD", "1h")
    n = sync_news_feeds(db)
    c = sync_economic_calendar(db)
    i = sync_institutional_all(db)
    s = sync_social_sentiment(db)
    sync_all_public_channels(db)
    e = evaluate_matured_predictions(db)
    for tf in ("5m", "15m", "30m", "1h", "4h", "1d"):
        generate_ensemble_prediction(db, tf)
    pred = db.query(AIPrediction).filter(AIPrediction.timeframe == "1h").order_by(desc(AIPrediction.created_at)).first()
    create_notification(
        db,
        "system_sync",
        "Intelligence Synchronization Complete",
        f"Market rows: {m.get('total_rows', 0)}, News added: {n.get('added', 0)}, Calendar: {c.get('upserted', 0)}, Bias: {pred.direction if pred else 'N/A'}.",
        severity="INFO",
    )
    return {
        "market": m,
        "technical_computed": t is not None,
        "news": n,
        "calendar": c,
        "institutional": i,
        "sentiment": s,
        "evaluated": e,
        "latest_prediction_id": pred.id if pred else None,
    }


def _to_buy_sell(direction: Optional[str]) -> str:
    d = (direction or "NEUTRAL").upper()
    if "BULL" in d or d == "INFLOW" or d == "BUY":
        return "BUY"
    if "BEAR" in d or d == "OUTFLOW" or d == "SELL":
        return "SELL"
    return "WAIT"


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


@router.get("/live-pulse")
def get_live_pulse(timeframe: str = "5m", db: Session = Depends(get_db)):
    refresh_live_pulse(db, ttl_seconds=15)
    quotes = get_latest_quotes(db)
    tf_key = timeframe if timeframe in ("1m", "5m", "15m", "30m", "1h", "4h", "1d") else "5m"
    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "quotes": quotes,
        "gold_today": get_gold_day_stats(db),
        "dollar_today": get_dollar_strength(db),
        "major_pairs_mood": get_major_pairs_mood(db),
        "latest_candles": get_candles(db, "XAUUSD", tf_key, 180),
    }


@router.get("/simple-dashboard")
def get_simple_dashboard(
    timeframe: str = "1h",
    event_id: Optional[int] = None,
    db: Session = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    ensure_data_source_catalog(db)

    pred_tf = "5m" if timeframe == "1m" else timeframe

    quotes_list = get_latest_quotes(db)
    quotes = {q["symbol"]: q for q in quotes_list}
    xau = quotes.get("XAUUSD", {})
    dxy = quotes.get("DX-Y.NYB", {})
    us10y = quotes.get("^TNX", {})
    real_y = quotes.get("DFII10", {})
    silver = quotes.get("SI=F", {})

    latest_tech = (
        db.query(TechnicalIndicator)
        .filter(TechnicalIndicator.symbol == "XAUUSD")
        .order_by(desc(TechnicalIndicator.calculated_at))
        .first()
    )

    # Prediction for requested timeframe (fallback to latest)
    pred = (
        db.query(AIPrediction)
        .filter(AIPrediction.timeframe == pred_tf)
        .order_by(desc(AIPrediction.created_at))
        .first()
    ) or db.query(AIPrediction).order_by(desc(AIPrediction.created_at)).first()

    # Auto-generate missing horizon if market bars exist so all 6 timeframes always have predictions
    if pred is None or (pred.timeframe != pred_tf and pred_tf in ("5m", "15m", "30m", "1h", "4h", "1d")):
        try:
            pred = generate_ensemble_prediction(db, pred_tf)
        except Exception:
            pass

    # All-timeframe multi-horizon snapshot
    multi_horizon = []
    for tf in ("5m", "15m", "30m", "1h", "4h", "1d"):
        p_tf = (
            db.query(AIPrediction)
            .filter(AIPrediction.timeframe == tf)
            .order_by(desc(AIPrediction.created_at))
            .first()
        )
        if not p_tf and xau.get("price") is not None:
            try:
                p_tf = generate_ensemble_prediction(db, tf)
            except Exception:
                p_tf = None
        multi_horizon.append(
            {
                "timeframe": tf,
                "signal": _to_buy_sell(p_tf.direction) if p_tf else "WAIT",
                "confidence_pct": round(p_tf.confidence_score * 100, 1)
                if (p_tf and p_tf.confidence_score is not None)
                else None,
                "bullish_prob_pct": round(p_tf.bullish_probability * 100, 1)
                if (p_tf and p_tf.bullish_probability is not None)
                else None,
                "bearish_prob_pct": round(p_tf.bearish_probability * 100, 1)
                if (p_tf and p_tf.bearish_probability is not None)
                else None,
            }
        )

    comp = (pred.component_outputs if pred else {}) or {}

    # 1. Big Players (CFTC COT + ETFs + Central Banks)
    cot = db.query(InstitutionalPosition).order_by(desc(InstitutionalPosition.report_date)).first()
    etfs = db.query(ETFFlow).order_by(desc(ETFFlow.as_of_date)).limit(4).all()
    cbs = db.query(CentralBankData).order_by(desc(CentralBankData.reported_date)).limit(3).all()
    if cot:
        mm_net = cot.managed_money_net or 0
        wk = cot.weekly_change_mm_net
        wk_str = f" ({wk:+,.0f} this week)" if wk is not None else ""
        etf_in = sum(1 for e in etfs if e.flow_direction == "INFLOW")
        etf_out = sum(1 for e in etfs if e.flow_direction == "OUTFLOW")
        if mm_net > 0 and (wk is None or wk >= 0) and etf_in >= etf_out:
            big_players_signal = "BUY"
        elif mm_net > 0:
            big_players_signal = "WAIT"
        else:
            big_players_signal = "SELL"
        big_players_summary = (
            f"Holding {mm_net:,.0f} net BUY contracts on Gold{wk_str}, while Gold ETFs had {etf_in} inflow vs {etf_out} outflow days."
            + (f" Central banks: {cbs[0].country} ({cbs[0].action})." if cbs else "")
        )
    else:
        big_players_signal = "WAIT"
        big_players_summary = "CFTC big-player data has not been synced yet."

    # 2. News & Economic Forecast (ALL currencies & impacts for calendar/feed; fresh 6h Gold catalysts for AI bias)
    news_rows = (
        db.query(NewsArticle)
        .order_by(desc(NewsArticle.published_at))
        .limit(60)
        .all()
    )
    cutoff_6h = now - timedelta(hours=6)
    fresh_news = [
        n
        for n in news_rows
        if (n.published_at.replace(tzinfo=timezone.utc) if n.published_at.tzinfo is None else n.published_at) >= cutoff_6h
    ]
    fresh_bull = sum(1 for n in fresh_news if n.sentiment and "BULL" in n.sentiment.gold_bias)
    fresh_bear = sum(1 for n in fresh_news if n.sentiment and "BEAR" in n.sentiment.gold_bias)

    upcoming_events = (
        db.query(EconomicEvent)
        .filter(EconomicEvent.event_time >= now)
        .order_by(EconomicEvent.event_time.asc())
        .limit(200)
        .all()
    )
    high_upcoming = [e for e in upcoming_events if e.impact_level == "HIGH"]
    selected_event = None
    if event_id is not None:
        selected_event = next((e for e in upcoming_events if e.id == event_id), None)
        if selected_event is None:
            selected_event = db.query(EconomicEvent).filter(EconomicEvent.id == event_id).first()
    featured_event = selected_event or (high_upcoming[0] if high_upcoming else (upcoming_events[0] if upcoming_events else None))
    imminent_event = any(
        abs(
            ((e.event_time.replace(tzinfo=timezone.utc) if e.event_time.tzinfo is None else e.event_time) - now).total_seconds()
        ) <= 3 * 3600
        for e in upcoming_events[:5]
    )

    if fresh_bull > fresh_bear + 1:
        news_signal = "BUY"
        news_summary = f"Fresh Gold/Macro articles (last 6h): {fresh_bull} bullish vs {fresh_bear} bearish for Gold."
    elif fresh_bear > fresh_bull + 1:
        news_signal = "SELL"
        news_summary = f"Fresh Gold/Macro articles (last 6h): {fresh_bear} bearish (strong USD / hawkish Fed) vs {fresh_bull} bullish."
    else:
        news_signal = "WAIT"
        news_summary = (
            ("Major macro release window active — wait for release reaction. " if imminent_event else "No one-sided breaking news catalyst right now. ")
            + (
                f"Next high-impact event: {featured_event.title}."
                if featured_event
                else "Check calendar tabs below."
            )
        )

    # 3. Public Traders / Retail Mood (Chart Analysts / TradingView removed per user request)
    sent_sum = get_sentiment_summary(db)
    social_posts = (
        db.query(SocialPost)
        .filter(SocialPost.is_filtered_spam == False, SocialPost.author_type == "retail")  # noqa: E712
        .order_by(desc(SocialPost.published_at))
        .limit(30)
        .all()
    )
    retail_posts = list(social_posts)

    if retail_posts:
        r_bull = sum(1 for p in retail_posts if p.sentiment and "BULL" in p.sentiment.classification)
        r_bear = sum(1 for p in retail_posts if p.sentiment and "BEAR" in p.sentiment.classification)
        awam_signal = "BUY" if r_bull > r_bear + 1 else ("SELL" if r_bear > r_bull + 1 else "WAIT")
        awam_summary = f"Public traders: {r_bull} bullish vs {r_bear} bearish posts ({sent_sum['crowd_state']})."
    else:
        awam_signal = "WAIT"
        awam_summary = "Public forum feed currently offline — using Big Banks, Headlines & AI Model."

    # 4. Platform AI / Gold Price Model (plain everyday summary)
    quant_comp = comp.get("quantitative_ai", {})
    platform_signal = _to_buy_sell(quant_comp.get("direction") or (latest_tech.structure_bias if latest_tech else "NEUTRAL"))
    if pred and pred.bullish_probability is not None and pred.bearish_probability is not None:
        platform_summary = (
            f"Price trend & AI model sees {pred.bullish_probability * 100:.1f}% chance UP vs "
            f"{pred.bearish_probability * 100:.1f}% chance DOWN."
        )
    else:
        platform_summary = quant_comp.get("summary") or "Click Refresh to compute Gold price & trend signals."

    # Overall Plain Summary
    hero_action = _to_buy_sell(pred.direction if pred else "NEUTRAL")
    xau_p = xau.get("price")

    if pred and pred.direction != "NO_PREDICTION":
        plain_summary = (
            f"Overall Gold (XAUUSD) signal is {hero_action}"
            + (f" at ${xau_p:,.2f}" if xau_p else "")
            + f". Big Banks: {big_players_signal} • News: {news_signal} • Public: {awam_signal} • AI Model: {platform_signal}."
        )
    else:
        plain_summary = "Click Refresh to load live Gold prices, news, and big-player data."

    # Automatic AI Research Poll (4 clean pillars — zero manual input)
    group_signals_list = [
        big_players_signal,
        news_signal,
        awam_signal,
        platform_signal,
    ]
    buy_votes = sum(1 for s in group_signals_list if s == "BUY")
    sell_votes = sum(1 for s in group_signals_list if s == "SELL")
    wait_votes = sum(1 for s in group_signals_list if s == "WAIT")

    # Weighted continuous score from calibrated ML + 4 research pillars
    ml_bull = pred.bullish_probability if (pred and pred.bullish_probability is not None) else (0.6 if hero_action == "BUY" else (0.4 if hero_action == "SELL" else 0.5))
    ml_bear = pred.bearish_probability if (pred and pred.bearish_probability is not None) else (1.0 - ml_bull)
    poll_buy_score = ml_bull * 0.45 + (buy_votes / 4.0) * 0.55
    poll_sell_score = ml_bear * 0.45 + (sell_votes / 4.0) * 0.55
    poll_wait_score = max(0.08, 1.0 - poll_buy_score - poll_sell_score)
    norm_total = poll_buy_score + poll_sell_score + poll_wait_score
    auto_buy_pct = round((poll_buy_score / norm_total) * 100.0, 1)
    auto_sell_pct = round((poll_sell_score / norm_total) * 100.0, 1)
    auto_wait_pct = round(max(0.0, 100.0 - auto_buy_pct - auto_sell_pct), 1)
    auto_verdict = "BUY" if auto_buy_pct > auto_sell_pct + 5 else ("SELL" if auto_sell_pct > auto_buy_pct + 5 else "WAIT")

    what_can_happen = (
        f"{buy_votes} of 4 sources point BUY, {sell_votes} point SELL, {wait_votes} say WAIT. "
        + (
            "Short-term pressure leans DOWN, unless USD weakens or upcoming news surprises softer."
            if auto_verdict == "SELL"
            else (
                "Momentum & research favor Gold moving UP, unless USD/yields surge."
                if auto_verdict == "BUY"
                else "Sources are split — wait for upcoming high-impact news or a clear breakout."
            )
        )
    )

    # Past News / Released Macro Events (ALL currencies & impacts)
    past_events = (
        db.query(EconomicEvent)
        .filter((EconomicEvent.event_time < now) | (EconomicEvent.actual_value.isnot(None)))
        .order_by(desc(EconomicEvent.event_time))
        .limit(150)
        .all()
    )

    # Track record & reports
    perf = compute_performance_report(db)
    latest_report = db.query(ResearchReport).order_by(desc(ResearchReport.created_at)).first()
    sources = db.query(DataSourceStatus).order_by(DataSourceStatus.category).all()
    healthy_sources = sum(1 for s in sources if s.status == "HEALTHY")

    # Build quick-select list: 1 primary HIGH event per currency/hour release cluster + next USD HIGH events
    quick_high = []
    seen_clusters = set()
    for e in high_upcoming:
        cluster_key = ((e.currency or e.country or "USD").upper(), e.event_time.strftime("%Y-%m-%d-%H"))
        if cluster_key in seen_clusters:
            continue
        seen_clusters.add(cluster_key)
        quick_high.append(e)
        if len(quick_high) >= 6:
            break
    seen_ids = {e.id for e in quick_high}
    for e in [ev for ev in high_upcoming if (ev.currency or "").upper() == "USD"]:
        cluster_key = ("USD", e.event_time.strftime("%Y-%m-%d-%H"))
        if e.id not in seen_ids and cluster_key not in seen_clusters:
            quick_high.append(e)
            seen_ids.add(e.id)
            seen_clusters.add(cluster_key)
            if len(quick_high) >= 8:
                break
    quick_high.sort(key=lambda e: e.event_time)

    return {
        "hero_signal": {
            "action": hero_action,
            "raw_direction": pred.direction if pred else "NO_PREDICTION",
            "timeframe": pred.timeframe if pred else timeframe,
            "confidence_pct": round(pred.confidence_score * 100, 1)
            if (pred and pred.confidence_score is not None)
            else None,
            "bullish_prob_pct": round(pred.bullish_probability * 100, 1)
            if (pred and pred.bullish_probability is not None)
            else None,
            "bearish_prob_pct": round(pred.bearish_probability * 100, 1)
            if (pred and pred.bearish_probability is not None)
            else None,
            "model_status": pred.model_status if pred else "insufficient_data",
            "reference_price": pred.reference_price if pred else xau_p,
            "updated_at": pred.created_at.isoformat() if pred else None,
            "plain_summary": plain_summary,
            "why_points": (pred.supporting_factors if pred else []) or [],
            "risk_points": ((pred.contradicting_factors or []) + (pred.upcoming_risks or []))[:4]
            if pred
            else [],
            "multi_horizon": multi_horizon,
        },
        "market_strip": {
            "xauusd": xau,
            "dxy": dxy,
            "us10y": us10y,
            "real_yield": real_y,
            "silver": silver,
            "technical": {
                "trend": latest_tech.structure_bias if latest_tech else "N/A",
                "rsi": latest_tech.rsi_14 if latest_tech else None,
                "atr": latest_tech.atr_14 if latest_tech else None,
                "support": latest_tech.support_levels[:2] if latest_tech else [],
                "resistance": latest_tech.resistance_levels[:2] if latest_tech else [],
                "pdh": latest_tech.pdh if latest_tech else None,
                "pdl": latest_tech.pdl if latest_tech else None,
            },
        },
        "predictions_by_group": [
            {
                "id": "big_players",
                "title": "Big Players & Institutions",
                "subtitle": "CFTC Hedge Funds, Gold ETFs & Central Banks",
                "signal": big_players_signal,
                "summary": big_players_summary,
            },
            {
                "id": "news_forecast",
                "title": "News & Economic Forecast",
                "subtitle": "Breaking Headlines & Macro Calendar",
                "signal": news_signal,
                "summary": news_summary,
            },
            {
                "id": "awam_retail",
                "title": "Public Traders",
                "subtitle": "Retail Crowd Mood",
                "signal": awam_signal,
                "summary": awam_summary,
            },
            {
                "id": "platform_ai",
                "title": "Gold Price AI Model",
                "subtitle": "Trend & Probability",
                "signal": platform_signal,
                "summary": platform_summary,
            },
        ],
        "news_center": {
            "current_news": [
                {
                    "id": a.id,
                    "headline": a.headline,
                    "source": a.source,
                    "source_url": a.source_url,
                    "published_at": a.published_at.isoformat(),
                    "signal": _to_buy_sell(a.sentiment.gold_bias if a.sentiment else "NEUTRAL"),
                    "gold_bias": a.sentiment.gold_bias if a.sentiment else "NEUTRAL",
                    "rationale": a.sentiment.rationale if a.sentiment else "",
                    "claim_type": a.claim_type,
                    "importance": a.importance_level,
                }
                for a in news_rows
            ],
            "upcoming_news": [
                {
                    "id": e.id,
                    "title": e.title,
                    "country": e.country,
                    "currency": e.currency,
                    "event_time": e.event_time.isoformat(),
                    "impact_level": e.impact_level,
                    "previous_value": e.previous_value,
                    "forecast_value": e.forecast_value,
                    "bullish_scenario": (e.pre_event_scenarios or {}).get("bullish_scenario"),
                    "bearish_scenario": (e.pre_event_scenarios or {}).get("bearish_scenario"),
                }
                for e in upcoming_events
            ],
            "past_news": [
                {
                    "id": e.id,
                    "title": e.title,
                    "country": e.country,
                    "currency": e.currency,
                    "event_time": e.event_time.isoformat(),
                    "impact_level": e.impact_level,
                    "previous_value": e.previous_value,
                    "forecast_value": e.forecast_value,
                    "actual_value": e.actual_value,
                    "surprise_direction": e.surprise_direction,
                    "gold_move_usd": _compute_event_gold_move(db, e.event_time),
                    "summary": (e.post_event_analysis or {}).get("summary"),
                }
                for e in past_events
            ],
        },
        "next_high_impact_event": build_event_intelligence(db, featured_event),
        "upcoming_high_events": [
            {
                "id": e.id,
                "title": e.title,
                "country": e.country,
                "currency": e.currency,
                "event_time": e.event_time.isoformat(),
                "forecast_value": e.forecast_value,
                "previous_value": e.previous_value,
            }
            for e in quick_high
        ],
        "news_spike": build_news_spike_intelligence(db, target_event=featured_event),
        "auto_research_poll": {
            "verdict": auto_verdict,
            "buy_pct": auto_buy_pct,
            "sell_pct": auto_sell_pct,
            "wait_pct": auto_wait_pct,
            "buy_votes": buy_votes,
            "sell_votes": sell_votes,
            "wait_votes": wait_votes,
            "what_can_happen": what_can_happen,
        },
        "community_polls": build_community_polls_summary(db),
        "gold_today": get_gold_day_stats(db),
        "dollar_today": get_dollar_strength(db),
        "major_pairs_mood": get_major_pairs_mood(db, gold_signal=auto_verdict, gold_summary=platform_summary),
        "internet_and_platform": {
            "trending_topics": sent_sum.get("dominant_topics", []),
            "crowd_state": sent_sum.get("crowd_state", "BALANCED"),
            "bullish_pct": sent_sum.get("bullish_pct", 0),
            "bearish_pct": sent_sum.get("bearish_pct", 0),
            "top_bullish_arguments": sent_sum.get("top_bullish_arguments", []),
            "top_bearish_arguments": sent_sum.get("top_bearish_arguments", []),
            "posts": [
                {
                    "id": p.id,
                    "platform": p.platform,
                    "author": p.author,
                    "title": p.title or p.content[:120],
                    "source_url": p.source_url,
                    "published_at": p.published_at.isoformat(),
                    "signal": _to_buy_sell(p.sentiment.classification if p.sentiment else "NEUTRAL"),
                }
                for p in social_posts[:12]
            ],
            "track_record": perf["metrics"],
            "latest_report_summary": latest_report.executive_summary if latest_report else None,
            "sources_healthy": healthy_sources,
            "sources_total": len(sources),
            "sources": [
                {
                    "name": s.source_name,
                    "category": s.category,
                    "status": s.status,
                    "freshness": s.freshness,
                    "last_error": s.last_error,
                }
                for s in sources
            ],
        },
        "charts": {
            "1m": get_candles(db, "XAUUSD", "1m", 180),
            "5m": get_candles(db, "XAUUSD", "5m", 180),
            "15m": get_candles(db, "XAUUSD", "15m", 180),
            "30m": get_candles(db, "XAUUSD", "30m", 160),
            "1h": get_candles(db, "XAUUSD", "1h", 180),
            "4h": get_candles(db, "XAUUSD", "4h", 120),
            "1d": get_candles(db, "XAUUSD", "1d", 180),
        },
    }


@router.post("/polls/vote")
def cast_community_vote(payload: Dict[str, Any], db: Session = Depends(get_db)):
    vote = str(payload.get("vote") or "WAIT").upper()
    if vote not in ("BUY", "SELL", "WAIT"):
        raise HTTPException(status_code=400, detail="Vote must be BUY, SELL, or WAIT.")
    tf = str(payload.get("timeframe") or "1h")
    label = str(payload.get("voter_label") or "Trader")[:64]
    row = CommunityPollVote(timeframe=tf, vote=vote, voter_label=label)
    db.add(row)
    db.commit()
    return {"status": "ok", "community_polls": build_community_polls_summary(db)}


@router.post("/group-signals")
def create_group_signal(payload: Dict[str, Any], db: Session = Depends(get_db)):
    platform = str(payload.get("platform") or "telegram")
    group_name = str(payload.get("group_name") or "")
    entry_type = str(payload.get("entry_type") or "signal")
    raw_text = str(payload.get("raw_text") or "")
    direction = payload.get("direction")
    buy_pct = payload.get("buy_pct")
    sell_pct = payload.get("sell_pct")
    source_url = payload.get("source_url")

    entry = add_group_signal(
        db=db,
        platform=platform,
        group_name=group_name,
        entry_type=entry_type,
        raw_text=raw_text,
        direction=str(direction) if direction else None,
        buy_pct=float(buy_pct) if buy_pct is not None and buy_pct != "" else None,
        sell_pct=float(sell_pct) if sell_pct is not None and sell_pct != "" else None,
        source_url=str(source_url) if source_url else None,
    )
    return {
        "status": "ok",
        "entry_id": entry.id,
        "direction": entry.direction,
        "ai_summary": entry.ai_summary,
        "community_polls": build_community_polls_summary(db),
    }


@router.delete("/group-signals/{entry_id}")
def delete_group_signal(entry_id: int, db: Session = Depends(get_db)):
    row = db.query(GroupSignalEntry).filter(GroupSignalEntry.id == entry_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Group signal not found.")
    db.delete(row)
    db.commit()
    return {"status": "ok", "community_polls": build_community_polls_summary(db)}


@router.post("/public-channels")
def add_public_channel(payload: Dict[str, Any], db: Session = Depends(get_db)):
    username = str(payload.get("username") or "").strip()
    if not username:
        raise HTTPException(status_code=400, detail="Public Telegram channel username is required.")
    try:
        res = sync_public_telegram_channel(db, username)
        return {"result": res, "community_polls": build_community_polls_summary(db)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


