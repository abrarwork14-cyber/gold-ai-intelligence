from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import joblib
import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, brier_score_loss
from sklearn.model_selection import TimeSeriesSplit
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import Pipeline
from sqlalchemy import asc
from sqlalchemy.orm import Session
from xgboost import XGBClassifier
from lightgbm import LGBMClassifier

from app.config import BASE_DIR
from app.models.entities import MarketPrice
from app.utils.logger import logger

MODEL_DIR = BASE_DIR / "ml_models" / "saved_models"
MODEL_DIR.mkdir(parents=True, exist_ok=True)
META_PATH = MODEL_DIR / "training_metadata.json"

FEATURE_COLS = [
    "ret_1",
    "ret_3",
    "ret_6",
    "ret_12",
    "rsi_14",
    "macd_hist_norm",
    "atr_pct",
    "dist_ema20",
    "dist_ema50",
    "hl_range_pct",
    "dxy_ret_1",
    "tnx_diff_1",
]


def _load_aligned_dataset(db: Session, timeframe: str = "1h") -> pd.DataFrame:
    gold_rows = (
        db.query(MarketPrice)
        .filter(MarketPrice.symbol == "XAUUSD", MarketPrice.timeframe == timeframe)
        .order_by(asc(MarketPrice.timestamp))
        .all()
    )
    if len(gold_rows) < 120:
        gold_rows = (
            db.query(MarketPrice)
            .filter(MarketPrice.symbol == "XAUUSD", MarketPrice.timeframe == "1d")
            .order_by(asc(MarketPrice.timestamp))
            .all()
        )
    if len(gold_rows) < 120:
        return pd.DataFrame()

    df = pd.DataFrame(
        [
            {
                "timestamp": r.timestamp,
                "open": r.open,
                "high": r.high,
                "low": r.low,
                "close": r.close,
            }
            for r in gold_rows
        ]
    ).sort_values("timestamp")

    # Align DXY & TNX strictly backward-in-time (merge_asof direction='backward' -> zero look-ahead)
    dxy_rows = (
        db.query(MarketPrice)
        .filter(MarketPrice.symbol == "DX-Y.NYB", MarketPrice.timeframe == timeframe)
        .order_by(asc(MarketPrice.timestamp))
        .all()
    ) or (
        db.query(MarketPrice)
        .filter(MarketPrice.symbol == "DX-Y.NYB", MarketPrice.timeframe == "1d")
        .order_by(asc(MarketPrice.timestamp))
        .all()
    )
    if dxy_rows:
        dxy_df = pd.DataFrame(
            [{"timestamp": r.timestamp, "dxy_close": r.close} for r in dxy_rows]
        ).sort_values("timestamp")
        df = pd.merge_asof(df, dxy_df, on="timestamp", direction="backward")
    else:
        df["dxy_close"] = np.nan

    tnx_rows = (
        db.query(MarketPrice)
        .filter(MarketPrice.symbol == "^TNX", MarketPrice.timeframe == timeframe)
        .order_by(asc(MarketPrice.timestamp))
        .all()
    ) or (
        db.query(MarketPrice)
        .filter(MarketPrice.symbol == "^TNX", MarketPrice.timeframe == "1d")
        .order_by(asc(MarketPrice.timestamp))
        .all()
    )
    if tnx_rows:
        tnx_df = pd.DataFrame(
            [{"timestamp": r.timestamp, "tnx_close": r.close} for r in tnx_rows]
        ).sort_values("timestamp")
        df = pd.merge_asof(df, tnx_df, on="timestamp", direction="backward")
    else:
        df["tnx_close"] = np.nan

    # Technical features strictly using past/current values
    c = df["close"]
    df["ret_1"] = c.pct_change(1)
    df["ret_3"] = c.pct_change(3)
    df["ret_6"] = c.pct_change(6)
    df["ret_12"] = c.pct_change(12)

    delta = c.diff()
    gain = delta.clip(lower=0.0).ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()
    loss = (-delta).clip(lower=0.0).ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()
    rs = gain / loss.replace(0.0, np.nan)
    df["rsi_14"] = (100.0 - 100.0 / (1.0 + rs)) / 100.0

    ema12 = c.ewm(span=12, adjust=False).mean()
    ema26 = c.ewm(span=26, adjust=False).mean()
    macd = ema12 - ema26
    sig = macd.ewm(span=9, adjust=False).mean()
    df["macd_hist_norm"] = (macd - sig) / c.replace(0.0, np.nan)

    prev_c = c.shift(1)
    tr = pd.concat(
        [df["high"] - df["low"], (df["high"] - prev_c).abs(), (df["low"] - prev_c).abs()],
        axis=1,
    ).max(axis=1)
    atr = tr.ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()
    df["atr_pct"] = atr / c.replace(0.0, np.nan)

    ema20 = c.ewm(span=20, adjust=False).mean()
    ema50 = c.ewm(span=50, adjust=False).mean()
    df["dist_ema20"] = (c - ema20) / ema20.replace(0.0, np.nan)
    df["dist_ema50"] = (c - ema50) / ema50.replace(0.0, np.nan)
    df["hl_range_pct"] = (df["high"] - df["low"]) / c.replace(0.0, np.nan)

    df["dxy_ret_1"] = df["dxy_close"].pct_change(1).fillna(0.0)
    df["tnx_diff_1"] = df["tnx_close"].diff(1).fillna(0.0)

    # Target: forward 1-bar direction (1 if next close > current close, else 0)
    df["fwd_ret"] = c.shift(-1) / c - 1.0
    df["target"] = (df["fwd_ret"] > 0.0).astype(int)
    return df


