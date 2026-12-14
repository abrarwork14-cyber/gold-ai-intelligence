from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List
import numpy as np
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.ai_engine.quant_models import predict_quant_ensemble
from app.models.entities import (
    AIPrediction,
    EconomicEvent,
    InstitutionalPosition,
    ETFFlow,
    MarketPrice,
    NewsArticle,
    PredictionResult,
    SocialPost,
)

TIMEFRAME_MINUTES = {
    "5m": 5,
    "15m": 15,
    "30m": 30,
    "1h": 60,
    "4h": 240,
    "1d": 1440,
}


def _compute_news_ai(db: Session) -> Dict[str, Any]:
    cutoff = datetime.now(timezone.utc) - timedelta(hours=48)
    articles = (
        db.query(NewsArticle)
        .filter(NewsArticle.published_at >= cutoff)
        .order_by(desc(NewsArticle.published_at))
        .limit(40)
        .all()
    )
    if not articles:
        return {"score": 0.0, "direction": "NEUTRAL", "weight": 0.25, "count": 0, "summary": "No recent news indexed."}

    scores = [a.sentiment.sentiment_score for a in articles if a.sentiment]
    if not scores:
        return {"score": 0.0, "direction": "NEUTRAL", "weight": 0.25, "count": len(articles), "summary": "Articles lack sentiment scores."}

    avg_s = float(np.mean(scores))
    direction = "BULLISH" if avg_s >= 0.12 else ("BEARISH" if avg_s <= -0.12 else "NEUTRAL")
    conflicts = sum(1 for a in articles if a.is_conflicting)
    return {
        "score": round(avg_s, 3),
        "direction": direction,
        "weight": 0.25,
        "count": len(articles),
        "conflicts": conflicts,
        "summary": f"{len(articles)} recent articles (mean score {avg_s:+.2f}); {conflicts} conflicting items.",
    }


def _compute_sentiment_ai(db: Session) -> Dict[str, Any]:
    cutoff = datetime.now(timezone.utc) - timedelta(hours=72)
    posts = (
        db.query(SocialPost)
        .filter(SocialPost.is_filtered_spam == False, SocialPost.published_at >= cutoff)  # noqa: E712
        .order_by(desc(SocialPost.published_at))
        .limit(100)
        .all()
    )
    if not posts:
        return {"score": 0.0, "direction": "NEUTRAL", "weight": 0.15, "count": 0, "summary": "No recent public social posts indexed."}

    scores = [p.sentiment.sentiment_score for p in posts if p.sentiment]
    avg_s = float(np.mean(scores)) if scores else 0.0
    direction = "BULLISH" if avg_s >= 0.12 else ("BEARISH" if avg_s <= -0.12 else "NEUTRAL")
    return {
        "score": round(avg_s, 3),
        "direction": direction,
        "weight": 0.15,
        "count": len(posts),
        "summary": f"{len(posts)} filtered posts (mean score {avg_s:+.2f}).",
    }


def _compute_institutional_ai(db: Session) -> Dict[str, Any]:
    latest = (
        db.query(InstitutionalPosition)
        .order_by(desc(InstitutionalPosition.report_date))
        .first()
    )
    etfs = db.query(ETFFlow).order_by(desc(ETFFlow.as_of_date)).limit(4).all()
    if not latest:
        return {"score": 0.0, "direction": "NEUTRAL", "weight": 0.20, "summary": "No CFTC COT data cached."}

    score = 0.0
    if latest.managed_money_net is not None:
        if latest.managed_money_net > 100000:
            score += 0.3
        elif latest.managed_money_net > 0:
            score += 0.15
        elif latest.managed_money_net < 0:
            score -= 0.3

    if latest.weekly_change_mm_net is not None:
        if latest.weekly_change_mm_net > 5000:
            score += 0.25
        elif latest.weekly_change_mm_net < -5000:
            score -= 0.25

    if etfs:
        net_in = sum(1 for e in etfs if e.flow_direction == "INFLOW") - sum(
            1 for e in etfs if e.flow_direction == "OUTFLOW"
        )
        score += max(-0.25, min(0.25, net_in * 0.08))

    score = max(-1.0, min(1.0, score))
    direction = "BULLISH" if score >= 0.15 else ("BEARISH" if score <= -0.15 else "NEUTRAL")
    return {
        "score": round(score, 3),
        "direction": direction,
        "weight": 0.20,
        "summary": f"MM Net {latest.managed_money_net or 0:,.0f} (w/w {latest.weekly_change_mm_net or 0:+,.0f}); crowding {latest.crowding_percentile or 0:.0f}%ile.",
    }


