from datetime import datetime, timedelta, timezone
from io import StringIO
from typing import Any, Dict, List, Optional
import pandas as pd
import yfinance as yf
from sqlalchemy import desc
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.config import get_settings
from app.data_sources.base import fetch_with_retry, record_source_status
from app.models.entities import DataSourceStatus, MarketPrice
from app.utils.logger import logger

INSTRUMENT_CONFIG = [
    {
        "symbol": "XAUUSD",
        "yf_ticker": "XAUUSD=X",
        "fallback_yf_ticker": "GC=F",
        "label": "XAUUSD Spot Gold (Proxy)",
        "instrument_type": "spot",
        "note": "OTC spot proxy via XAUUSD=X (no spot volume; delayed public feed)",
    },
    {
        "symbol": "GC=F",
        "yf_ticker": "GC=F",
        "label": "COMEX Gold Futures",
        "instrument_type": "futures",
        "note": "Exchange-traded COMEX futures (volume reflects futures contracts only)",
    },
    {
        "symbol": "DX-Y.NYB",
        "yf_ticker": "DX-Y.NYB",
        "label": "DXY US Dollar Index",
        "instrument_type": "index",
        "note": "ICE US Dollar Index",
    },
    {
        "symbol": "EURUSD=X",
        "yf_ticker": "EURUSD=X",
        "label": "EUR/USD",
        "instrument_type": "fx",
        "note": "Spot FX proxy",
    },
    {
        "symbol": "GBPUSD=X",
        "yf_ticker": "GBPUSD=X",
        "label": "GBP/USD",
        "instrument_type": "fx",
        "note": "Spot FX proxy",
    },
    {
        "symbol": "JPY=X",
        "yf_ticker": "JPY=X",
        "label": "USD/JPY",
        "instrument_type": "fx",
        "note": "Spot FX proxy",
    },
    {
        "symbol": "USDCAD=X",
        "yf_ticker": "USDCAD=X",
        "label": "USD/CAD",
        "instrument_type": "fx",
        "note": "Spot FX proxy",
    },
    {
        "symbol": "AUDUSD=X",
        "yf_ticker": "AUDUSD=X",
        "label": "AUD/USD",
        "instrument_type": "fx",
        "note": "Spot FX proxy",
    },
    {
        "symbol": "USDCHF=X",
        "yf_ticker": "USDCHF=X",
        "label": "USD/CHF",
        "instrument_type": "fx",
        "note": "Spot FX proxy",
    },
    {
        "symbol": "SI=F",
        "yf_ticker": "SI=F",
        "label": "Silver Futures",
        "instrument_type": "futures",
        "note": "COMEX Silver futures",
    },
    {
        "symbol": "^TNX",
        "yf_ticker": "^TNX",
        "label": "US 10Y Treasury Yield",
        "instrument_type": "yield",
        "note": "CBOE 10-Year US Treasury Yield (%)",
    },
]


def _upsert_candles(db: Session, rows: List[Dict[str, Any]]) -> int:
    if not rows:
        return 0
    if db.bind and db.bind.dialect.name == "sqlite":
        stmt = sqlite_insert(MarketPrice).values(rows)
        stmt = stmt.on_conflict_do_update(
            index_elements=["symbol", "timeframe", "timestamp"],
            set_={
                "open": stmt.excluded.open,
                "high": stmt.excluded.high,
                "low": stmt.excluded.low,
                "close": stmt.excluded.close,
                "volume": stmt.excluded.volume,
                "data_quality": stmt.excluded.data_quality,
                "source": stmt.excluded.source,
                "source_symbol": stmt.excluded.source_symbol,
            },
        )
        db.execute(stmt)
        db.commit()
        return len(rows)

    count = 0
    for r in rows:
        existing = (
            db.query(MarketPrice)
            .filter(
                MarketPrice.symbol == r["symbol"],
                MarketPrice.timeframe == r["timeframe"],
                MarketPrice.timestamp == r["timestamp"],
            )
            .first()
        )
        if existing:
            for k, v in r.items():
                setattr(existing, k, v)
        else:
            db.add(MarketPrice(**r))
        count += 1
    db.commit()
    return count