def train_and_calibrate_models(db: Session) -> Dict[str, Any]:
    df = _load_aligned_dataset(db, "1h")
    if df.empty or len(df) < 120:
        return {
            "status": "insufficient_data",
            "message": "Need at least 120 historical Gold bars to run chronological train/test & probability calibration.",
            "total_samples": len(df),
        }

    clean = df.dropna(subset=FEATURE_COLS + ["fwd_ret"]).copy()
    if len(clean) < 100:
        return {
            "status": "insufficient_data",
            "message": f"Only {len(clean)} clean feature rows available; need >= 100.",
            "total_samples": len(clean),
        }

    X = clean[FEATURE_COLS].values
    y = clean["target"].values

    # Strict chronological 80/20 split (no shuffling, zero leakage)
    split_idx = int(len(clean) * 0.8)
    X_train, X_test = X[:split_idx], X[split_idx:]
    y_train, y_test = y[:split_idx], y[split_idx:]

    tscv = TimeSeriesSplit(n_splits=3)

    candidates = {
        "logistic_regression": Pipeline(
            [("scaler", StandardScaler()), ("clf", LogisticRegression(max_iter=500))]
        ),
        "random_forest": RandomForestClassifier(
            n_estimators=120, max_depth=4, min_samples_leaf=8, random_state=42
        ),
        "xgboost": XGBClassifier(
            n_estimators=100,
            max_depth=3,
            learning_rate=0.05,
            subsample=0.8,
            colsample_bytree=0.8,
            eval_metric="logloss",
            random_state=42,
        ),
        "lightgbm": LGBMClassifier(
            n_estimators=100,
            max_depth=3,
            learning_rate=0.05,
            num_leaves=8,
            min_child_samples=12,
            verbose=-1,
            random_state=42,
        ),
    }

    metrics_summary: Dict[str, Any] = {}
    for name, base_est in candidates.items():
        try:
            calibrated = CalibratedClassifierCV(estimator=base_est, method="sigmoid", cv=tscv)
            calibrated.fit(X_train, y_train)
            probs = calibrated.predict_proba(X_test)[:, 1]
            preds = (probs >= 0.5).astype(int)
            acc = float(accuracy_score(y_test, preds))
            brier = float(brier_score_loss(y_test, probs))
            joblib.dump(calibrated, MODEL_DIR / f"{name}.joblib")
            metrics_summary[name] = {
                "accuracy": round(acc, 4),
                "brier_score": round(brier, 4),
                "test_samples": len(y_test),
                "train_samples": len(y_train),
            }
        except Exception as exc:
            logger.warning(f"Training {name} failed: {exc}")

    metadata = {
        "status": "calibrated" if metrics_summary else "failed",
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "total_samples": len(clean),
        "train_samples": len(y_train),
        "test_samples": len(y_test),
        "features": FEATURE_COLS,
        "models": metrics_summary,
    }
    META_PATH.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    return metadata