def generate_ensemble_prediction(db: Session, timeframe: str = "1h") -> AIPrediction:
    tf = timeframe if timeframe in TIMEFRAME_MINUTES else "1h"
    latest_bar = (
        db.query(MarketPrice)
        .filter(MarketPrice.symbol == "XAUUSD", MarketPrice.timeframe.in_([tf, "1h", "1d"]))
        .order_by(desc(MarketPrice.timestamp))
        .first()
    )
    ref_price = latest_bar.close if latest_bar else None

    quant = predict_quant_ensemble(db, tf)
    news_ai = _compute_news_ai(db)
    sent_ai = _compute_sentiment_ai(db)
    inst_ai = _compute_institutional_ai(db)

    upcoming_events = (
        db.query(EconomicEvent)
        .filter(
            EconomicEvent.event_time >= datetime.now(timezone.utc),
            EconomicEvent.event_time <= datetime.now(timezone.utc) + timedelta(hours=48),
            EconomicEvent.impact_level == "HIGH",
        )
        .order_by(EconomicEvent.event_time)
        .limit(5)
        .all()
    )

    if not quant["available"] or ref_price is None:
        pred = AIPrediction(
            symbol="XAUUSD",
            timeframe=tf,
            direction="NO_PREDICTION",
            bullish_probability=None,
            bearish_probability=None,
            neutral_probability=None,
            confidence_score=None,
            model_status="insufficient_data",
            model_version="ensemble_v1",
            sample_size=quant.get("sample_size", 0),
            reference_price=ref_price,
            target_eval_time=datetime.now(timezone.utc) + timedelta(minutes=TIMEFRAME_MINUTES[tf]),
            component_outputs={
                "quantitative_ai": {**quant, "weight": 0.40},
                "news_ai": news_ai,
                "institutional_ai": inst_ai,
                "sentiment_ai": sent_ai,
            },
            supporting_factors=[],
            contradicting_factors=[],
            upcoming_risks=[f"{e.title} ({e.event_time.strftime('%Y-%m-%d %H:%M UTC')})" for e in upcoming_events],
            invalidation_conditions=["Requires synchronized XAUUSD price history before issuing a directional forecast."],
            limitations="Insufficient historical OHLCV bars to compute quantitative features or calibrated probabilities.",
        )
        db.add(pred)
        db.commit()
        db.refresh(pred)
        return pred

    # Weighted blend of normalized directional scores (-1..+1)
    q_weight = 0.40
    composite_score = (
        quant["score"] * q_weight
        + news_ai["score"] * news_ai["weight"]
        + inst_ai["score"] * inst_ai["weight"]
        + sent_ai["score"] * sent_ai["weight"]
    )

    model_status = quant["model_status"]

    # Probabilities are ONLY emitted when quantitative ML calibration is trained!
    bull_prob = None
    bear_prob = None
    neut_prob = None
    conf_score = None

    if model_status == "calibrated_ml_ensemble" and quant["bullish_prob"] is not None:
        # Calibrated ML probability adjusted smoothly by bounded macro/news evidence (±0.08 max)
        macro_adj = (
            news_ai["score"] * news_ai["weight"]
            + inst_ai["score"] * inst_ai["weight"]
            + sent_ai["score"] * sent_ai["weight"]
        )
        raw_bull = max(0.05, min(0.95, quant["bullish_prob"] + macro_adj * 0.12))
        raw_bear = 1.0 - raw_bull
        # Allocate neutral probability band based on proximity to 0.50
        edge = abs(raw_bull - 0.5) * 2.0
        neut_prob = round(max(0.05, 0.28 * (1.0 - edge)), 4)
        rem = 1.0 - neut_prob
        bull_prob = round(raw_bull * rem, 4)
        bear_prob = round(raw_bear * rem, 4)
        conf_score = round(max(bull_prob, bear_prob), 4)

        if bull_prob > bear_prob + 0.04:
            direction = "BULLISH"
        elif bear_prob > bull_prob + 0.04:
            direction = "BEARISH"
        else:
            direction = "NEUTRAL"
    else:
        # Preliminary rule-based mode: no invented ML probabilities!
        if composite_score >= 0.12:
            direction = "BULLISH"
        elif composite_score <= -0.12:
            direction = "BEARISH"
        else:
            direction = "NEUTRAL"

    supporting: List[str] = []
    contradicting: List[str] = []

    for label, comp in (
        ("Quantitative Model", quant),
        ("News Intelligence", news_ai),
        ("Institutional COT/ETF", inst_ai),
        ("Social Sentiment", sent_ai),
    ):
        s = comp["score"]
        txt = f"{label}: {comp['summary']}"
        if direction == "BULLISH":
            (supporting if s > 0 else contradicting).append(txt)
        elif direction == "BEARISH":
            (supporting if s < 0 else contradicting).append(txt)
        else:
            (supporting if abs(s) < 0.15 else contradicting).append(txt)

    if news_ai.get("conflicts", 0) > 0:
        contradicting.append(f"{news_ai['conflicts']} conflicting news stories detected across publications.")

    invalidations = [
        f"Sudden reversal in DXY or US 10Y yields during upcoming high-impact macro releases.",
        f"Close beyond opposing structural swing level invalidates {direction} bias for {tf} horizon.",
    ]

    limitations = (
        "Calibrated probabilities derived from chronological walk-forward ML validation blended with macro/news evidence."
        if model_status == "calibrated_ml_ensemble"
        else "PRELIMINARY RULE-BASED ANALYSIS: Quantitative ML models are not yet trained on this dataset; directional bias is heuristic and probabilities are withheld."
    )

    news_ctx = "high_impact_window" if upcoming_events else "standard_session"

    pred = AIPrediction(
        symbol="XAUUSD",
        timeframe=tf,
        direction=direction,
        bullish_probability=bull_prob,
        bearish_probability=bear_prob,
        neutral_probability=neut_prob,
        confidence_score=conf_score,
        model_status=model_status,
        model_version="ensemble_v1",
        sample_size=quant.get("sample_size", 0),
        reference_price=ref_price,
        target_eval_time=datetime.now(timezone.utc) + timedelta(minutes=TIMEFRAME_MINUTES[tf]),
        component_outputs={
            "quantitative_ai": {**quant, "weight": q_weight},
            "news_ai": news_ai,
            "institutional_ai": inst_ai,
            "sentiment_ai": sent_ai,
        },
        supporting_factors=supporting,
        contradicting_factors=contradicting,
        upcoming_risks=[f"{e.title} ({e.event_time.strftime('%Y-%m-%d %H:%M UTC')})" for e in upcoming_events],
        invalidation_conditions=invalidations,
        limitations=limitations,
        news_category_context=news_ctx,
    )
    db.add(pred)
    db.commit()
    db.refresh(pred)
    return pred