def _df_to_rows(
    df: pd.DataFrame,
    symbol: str,
    instrument_type: str,
    timeframe: str,
    source: str,
    source_symbol: str,
    allow_volume: bool,
    is_yield: bool = False,
) -> List[Dict[str, Any]]:
    if df is None or df.empty:
        return []
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = [c[0] for c in df.columns]

    rows: List[Dict[str, Any]] = []
    for idx, rec in df.iterrows():
        ts = pd.Timestamp(idx)
        if ts.tzinfo is None:
            ts = ts.tz_localize("UTC")
        else:
            ts = ts.tz_convert("UTC")

        o = float(rec["Open"])
        h = float(rec["High"])
        l = float(rec["Low"])
        c = float(rec["Close"])
        if any(pd.isna(v) for v in (o, h, l, c)):
            continue

        # Yahoo ^TNX is normally in % (e.g. 4.25), occasionally scaled x10 in historical series
        if is_yield and c > 20:
            o, h, l, c = o / 10.0, h / 10.0, l / 10.0, c / 10.0

        vol = None
        if allow_volume and "Volume" in rec and pd.notna(rec["Volume"]):
            v = float(rec["Volume"])
            if v >= 0:
                vol = v

        rows.append(
            {
                "symbol": symbol,
                "instrument_type": instrument_type,
                "timeframe": timeframe,
                "timestamp": ts.to_pydatetime(),
                "open": round(o, 5),
                "high": round(h, 5),
                "low": round(l, 5),
                "close": round(c, 5),
                "volume": vol,
                "data_quality": "delayed",
                "source": source,
                "source_symbol": source_symbol,
            }
        )
    return rows


def _resample_ohlcv(df: pd.DataFrame, rule: str) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame()
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = [c[0] for c in df.columns]
    agg = {
        "Open": "first",
        "High": "max",
        "Low": "min",
        "Close": "last",
    }
    if "Volume" in df.columns:
        agg["Volume"] = "sum"
    return df.resample(rule).agg(agg).dropna(subset=["Open", "High", "Low", "Close"])


