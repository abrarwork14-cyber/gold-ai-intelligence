from datetime import datetime, timezone
from typing import Any, Dict, List
import numpy as np
import pandas as pd
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.models.entities import MarketPrice, TechnicalIndicator


def _to_df(rows: List[MarketPrice]) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame()
    data = [
        {
            "timestamp": r.timestamp,
            "open": r.open,
            "high": r.high,
            "low": r.low,
            "close": r.close,
            "volume": r.volume or 0.0,
        }
        for r in rows
    ]
    df = pd.DataFrame(data).sort_values("timestamp").reset_index(drop=True)
    return df


def _compute_rsi(series: pd.Series, period: int = 14) -> pd.Series:
    delta = series.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)
    avg_gain = gain.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    return 100.0 - (100.0 / (1.0 + rs))


def _compute_atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    prev_close = df["close"].shift(1)
    tr = pd.concat(
        [
            df["high"] - df["low"],
            (df["high"] - prev_close).abs(),
            (df["low"] - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    return tr.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()


def compute_technical_snapshot(
    db: Session, symbol: str = "XAUUSD", timeframe: str = "1h"
) -> Dict[str, Any] | None:
    rows = (
        db.query(MarketPrice)
        .filter(MarketPrice.symbol == symbol, MarketPrice.timeframe == timeframe)
        .order_by(desc(MarketPrice.timestamp))
        .limit(400)
        .all()
    )
    if len(rows) < 20:
        return None
    rows.reverse()
    df = _to_df(rows)

    close = df["close"]
    rsi_s = _compute_rsi(close, 14)
    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()
    macd_s = ema12 - ema26
    sig_s = macd_s.ewm(span=9, adjust=False).mean()
    hist_s = macd_s - sig_s
    atr_s = _compute_atr(df, 14)

    sma20 = close.rolling(20).mean().iloc[-1] if len(df) >= 20 else None
    sma50 = close.rolling(50).mean().iloc[-1] if len(df) >= 50 else None
    sma200 = close.rolling(200).mean().iloc[-1] if len(df) >= 200 else None
    ema20 = close.ewm(span=20, adjust=False).mean().iloc[-1]
    ema50 = close.ewm(span=50, adjust=False).mean().iloc[-1]

    last_price = float(close.iloc[-1])
    last_atr = float(atr_s.iloc[-1]) if pd.notna(atr_s.iloc[-1]) else (last_price * 0.004)

    # Daily/Weekly H/L from 1d bars
    daily_bars = (
        db.query(MarketPrice)
        .filter(MarketPrice.symbol == symbol, MarketPrice.timeframe == "1d")
        .order_by(desc(MarketPrice.timestamp))
        .limit(10)
        .all()
    )
    pdh = daily_bars[1].high if len(daily_bars) > 1 else (daily_bars[0].high if daily_bars else None)
    pdl = daily_bars[1].low if len(daily_bars) > 1 else (daily_bars[0].low if daily_bars else None)
    pwh = max((b.high for b in daily_bars[1:6]), default=None) if len(daily_bars) > 2 else None
    pwl = min((b.low for b in daily_bars[1:6]), default=None) if len(daily_bars) > 2 else None

    # Swing Highs / Lows (5-bar pivot)
    swing_highs: List[Dict[str, Any]] = []
    swing_lows: List[Dict[str, Any]] = []
    for i in range(2, len(df) - 2):
        h = df["high"].iloc[i]
        l = df["low"].iloc[i]
        if h > df["high"].iloc[i - 1] and h > df["high"].iloc[i - 2] and h > df["high"].iloc[i + 1] and h > df["high"].iloc[i + 2]:
            swing_highs.append({"idx": i, "price": float(h), "ts": df["timestamp"].iloc[i].isoformat()})
        if l < df["low"].iloc[i - 1] and l < df["low"].iloc[i - 2] and l < df["low"].iloc[i + 1] and l < df["low"].iloc[i + 2]:
            swing_lows.append({"idx": i, "price": float(l), "ts": df["timestamp"].iloc[i].isoformat()})

    resistance_levels = sorted({round(s["price"], 2) for s in swing_highs if s["price"] >= last_price})[:4]
    support_levels = sorted({round(s["price"], 2) for s in swing_lows if s["price"] <= last_price}, reverse=True)[:4]

    # BOS / MSS & Liquidity Sweeps over recent bars
    bos_events: List[Dict[str, Any]] = []
    mss_events: List[Dict[str, Any]] = []
    sweeps: List[Dict[str, Any]] = []

    if swing_highs and swing_lows:
        recent_sh = swing_highs[-1]["price"]
        recent_sl = swing_lows[-1]["price"]
        for i in range(max(0, len(df) - 25), len(df)):
            c = float(df["close"].iloc[i])
            h = float(df["high"].iloc[i])
            l = float(df["low"].iloc[i])
            ts = df["timestamp"].iloc[i].isoformat()
            if c > recent_sh:
                bos_events.append({"type": "BOS", "direction": "BULLISH", "level": round(recent_sh, 2), "time": ts})
            elif h > recent_sh and c < recent_sh:
                sweeps.append({"type": "LIQ_SWEEP", "direction": "BEARISH", "level": round(recent_sh, 2), "time": ts})
            if c < recent_sl:
                mss_events.append({"type": "MSS", "direction": "BEARISH", "level": round(recent_sl, 2), "time": ts})
            elif l < recent_sl and c > recent_sl:
                sweeps.append({"type": "LIQ_SWEEP", "direction": "BULLISH", "level": round(recent_sl, 2), "time": ts})

    # Fair Value Gaps (last 60 bars)
    fvg_zones: List[Dict[str, Any]] = []
    start_fvg = max(2, len(df) - 60)
    for i in range(start_fvg, len(df)):
        h_prev2 = float(df["high"].iloc[i - 2])
        l_prev2 = float(df["low"].iloc[i - 2])
        l_curr = float(df["low"].iloc[i])
        h_curr = float(df["high"].iloc[i])
        if l_curr > h_prev2:
            fvg_zones.append({"direction": "BULLISH", "low": round(h_prev2, 2), "high": round(l_curr, 2)})
        elif h_curr < l_prev2:
            fvg_zones.append({"direction": "BEARISH", "low": round(h_curr, 2), "high": round(l_prev2, 2)})

    # Order Blocks (last opposing candle before displacement > 1.5*ATR)
    order_blocks: List[Dict[str, Any]] = []
    for i in range(max(1, len(df) - 50), len(df)):
        body = float(df["close"].iloc[i] - df["open"].iloc[i])
        prev_body = float(df["close"].iloc[i - 1] - df["open"].iloc[i - 1])
        if body > 1.5 * last_atr and prev_body < 0:
            order_blocks.append(
                {
                    "direction": "BULLISH",
                    "low": round(float(df["low"].iloc[i - 1]), 2),
                    "high": round(float(df["high"].iloc[i - 1]), 2),
                }
            )
        elif body < -1.5 * last_atr and prev_body > 0:
            order_blocks.append(
                {
                    "direction": "BEARISH",
                    "low": round(float(df["low"].iloc[i - 1]), 2),
                    "high": round(float(df["high"].iloc[i - 1]), 2),
                }
            )

    # Session Highs / Lows from 1h/15m bars (latest 24h)
    session_bars = (
        db.query(MarketPrice)
        .filter(MarketPrice.symbol == symbol, MarketPrice.timeframe.in_(["15m", "1h"]))
        .order_by(desc(MarketPrice.timestamp))
        .limit(96)
        .all()
    )
    sessions = {
        "asian": {"hours": range(0, 8), "highs": [], "lows": []},
        "london": {"hours": range(7, 16), "highs": [], "lows": []},
        "new_york": {"hours": range(12, 21), "highs": [], "lows": []},
    }
    for sb in session_bars:
        hr = sb.timestamp.hour
        for sname, cfg in sessions.items():
            if hr in cfg["hours"]:
                cfg["highs"].append(sb.high)
                cfg["lows"].append(sb.low)

    session_levels = {
        sname: {
            "high": round(max(cfg["highs"]), 2) if cfg["highs"] else None,
            "low": round(min(cfg["lows"]), 2) if cfg["lows"] else None,
        }
        for sname, cfg in sessions.items()
    }

    # Structure bias
    if last_price > ema20 and ema20 > ema50:
        bias = "BULLISH"
    elif last_price < ema20 and ema20 < ema50:
        bias = "BEARISH"
    else:
        bias = "NEUTRAL"

    snapshot = TechnicalIndicator(
        symbol=symbol,
        timeframe=timeframe,
        calculated_at=datetime.now(timezone.utc),
        price=round(last_price, 2),
        rsi_14=round(float(rsi_s.iloc[-1]), 2) if pd.notna(rsi_s.iloc[-1]) else None,
        macd=round(float(macd_s.iloc[-1]), 4) if pd.notna(macd_s.iloc[-1]) else None,
        macd_signal=round(float(sig_s.iloc[-1]), 4) if pd.notna(sig_s.iloc[-1]) else None,
        macd_hist=round(float(hist_s.iloc[-1]), 4) if pd.notna(hist_s.iloc[-1]) else None,
        atr_14=round(float(atr_s.iloc[-1]), 2) if pd.notna(atr_s.iloc[-1]) else None,
        sma_20=round(float(sma20), 2) if sma20 is not None and pd.notna(sma20) else None,
        sma_50=round(float(sma50), 2) if sma50 is not None and pd.notna(sma50) else None,
        sma_200=round(float(sma200), 2) if sma200 is not None and pd.notna(sma200) else None,
        ema_20=round(float(ema20), 2),
        ema_50=round(float(ema50), 2),
        pdh=round(pdh, 2) if pdh is not None else None,
        pdl=round(pdl, 2) if pdl is not None else None,
        pwh=round(pwh, 2) if pwh is not None else None,
        pwl=round(pwl, 2) if pwl is not None else None,
        support_levels=support_levels,
        resistance_levels=resistance_levels,
        structure_bias=bias,
        bos_events=bos_events[-5:],
        mss_events=mss_events[-5:],
        fvg_zones=fvg_zones[-6:],
        order_blocks=order_blocks[-6:],
        liquidity_sweeps=sweeps[-5:],
        session_levels=session_levels,
    )
    db.add(snapshot)
    db.commit()
    db.refresh(snapshot)

    return {
        "symbol": snapshot.symbol,
        "timeframe": snapshot.timeframe,
        "calculated_at": snapshot.calculated_at.isoformat(),
        "price": snapshot.price,
        "rsi_14": snapshot.rsi_14,
        "macd": snapshot.macd,
        "macd_signal": snapshot.macd_signal,
        "macd_hist": snapshot.macd_hist,
        "atr_14": snapshot.atr_14,
        "sma_20": snapshot.sma_20,
        "sma_50": snapshot.sma_50,
        "sma_200": snapshot.sma_200,
        "ema_20": snapshot.ema_20,
        "ema_50": snapshot.ema_50,
        "pdh": snapshot.pdh,
        "pdl": snapshot.pdl,
        "pwh": snapshot.pwh,
        "pwl": snapshot.pwl,
        "support_levels": snapshot.support_levels,
        "resistance_levels": snapshot.resistance_levels,
        "structure_bias": snapshot.structure_bias,
        "bos_events": snapshot.bos_events,
        "mss_events": snapshot.mss_events,
        "fvg_zones": snapshot.fvg_zones,
        "order_blocks": snapshot.order_blocks,
        "liquidity_sweeps": snapshot.liquidity_sweeps,
        "session_levels": snapshot.session_levels,
    }