def evaluate_matured_predictions(db: Session) -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    open_preds = (
        db.query(AIPrediction)
        .outerjoin(PredictionResult, AIPrediction.id == PredictionResult.prediction_id)
        .filter(
            PredictionResult.id.is_(None),
            AIPrediction.target_eval_time <= now,
            AIPrediction.reference_price.isnot(None),
            AIPrediction.direction != "NO_PREDICTION",
        )
        .all()
    )

    evaluated = 0
    for pred in open_preds:
        bar = (
            db.query(MarketPrice)
            .filter(
                MarketPrice.symbol == "XAUUSD",
                MarketPrice.timestamp >= pred.target_eval_time,
            )
            .order_by(MarketPrice.timestamp.asc())
            .first()
        )
        if not bar:
            continue

        entry = float(pred.reference_price)
        actual = float(bar.close)
        pct = ((actual - entry) / entry) * 100.0 if entry else 0.0

        if pct > 0.03:
            act_dir = "BULLISH"
        elif pct < -0.03:
            act_dir = "BEARISH"
        else:
            act_dir = "NEUTRAL"

        is_correct = pred.direction == act_dir
        brier = None
        if pred.bullish_probability is not None:
            y_up = 1.0 if actual > entry else 0.0
            brier = round((pred.bullish_probability - y_up) ** 2, 5)

        db.add(
            PredictionResult(
                prediction_id=pred.id,
                evaluated_at=now,
                entry_price=entry,
                actual_price=actual,
                price_change_pct=round(pct, 4),
                actual_direction=act_dir,
                is_correct=is_correct,
                brier_score=brier,
                notes=f"Evaluated against {bar.timeframe} bar at {bar.timestamp.isoformat()}",
            )
        )
        evaluated += 1

    db.commit()
    return {"evaluated": evaluated}