def get_training_metadata() -> Optional[Dict[str, Any]]:
    if META_PATH.exists():
        try:
            return json.loads(META_PATH.read_text(encoding="utf-8"))
        except Exception:
            return None
    return None


def predict_quant_ensemble(db: Session, timeframe: str = "1h") -> Dict[str, Any]:
    df = _load_aligned_dataset(db, timeframe)
    if df.empty or len(df) < 40:
        return {
            "available": False,
            "model_status": "insufficient_data",
            "sample_size": len(df),
            "bullish_prob": None,
            "bearish_prob": None,
            "score": 0.0,
            "direction": "NO_PREDICTION",
            "summary": "Insufficient historical market bars for quantitative inference.",
        }

    latest_row = df.dropna(subset=FEATURE_COLS).tail(1)
    if latest_row.empty:
        return {
            "available": False,
            "model_status": "insufficient_data",
            "sample_size": len(df),
            "bullish_prob": None,
            "bearish_prob": None,
            "score": 0.0,
            "direction": "NO_PREDICTION",
            "summary": "Latest feature vector contains missing values.",
        }

    X_live = latest_row[FEATURE_COLS].values
    meta = get_training_metadata()

    model_probs: Dict[str, float] = {}
    if meta and meta.get("models"):
        for name in meta["models"].keys():
            m_path = MODEL_DIR / f"{name}.joblib"
            if m_path.exists():
                try:
                    clf = joblib.load(m_path)
                    p_up = float(clf.predict_proba(X_live)[0, 1])
                    model_probs[name] = p_up
                except Exception as exc:
                    logger.warning(f"Inference error for {name}: {exc}")

    if model_probs:
        avg_up = float(np.mean(list(model_probs.values())))
        avg_down = 1.0 - avg_up
        score = (avg_up - 0.5) * 2.0  # -1..+1
        direction = "BULLISH" if avg_up >= 0.53 else ("BEARISH" if avg_up <= 0.47 else "NEUTRAL")
        return {
            "available": True,
            "model_status": "calibrated_ml_ensemble",
            "sample_size": meta.get("total_samples", len(df)),
            "bullish_prob": round(avg_up, 4),
            "bearish_prob": round(avg_down, 4),
            "score": round(score, 4),
            "direction": direction,
            "model_breakdown": {k: round(v, 4) for k, v in model_probs.items()},
            "summary": f"Calibrated 4-model ML ensemble ({', '.join(model_probs.keys())}) predicts P(Up)={avg_up*100:.1f}%.",
        }

    # Preliminary rule-based quantitative score (explicitly NOT labeled calibrated ML)
    row = latest_row.iloc[0]
    rule_score = 0.0
    if row["dist_ema20"] > 0:
        rule_score += 0.25
    else:
        rule_score -= 0.25
    if row["dist_ema50"] > 0:
        rule_score += 0.25
    else:
        rule_score -= 0.25
    if row["macd_hist_norm"] > 0:
        rule_score += 0.2
    else:
        rule_score -= 0.2
    if row["dxy_ret_1"] < 0:
        rule_score += 0.15
    elif row["dxy_ret_1"] > 0:
        rule_score -= 0.15

    direction = "BULLISH" if rule_score >= 0.2 else ("BEARISH" if rule_score <= -0.2 else "NEUTRAL")
    return {
        "available": True,
        "model_status": "preliminary_rule_based",
        "sample_size": len(df),
        "bullish_prob": None,
        "bearish_prob": None,
        "score": round(rule_score, 4),
        "direction": direction,
        "summary": "Preliminary trend/momentum rule signal (ML calibration not yet trained).",
    }