def sync_fred_real_yield(db: Session) -> Dict[str, Any]:
    settings = get_settings()
    try:
        rows: List[Dict[str, Any]] = []
        if settings.FRED_API_KEY:
            resp = fetch_with_retry(
                "https://api.stlouisfed.org/fred/series/observations",
                params={
                    "series_id": "DFII10",
                    "api_key": settings.FRED_API_KEY,
                    "file_type": "json",
                    "sort_order": "desc",
                    "limit": 120,
                },
            )
            obs = resp.json().get("observations", [])
            for item in obs:
                val = item.get("value")
                if not val or val == ".":
                    continue
                v = float(val)
                ts = datetime.strptime(item["date"], "%Y-%m-%d").replace(tzinfo=timezone.utc)
                rows.append(
                    {
                        "symbol": "DFII10",
                        "instrument_type": "yield",
                        "timeframe": "1d",
                        "timestamp": ts,
                        "open": v,
                        "high": v,
                        "low": v,
                        "close": v,
                        "volume": None,
                        "data_quality": "delayed",
                        "source": "FRED API",
                        "source_symbol": "DFII10",
                    }
                )
        else:
            resp = fetch_with_retry("https://fred.stlouisfed.org/graph/fredgraph.csv?id=DFII10")
            csv_df = pd.read_csv(StringIO(resp.text))
            date_col = csv_df.columns[0]
            val_col = csv_df.columns[1]
            csv_df = csv_df.tail(120)
            for _, rec in csv_df.iterrows():
                raw = str(rec[val_col]).strip()
                if raw in ("", ".", "nan", "NaN"):
                    continue
                v = float(raw)
                ts = datetime.strptime(str(rec[date_col])[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)
                rows.append(
                    {
                        "symbol": "DFII10",
                        "instrument_type": "yield",
                        "timeframe": "1d",
                        "timestamp": ts,
                        "open": v,
                        "high": v,
                        "low": v,
                        "close": v,
                        "volume": None,
                        "data_quality": "delayed",
                        "source": "FRED Public CSV",
                        "source_symbol": "DFII10",
                    }
                )

        inserted = _upsert_candles(db, rows)
        record_source_status(db, "FRED (Federal Reserve Economic Data)", "HEALTHY", "delayed")
        return {"status": "ok", "rows": inserted}
    except Exception as exc:
        logger.error(f"FRED DFII10 sync failed: {exc}")
        record_source_status(
            db, "FRED (Federal Reserve Economic Data)", "UNAVAILABLE", "unavailable", str(exc)
        )
        return {"status": "error", "error": str(exc)}


def sync_market_data(db: Session) -> Dict[str, Any]:
    total_rows = 0
    errors: List[str] = []

    for inst in INSTRUMENT_CONFIG:
        symbol = inst["symbol"]
        yf_ticker = inst["yf_ticker"]
        allow_volume = inst["instrument_type"] == "futures"
        is_yield = inst["instrument_type"] == "yield"

        # Fetch daily (2y for ML training & historical stats)
        try:
            ticker_obj = yf.Ticker(yf_ticker)
            df_1d = ticker_obj.history(period="2y", interval="1d", auto_adjust=False)
            if (df_1d is None or df_1d.empty) and inst.get("fallback_yf_ticker"):
                yf_ticker = inst["fallback_yf_ticker"]
                df_1d = yf.Ticker(yf_ticker).history(period="2y", interval="1d", auto_adjust=False)
                allow_volume = False  # never treat fallback futures vol as spot vol

            rows_1d = _df_to_rows(
                df_1d, symbol, inst["instrument_type"], "1d", "Yahoo Finance", yf_ticker, allow_volume, is_yield
            )
            total_rows += _upsert_candles(db, rows_1d)

            # Hourly + 4H for primary & major FX pairs
            if symbol in (
                "XAUUSD", "GC=F", "DX-Y.NYB", "^TNX",
                "EURUSD=X", "GBPUSD=X", "JPY=X", "USDCAD=X", "AUDUSD=X", "USDCHF=X", "SI=F",
            ):
                p_1h = "60d" if symbol in ("XAUUSD", "GC=F", "DX-Y.NYB", "^TNX") else "14d"
                df_1h = yf.Ticker(yf_ticker).history(period=p_1h, interval="1h", auto_adjust=False)
                rows_1h = _df_to_rows(
                    df_1h, symbol, inst["instrument_type"], "1h", "Yahoo Finance", yf_ticker, allow_volume, is_yield
                )
                total_rows += _upsert_candles(db, rows_1h)

                if symbol == "XAUUSD" and df_1h is not None and not df_1h.empty:
                    df_4h = _resample_ohlcv(df_1h, "4h")
                    rows_4h = _df_to_rows(
                        df_4h, symbol, inst["instrument_type"], "4h", "Yahoo Finance", yf_ticker, False, is_yield
                    )
                    total_rows += _upsert_candles(db, rows_4h)

            # Intraday 1m / 5m / 15m / 30m for XAUUSD
            if symbol == "XAUUSD":
                df_1m = yf.Ticker(yf_ticker).history(period="1d", interval="1m", auto_adjust=False)
                rows_1m = _df_to_rows(
                    df_1m, symbol, inst["instrument_type"], "1m", "Yahoo Finance", yf_ticker, False, is_yield
                )
                total_rows += _upsert_candles(db, rows_1m)

                df_5m = yf.Ticker(yf_ticker).history(period="5d", interval="5m", auto_adjust=False)
                rows_5m = _df_to_rows(
                    df_5m, symbol, inst["instrument_type"], "5m", "Yahoo Finance", yf_ticker, False, is_yield
                )
                total_rows += _upsert_candles(db, rows_5m)

                df_15m = yf.Ticker(yf_ticker).history(period="14d", interval="15m", auto_adjust=False)
                rows_15m = _df_to_rows(
                    df_15m, symbol, inst["instrument_type"], "15m", "Yahoo Finance", yf_ticker, False, is_yield
                )
                total_rows += _upsert_candles(db, rows_15m)

                if df_15m is not None and not df_15m.empty:
                    df_30m = _resample_ohlcv(df_15m, "30min")
                    rows_30m = _df_to_rows(
                        df_30m, symbol, inst["instrument_type"], "30m", "Yahoo Finance", yf_ticker, False, is_yield
                    )
                    total_rows += _upsert_candles(db, rows_30m)

        except Exception as exc:
            msg = f"{symbol} ({yf_ticker}): {exc}"
            logger.warning(f"Market sync error: {msg}")
            errors.append(msg)

    if total_rows > 0 and not errors:
        record_source_status(db, "Yahoo Finance (yfinance)", "HEALTHY", "delayed")
    elif total_rows > 0:
        record_source_status(
            db, "Yahoo Finance (yfinance)", "DEGRADED", "delayed", "; ".join(errors[:3])
        )
    else:
        record_source_status(
            db,
            "Yahoo Finance (yfinance)",
            "UNAVAILABLE",
            "unavailable",
            "; ".join(errors[:3]) or "No bars returned",
        )

    fred_res = sync_fred_real_yield(db)
    av_res = sync_alpha_vantage_spot(db)
    return {"total_rows": total_rows, "errors": errors, "fred": fred_res, "alpha_vantage": av_res}


def sync_alpha_vantage_spot(db: Session) -> Dict[str, Any]:
    """Optional supplemental XAU/USD exchange rate check (throttled to <=24 req/day)."""
    settings = get_settings()
    if not settings.ALPHA_VANTAGE_API_KEY:
        return {"status": "not_configured"}

    existing = (
        db.query(DataSourceStatus)
        .filter(DataSourceStatus.source_name == "Alpha Vantage")
        .first()
    )
    if existing and existing.status == "HEALTHY" and existing.last_success:
        last_ok = (
            existing.last_success.replace(tzinfo=timezone.utc)
            if existing.last_success.tzinfo is None
            else existing.last_success
        )
        if datetime.now(timezone.utc) - last_ok < timedelta(minutes=65):
            return {"status": "cached_healthy"}

    try:
        resp = fetch_with_retry(
            "https://www.alphavantage.co/query",
            params={
                "function": "GLOBAL_QUOTE",
                "symbol": "GLD",
                "apikey": settings.ALPHA_VANTAGE_API_KEY,
            },
            timeout=12.0,
            retries=1,
        )
        payload = resp.json()
        quote = payload.get("Global Quote") or {}
        price_val = quote.get("05. price")
        if price_val:
            record_source_status(db, "Alpha Vantage", "HEALTHY", "delayed")
            return {"status": "ok", "gld_price": float(price_val)}
        msg = payload.get("Note") or payload.get("Information") or payload.get("Error Message") or "Empty payload"
        record_source_status(db, "Alpha Vantage", "UNAVAILABLE", "unavailable", str(msg)[:250])
        return {"status": "error", "error": str(msg)[:250]}
    except Exception as exc:
        record_source_status(db, "Alpha Vantage", "UNAVAILABLE", "unavailable", str(exc))
        return {"status": "error", "error": str(exc)}


def get_latest_quotes(db: Session) -> List[Dict[str, Any]]:
    quotes: List[Dict[str, Any]] = []
    all_specs = INSTRUMENT_CONFIG + [
        {
            "symbol": "DFII10",
            "label": "US 10Y Real Yield (TIPS)",
            "instrument_type": "yield",
            "note": "FRED DFII10 Constant Maturity TIPS Real Yield",
        }
    ]
    for inst in all_specs:
        sym = inst["symbol"]
        # Prefer 1h or 1d latest bars
        bars = (
            db.query(MarketPrice)
            .filter(MarketPrice.symbol == sym, MarketPrice.timeframe == "1d")
            .order_by(desc(MarketPrice.timestamp))
            .limit(2)
            .all()
        )
        intraday = (
            db.query(MarketPrice)
            .filter(MarketPrice.symbol == sym, MarketPrice.timeframe.in_(["1m", "5m", "15m", "1h"]))
            .order_by(desc(MarketPrice.timestamp))
            .first()
        )
        latest = intraday or (bars[0] if bars else None)
        if not latest:
            quotes.append(
                {
                    "symbol": sym,
                    "label": inst["label"],
                    "instrument_type": inst["instrument_type"],
                    "price": None,
                    "change_pct": None,
                    "high_24h": None,
                    "low_24h": None,
                    "volume": None,
                    "timestamp": None,
                    "data_quality": "unavailable",
                    "source": "Unavailable",
                    "note": inst.get("note"),
                }
            )
            continue

        prev_close = bars[1].close if len(bars) > 1 else (bars[0].open if bars else None)
        change_pct = None
        if prev_close and prev_close != 0:
            change_pct = ((latest.close - prev_close) / prev_close) * 100.0

        day_bar = bars[0] if bars else latest
        quotes.append(
            {
                "symbol": sym,
                "label": inst["label"],
                "instrument_type": inst["instrument_type"],
                "price": latest.close,
                "change_pct": round(change_pct, 3) if change_pct is not None else None,
                "high_24h": day_bar.high,
                "low_24h": day_bar.low,
                "volume": day_bar.volume if inst["instrument_type"] == "futures" else None,
                "timestamp": latest.timestamp.isoformat(),
                "data_quality": latest.data_quality,
                "source": latest.source,
                "source_symbol": latest.source_symbol,
                "note": inst.get("note"),
            }
        )
    return quotes


def get_candles(
    db: Session, symbol: str = "XAUUSD", timeframe: str = "1h", limit: int = 200
) -> List[Dict[str, Any]]:
    rows = (
        db.query(MarketPrice)
        .filter(MarketPrice.symbol == symbol, MarketPrice.timeframe == timeframe)
        .order_by(desc(MarketPrice.timestamp))
        .limit(limit)
        .all()
    )
    rows.reverse()
    return [
        {
            "time": int(r.timestamp.timestamp()),
            "open": r.open,
            "high": r.high,
            "low": r.low,
            "close": r.close,
            "volume": r.volume,
        }
        for r in rows
    ]


_LAST_PULSE_TS: float = 0.0


def refresh_live_pulse(db: Session, ttl_seconds: int = 15) -> Dict[str, Any]:
    """Refresh freshest 1m bars for Gold & key macro proxies (TTL-throttled)."""
    global _LAST_PULSE_TS
    now_epoch = datetime.now(timezone.utc).timestamp()
    if now_epoch - _LAST_PULSE_TS < ttl_seconds:
        return {"refreshed": False, "cached": True}

    _LAST_PULSE_TS = now_epoch
    updated = 0
    for inst in INSTRUMENT_CONFIG:
        sym = inst["symbol"]
        if sym not in (
            "XAUUSD", "GC=F", "DX-Y.NYB", "SI=F", "^TNX",
            "EURUSD=X", "GBPUSD=X", "JPY=X", "USDCAD=X", "AUDUSD=X", "USDCHF=X",
        ):
            continue
        yf_ticker = inst.get("fallback_yf_ticker") if sym == "XAUUSD" else inst["yf_ticker"]
        # Try primary first for XAUUSD, fallback to GC=F cleanly
        if sym == "XAUUSD":
            yf_ticker = "GC=F"
        try:
            df = yf.Ticker(yf_ticker).history(period="1d", interval="1m", auto_adjust=False)
            if df is None or df.empty:
                continue
            df = df.tail(10)
            rows = _df_to_rows(
                df,
                sym,
                inst["instrument_type"],
                "1m",
                "Yahoo Finance",
                yf_ticker,
                inst["instrument_type"] == "futures",
                inst["instrument_type"] == "yield",
            )
            updated += _upsert_candles(db, rows)
        except Exception:
            pass
    return {"refreshed": True, "updated_rows": updated}


def get_gold_day_stats(db: Session) -> Dict[str, Any]:
    """Compute today's intraday Gold range vs 14-day average daily range."""
    daily_bars = (
        db.query(MarketPrice)
        .filter(MarketPrice.symbol == "XAUUSD", MarketPrice.timeframe == "1d")
        .order_by(desc(MarketPrice.timestamp))
        .limit(16)
        .all()
    )
    if not daily_bars:
        return {}

    latest_1m = (
        db.query(MarketPrice)
        .filter(MarketPrice.symbol == "XAUUSD", MarketPrice.timeframe.in_(["1m", "5m", "15m", "1h"]))
        .order_by(desc(MarketPrice.timestamp))
        .first()
    )

    today = daily_bars[0]
    current_p = latest_1m.close if latest_1m else today.close
    day_high = max(today.high, current_p)
    day_low = min(today.low, current_p)
    day_open = today.open
    day_range = round(day_high - day_low, 2)
    net_change = round(current_p - day_open, 2)
    net_pct = round((net_change / day_open) * 100.0, 2) if day_open else 0.0

    # 14-day normal range (excluding current incomplete day if >= 2 bars)
    hist = daily_bars[1:15] if len(daily_bars) > 1 else daily_bars
    avg_14d_range = round(sum((b.high - b.low) for b in hist) / len(hist), 2) if hist else None
    pct_of_normal = (
        round((day_range / avg_14d_range) * 100.0, 0)
        if (avg_14d_range and avg_14d_range > 0)
        else None
    )

    return {
        "current": round(current_p, 2),
        "open": round(day_open, 2),
        "high": round(day_high, 2),
        "low": round(day_low, 2),
        "range_usd": day_range,
        "net_change_usd": net_change,
        "net_change_pct": net_pct,
        "normal_14d_range_usd": avg_14d_range,
        "pct_of_normal": pct_of_normal,
    }


def get_dollar_strength(db: Session) -> Dict[str, Any]:
    """Compute live USD strength summary across DXY, EURUSD, USDJPY."""
    quotes = {q["symbol"]: q for q in get_latest_quotes(db)}
    dxy = quotes.get("DX-Y.NYB", {})
    eur = quotes.get("EURUSD=X", {})
    jpy = quotes.get("JPY=X", {})

    pairs = []
    if dxy.get("change_pct") is not None:
        pairs.append({"label": "DXY Index", "usd_change_pct": round(dxy["change_pct"], 2)})
    if eur.get("change_pct") is not None:
        # EURUSD up means USD down -> invert sign for USD strength
        pairs.append({"label": "vs EUR", "usd_change_pct": round(-eur["change_pct"], 2)})
    if jpy.get("change_pct") is not None:
        # USDJPY up means USD up
        pairs.append({"label": "vs JPY", "usd_change_pct": round(jpy["change_pct"], 2)})

    composite = dxy.get("change_pct")
    if composite is None and pairs:
        composite = sum(p["usd_change_pct"] for p in pairs) / len(pairs)

    if composite is None:
        verdict = "Dollar data unavailable"
    elif composite >= 0.25:
        verdict = "Dollar strong — Headwind for Gold"
    elif composite <= -0.25:
        verdict = "Dollar weak — Tailwind for Gold"
    else:
        verdict = "Dollar flat — Neutral impact on Gold"

    return {
        "composite_pct": round(composite, 2) if composite is not None else None,
        "verdict": verdict,
        "pairs": pairs,
    }


def _compute_series_signal(closes: List[float], change_pct: Optional[float]) -> Dict[str, Any]:
    if len(closes) < 5:
        return {"signal": "WAIT", "rsi": None, "trend": "NEUTRAL", "reason": "Insufficient recent price bars."}

    s = pd.Series(closes, dtype=float)
    ema9 = float(s.ewm(span=9, adjust=False).mean().iloc[-1])
    ema21 = float(s.ewm(span=min(21, len(s)), adjust=False).mean().iloc[-1])
    delta = s.diff()
    gain = delta.clip(lower=0.0).rolling(14, min_periods=3).mean()
    loss = (-delta.clip(upper=0.0)).rolling(14, min_periods=3).mean()
    last_gain = float(gain.iloc[-1]) if pd.notna(gain.iloc[-1]) else 0.0
    last_loss = float(loss.iloc[-1]) if pd.notna(loss.iloc[-1]) else 0.0
    rsi = 50.0 if (last_gain == 0 and last_loss == 0) else (100.0 if last_loss == 0 else 100.0 - (100.0 / (1.0 + last_gain / last_loss)))
    rsi = round(rsi, 1)

    chg = change_pct if change_pct is not None else 0.0
    ema_gap_pct = ((ema9 - ema21) / ema21) * 100.0 if ema21 else 0.0

    if ema9 > ema21 and chg >= 0.05 and rsi < 76:
        sig = "BUY"
        trend_txt = f"Up {chg:+.2f}% today • Above short-term trend (RSI {rsi:.0f})."
    elif ema9 < ema21 and chg <= -0.05 and rsi > 24:
        sig = "SELL"
        trend_txt = f"Down {chg:+.2f}% today • Below short-term trend (RSI {rsi:.0f})."
    elif ema_gap_pct >= 0.08 and chg >= -0.02 and rsi < 74:
        sig = "BUY"
        trend_txt = f"Short-term trend leaning UP ({chg:+.2f}% today, RSI {rsi:.0f})."
    elif ema_gap_pct <= -0.08 and chg <= 0.02 and rsi > 26:
        sig = "SELL"
        trend_txt = f"Short-term trend leaning DOWN ({chg:+.2f}% today, RSI {rsi:.0f})."
    else:
        sig = "WAIT"
        trend_txt = f"Moving sideways ({chg:+.2f}% today, RSI {rsi:.0f}) — wait for breakout."

    return {"signal": sig, "rsi": rsi, "reason": trend_txt}


def get_major_pairs_mood(
    db: Session,
    gold_signal: Optional[str] = None,
    gold_summary: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Return live price, % change, and trend-based BUY/SELL/WAIT mood across major FX & Metal pairs."""
    quotes = {q["symbol"]: q for q in get_latest_quotes(db)}
    pair_specs = [
        {"symbol": "XAUUSD", "pair": "XAU/USD", "name": "Gold", "decimals": 2},
        {"symbol": "DX-Y.NYB", "pair": "DXY", "name": "US Dollar Index", "decimals": 2},
        {"symbol": "EURUSD=X", "pair": "EUR/USD", "name": "Euro / Dollar", "decimals": 4},
        {"symbol": "GBPUSD=X", "pair": "GBP/USD", "name": "Pound / Dollar", "decimals": 4},
        {"symbol": "JPY=X", "pair": "USD/JPY", "name": "Dollar / Yen", "decimals": 2},
        {"symbol": "USDCAD=X", "pair": "USD/CAD", "name": "Dollar / Loonie", "decimals": 4},
        {"symbol": "AUDUSD=X", "pair": "AUD/USD", "name": "Aussie / Dollar", "decimals": 4},
        {"symbol": "SI=F", "pair": "XAG/USD", "name": "Silver Futures", "decimals": 2},
    ]

    result: List[Dict[str, Any]] = []
    for spec in pair_specs:
        sym = spec["symbol"]
        q = quotes.get(sym, {})
        bars = (
            db.query(MarketPrice)
            .filter(MarketPrice.symbol == sym, MarketPrice.timeframe == "1h")
            .order_by(desc(MarketPrice.timestamp))
            .limit(40)
            .all()
        )
        if len(bars) < 8:
            bars = (
                db.query(MarketPrice)
                .filter(MarketPrice.symbol == sym, MarketPrice.timeframe == "1d")
                .order_by(desc(MarketPrice.timestamp))
                .limit(30)
                .all()
            )
        bars.reverse()
        closes = [float(b.close) for b in bars]
        stats = _compute_series_signal(closes, q.get("change_pct"))

        sig = stats["signal"]
        reason = stats["reason"]
        if sym == "XAUUSD" and gold_signal:
            sig = gold_signal
            if gold_summary:
                reason = gold_summary

        result.append(
            {
                "symbol": sym,
                "pair": spec["pair"],
                "name": spec["name"],
                "decimals": spec["decimals"],
                "price": q.get("price"),
                "change_pct": q.get("change_pct"),
                "signal": sig,
                "rsi": stats["rsi"],
                "reason": reason,
            }
        )
    return result