def compute_performance_report(db: Session) -> Dict[str, Any]:
    preds = (
        db.query(AIPrediction)
        .order_by(desc(AIPrediction.created_at))
        .limit(250)
        .all()
    )

    evaluated_rows = [p for p in preds if p.result is not None]
    total_count = len(preds)
    eval_count = len(evaluated_rows)

    if eval_count == 0:
        return {
            "metrics": {
                "total_predictions": total_count,
                "evaluated_count": 0,
                "directional_accuracy": None,
                "precision": None,
                "recall": None,
                "f1_score": None,
                "brier_score": None,
            },
            "by_timeframe": {},
            "calibration_buckets": [],
            "history": [_serialize_prediction(p) for p in preds],
        }

    correct = sum(1 for p in evaluated_rows if p.result.is_correct)
    dir_acc = correct / eval_count

    # Bullish/Bearish binary precision/recall/F1 (treating BULLISH as positive class)
    tp = sum(1 for p in evaluated_rows if p.direction == "BULLISH" and p.result.actual_direction == "BULLISH")
    fp = sum(1 for p in evaluated_rows if p.direction == "BULLISH" and p.result.actual_direction != "BULLISH")
    fn = sum(1 for p in evaluated_rows if p.direction != "BULLISH" and p.result.actual_direction == "BULLISH")

    precision = tp / (tp + fp) if (tp + fp) > 0 else None
    recall = tp / (tp + fn) if (tp + fn) > 0 else None
    f1 = (
        (2 * precision * recall) / (precision + recall)
        if (precision is not None and recall is not None and (precision + recall) > 0)
        else None
    )

    briers = [p.result.brier_score for p in evaluated_rows if p.result.brier_score is not None]
    mean_brier = float(np.mean(briers)) if briers else None

    by_tf: Dict[str, Dict[str, Any]] = {}
    for p in preds:
        bucket = by_tf.setdefault(p.timeframe, {"total": 0, "evaluated": 0, "correct": 0, "briers": []})
        bucket["total"] += 1
        if p.result:
            bucket["evaluated"] += 1
            if p.result.is_correct:
                bucket["correct"] += 1
            if p.result.brier_score is not None:
                bucket["briers"].append(p.result.brier_score)

    tf_summary = {
        tf: {
            "total": s["total"],
            "evaluated": s["evaluated"],
            "accuracy": (s["correct"] / s["evaluated"]) if s["evaluated"] > 0 else None,
            "brier_score": float(np.mean(s["briers"])) if s["briers"] else None,
        }
        for tf, s in by_tf.items()
    }

    # Calibration buckets
    cal_buckets = []
    for label, lo, hi in [("50-60%", 0.5, 0.6), ("60-70%", 0.6, 0.7), ("70%+", 0.7, 1.01)]:
        items = [
            p for p in evaluated_rows if p.confidence_score is not None and lo <= p.confidence_score < hi
        ]
        if items:
            cal_buckets.append(
                {
                    "bucket": label,
                    "count": len(items),
                    "avg_confidence": float(np.mean([p.confidence_score for p in items])),
                    "empirical_accuracy": sum(1 for p in items if p.result.is_correct) / len(items),
                }
            )

    return {
        "metrics": {
            "total_predictions": total_count,
            "evaluated_count": eval_count,
            "directional_accuracy": round(dir_acc, 4),
            "precision": round(precision, 4) if precision is not None else None,
            "recall": round(recall, 4) if recall is not None else None,
            "f1_score": round(f1, 4) if f1 is not None else None,
            "brier_score": round(mean_brier, 5) if mean_brier is not None else None,
        },
        "by_timeframe": tf_summary,
        "calibration_buckets": cal_buckets,
        "history": [_serialize_prediction(p) for p in preds],
    }


def _serialize_prediction(p: AIPrediction) -> Dict[str, Any]:
    return {
        "id": p.id,
        "created_at": p.created_at.isoformat(),
        "symbol": p.symbol,
        "timeframe": p.timeframe,
        "direction": p.direction,
        "bullish_probability": p.bullish_probability,
        "bearish_probability": p.bearish_probability,
        "neutral_probability": p.neutral_probability,
        "confidence_score": p.confidence_score,
        "model_status": p.model_status,
        "model_version": p.model_version,
        "sample_size": p.sample_size,
        "reference_price": p.reference_price,
        "target_eval_time": p.target_eval_time.isoformat() if p.target_eval_time else None,
        "component_outputs": p.component_outputs or {},
        "supporting_factors": p.supporting_factors or [],
        "contradicting_factors": p.contradicting_factors or [],
        "upcoming_risks": p.upcoming_risks or [],
        "invalidation_conditions": p.invalidation_conditions or [],
        "limitations": p.limitations,
        "result": (
            {
                "evaluated_at": p.result.evaluated_at.isoformat(),
                "entry_price": p.result.entry_price,
                "actual_price": p.result.actual_price,
                "price_change_pct": p.result.price_change_pct,
                "actual_direction": p.result.actual_direction,
                "is_correct": p.result.is_correct,
                "brier_score": p.result.brier_score,
            }
            if p.result
            else None
        ),
    }
