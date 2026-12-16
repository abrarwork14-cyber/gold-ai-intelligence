from datetime import datetime, timezone
from typing import Any, Dict, List
import yfinance as yf
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.data_sources.base import fetch_with_retry, record_source_status
from app.models.entities import CentralBankData, ETFFlow, InstitutionalPosition, NewsArticle
from app.utils.logger import logger

GOLD_ETFS = [
    ("GLD", "SPDR Gold Shares"),
    ("IAU", "iShares Gold Trust"),
    ("GLDM", "SPDR Gold MiniShares Trust"),
    ("SGOL", "abrdn Physical Gold Shares ETF"),
]


def _safe_float(v: Any) -> float | None:
    try:
        if v is None or v == "":
            return None
        return float(v)
    except Exception:
        return None


def sync_cftc_cot(db: Session) -> Dict[str, Any]:
    """Fetch official CFTC Disaggregated COT for COMEX Gold (code 088691)."""
    url = "https://publicreporting.cftc.gov/resource/72hh-3qpy.json"
    legacy_url = "https://publicreporting.cftc.gov/resource/6dca-aqww.json"
    try:
        resp = fetch_with_retry(
            url,
            params={
                "cftc_contract_market_code": "088691",
                "$order": "report_date_as_yyyy_mm_dd DESC",
                "$limit": 52,
            },
            timeout=20.0,
        )
        rows = resp.json()
        if not isinstance(rows, list) or not rows:
            raise ValueError("Empty CFTC Disaggregated COT response")

        legacy_map: Dict[str, Dict[str, Any]] = {}
        try:
            leg_resp = fetch_with_retry(
                legacy_url,
                params={
                    "cftc_contract_market_code": "088691",
                    "$order": "report_date_as_yyyy_mm_dd DESC",
                    "$limit": 52,
                },
                timeout=15.0,
            )
            for lrow in leg_resp.json():
                dt_key = str(lrow.get("report_date_as_yyyy_mm_dd", ""))[:10]
                if dt_key:
                    legacy_map[dt_key] = lrow
        except Exception as leg_exc:
            logger.info(f"Optional CFTC legacy feed skipped: {leg_exc}")

        # Sort oldest -> newest to compute weekly changes and crowding percentile
        rows_sorted = sorted(rows, key=lambda r: str(r.get("report_date_as_yyyy_mm_dd", "")))
        mm_nets: List[float] = []
        upserted = 0

        for idx, rec in enumerate(rows_sorted):
            date_str = str(rec.get("report_date_as_yyyy_mm_dd", ""))[:10]
            if not date_str:
                continue
            report_dt = datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=timezone.utc)
            commodity = rec.get("market_and_exchange_names") or "GOLD - COMMODITY EXCHANGE INC."

            mm_long = _safe_float(rec.get("m_money_positions_long_all"))
            mm_short = _safe_float(rec.get("m_money_positions_short_all"))
            mm_net = (mm_long - mm_short) if (mm_long is not None and mm_short is not None) else None

            prod_long = _safe_float(rec.get("prod_merc_positions_long"))
            prod_short = _safe_float(rec.get("prod_merc_positions_short"))
            comm_net = (prod_long - prod_short) if (prod_long is not None and prod_short is not None) else None

            leg = legacy_map.get(date_str, {})
            noncomm_long = _safe_float(leg.get("noncomm_positions_long_all"))
            noncomm_short = _safe_float(leg.get("noncomm_positions_short_all"))
            noncomm_net = (
                (noncomm_long - noncomm_short)
                if (noncomm_long is not None and noncomm_short is not None)
                else None
            )

            oi = _safe_float(rec.get("open_interest_all"))
            if mm_net is not None:
                mm_nets.append(mm_net)

            prev_net = mm_nets[-2] if len(mm_nets) >= 2 and mm_net is not None else None
            wk_change = (mm_net - prev_net) if (mm_net is not None and prev_net is not None) else None
            ls_ratio = (mm_long / mm_short) if (mm_long is not None and mm_short and mm_short > 0) else None

            crowding_pct = None
            if mm_net is not None and len(mm_nets) >= 4:
                min_n, max_n = min(mm_nets), max(mm_nets)
                if max_n > min_n:
                    crowding_pct = round(((mm_net - min_n) / (max_n - min_n)) * 100.0, 1)

            if mm_net is not None:
                if mm_net > 50000 and (wk_change is None or wk_change >= 0):
                    bias = "BULLISH"
                elif mm_net > 50000 and wk_change < -10000:
                    bias = "MIXED"
                elif mm_net < 0:
                    bias = "BEARISH"
                else:
                    bias = "NEUTRAL"
            else:
                bias = "NEUTRAL"

            existing = (
                db.query(InstitutionalPosition)
                .filter(
                    InstitutionalPosition.report_date == report_dt,
                    InstitutionalPosition.commodity == commodity,
                    InstitutionalPosition.source == "CFTC Disaggregated COT",
                )
                .first()
            )
            if existing:
                existing.managed_money_long = mm_long
                existing.managed_money_short = mm_short
                existing.managed_money_net = mm_net
                existing.commercial_long = prod_long
                existing.commercial_short = prod_short
                existing.commercial_net = comm_net
                existing.non_commercial_long = noncomm_long
                existing.non_commercial_short = noncomm_short
                existing.non_commercial_net = noncomm_net
                existing.open_interest = oi
                existing.weekly_change_mm_net = wk_change
                existing.long_short_ratio = round(ls_ratio, 3) if ls_ratio is not None else None
                existing.crowding_percentile = crowding_pct
                existing.bias = bias
            else:
                db.add(
                    InstitutionalPosition(
                        report_date=report_dt,
                        commodity=commodity,
                        managed_money_long=mm_long,
                        managed_money_short=mm_short,
                        managed_money_net=mm_net,
                        commercial_long=prod_long,
                        commercial_short=prod_short,
                        commercial_net=comm_net,
                        non_commercial_long=noncomm_long,
                        non_commercial_short=noncomm_short,
                        non_commercial_net=noncomm_net,
                        open_interest=oi,
                        weekly_change_mm_net=wk_change,
                        long_short_ratio=round(ls_ratio, 3) if ls_ratio is not None else None,
                        crowding_percentile=crowding_pct,
                        bias=bias,
                        source="CFTC Disaggregated COT",
                        source_url="https://publicreporting.cftc.gov/resource/72hh-3qpy.json",
                        data_quality="delayed_weekly",
                    )
                )
            upserted += 1

        db.commit()
        record_source_status(db, "CFTC Disaggregated COT", "HEALTHY", "delayed")
        return {"upserted": upserted}
    except Exception as exc:
        logger.error(f"CFTC COT sync failed: {exc}")
        record_source_status(db, "CFTC Disaggregated COT", "UNAVAILABLE", "unavailable", str(exc))
        return {"error": str(exc)}


def sync_gold_etfs(db: Session) -> Dict[str, Any]:
    upserted = 0
    errors: List[str] = []
    for ticker, name in GOLD_ETFS:
        try:
            df = yf.Ticker(ticker).history(period="3mo", interval="1d", auto_adjust=False)
            if df is None or df.empty:
                continue
            avg_vol = float(df["Volume"].tail(20).mean()) if "Volume" in df else 0.0
            last_row = df.iloc[-1]
            prev_row = df.iloc[-2] if len(df) > 1 else last_row
            ts = df.index[-1]
            as_of = ts.tz_convert("UTC").to_pydatetime() if ts.tzinfo else ts.tz_localize("UTC").to_pydatetime()

            close_p = float(last_row["Close"])
            prev_p = float(prev_row["Close"])
            vol = float(last_row.get("Volume", 0.0) or 0.0)
            dollar_vol = close_p * vol
            pct_chg = (close_p - prev_p) / prev_p if prev_p else 0.0

            # Flow proxy based on excess dollar volume signed by price direction (explicitly marked estimated/delayed)
            excess_vol_ratio = (vol / avg_vol) if avg_vol > 0 else 1.0
            est_flow_m = round((dollar_vol / 1_000_000.0) * pct_chg * min(excess_vol_ratio, 3.0), 2)
            direction = "INFLOW" if est_flow_m > 0.5 else ("OUTFLOW" if est_flow_m < -0.5 else "NEUTRAL")

            existing = (
                db.query(ETFFlow)
                .filter(ETFFlow.ticker == ticker, ETFFlow.as_of_date == as_of, ETFFlow.source == "Yahoo ETF Proxy")
                .first()
            )
            if existing:
                existing.close_price = round(close_p, 2)
                existing.volume = vol
                existing.dollar_volume = round(dollar_vol, 2)
                existing.estimated_flow_usd_m = est_flow_m
                existing.flow_direction = direction
            else:
                db.add(
                    ETFFlow(
                        ticker=ticker,
                        fund_name=name,
                        as_of_date=as_of,
                        close_price=round(close_p, 2),
                        volume=vol,
                        dollar_volume=round(dollar_vol, 2),
                        estimated_flow_usd_m=est_flow_m,
                        flow_direction=direction,
                        source="Yahoo ETF Proxy",
                        source_url=f"https://finance.yahoo.com/quote/{ticker}",
                        data_quality="estimated_delayed",
                    )
                )
            upserted += 1
        except Exception as exc:
            errors.append(f"{ticker}: {exc}")

    db.commit()
    if upserted > 0:
        record_source_status(db, "Gold ETFs (GLD / IAU / GLDM / SGOL)", "HEALTHY", "delayed")
    else:
        record_source_status(
            db,
            "Gold ETFs (GLD / IAU / GLDM / SGOL)",
            "UNAVAILABLE",
            "unavailable",
            "; ".join(errors) or "No ETF data",
        )
    return {"upserted": upserted, "errors": errors}


def sync_central_bank_intelligence(db: Session) -> Dict[str, Any]:
    """Derive official central bank gold reserve entries from retrieved news/official RSS without fabrication."""
    articles = (
        db.query(NewsArticle)
        .filter(
            (NewsArticle.headline.ilike("%central bank%"))
            | (NewsArticle.headline.ilike("%gold reserve%"))
            | (NewsArticle.headline.ilike("%pboc%"))
            | (NewsArticle.headline.ilike("%world gold council%"))
        )
        .order_by(desc(NewsArticle.published_at))
        .limit(15)
        .all()
    )
    added = 0
    seen_cb_keys = set()
    for art in articles:
        period = art.published_at.strftime("%Y-%m")
        hl_low = art.headline.lower()
        action = "BUY" if any(k in hl_low for k in ("buy", "adds", "increases", "accumulat")) else (
            "SELL" if any(k in hl_low for k in ("sell", "reduces", "cuts")) else "ANNOUNCEMENT"
        )
        country = "Global / Official"
        for c_name in ("China", "India", "Poland", "Turkey", "Russia", "Singapore", "Czech", "US", "Europe"):
            if c_name.lower() in hl_low:
                country = c_name
                break

        cb_key = (country, period, art.source)
        if cb_key in seen_cb_keys:
            continue
        seen_cb_keys.add(cb_key)

        existing = (
            db.query(CentralBankData)
            .filter(
                CentralBankData.country == country,
                CentralBankData.period == period,
                CentralBankData.source == art.source,
            )
            .first()
        )
        if not existing:
            db.add(
                CentralBankData(
                    country=country,
                    central_bank=f"{country} Monetary Authority / Reporting",
                    period=period,
                    reported_date=art.published_at,
                    action=action,
                    summary=art.headline,
                    source=art.source,
                    source_url=art.source_url,
                    data_quality="delayed_monthly",
                )
            )
            added += 1
    db.commit()
    record_source_status(db, "World Gold Council / Central Banks", "HEALTHY", "delayed")
    return {"added": added}


def sync_institutional_all(db: Session) -> Dict[str, Any]:
    cftc = sync_cftc_cot(db)
    etf = sync_gold_etfs(db)
    cb = sync_central_bank_intelligence(db)
    return {"cftc": cftc, "etf": etf, "central_banks": cb}


def generate_institutional_report(db: Session) -> Dict[str, Any]:
    latest = (
        db.query(InstitutionalPosition)
        .order_by(desc(InstitutionalPosition.report_date))
        .first()
    )
    etfs = db.query(ETFFlow).order_by(desc(ETFFlow.as_of_date)).limit(8).all()
    cbs = db.query(CentralBankData).order_by(desc(CentralBankData.reported_date)).limit(5).all()

    if not latest:
        return {"questions": []}

    mm_net = latest.managed_money_net or 0
    wk = latest.weekly_change_mm_net
    crowd = latest.crowding_percentile

    etf_inflows = sum(1 for e in etfs if e.flow_direction == "INFLOW")
    etf_outflows = sum(1 for e in etfs if e.flow_direction == "OUTFLOW")
    etf_summary = (
        f"Tracked ETF proxies show {etf_inflows} net inflow signals vs {etf_outflows} outflow signals across GLD/IAU/GLDM/SGOL."
        if etfs
        else "No recent ETF flow proxy data available."
    )

    cb_summary = (
        f"{len(cbs)} recent central bank / official reserve announcements indexed; latest: {cbs[0].country} ({cbs[0].action})."
        if cbs
        else "No monthly/quarterly central bank reserve announcements currently indexed in database; verify World Gold Council monthly updates."
    )

    questions = [
        {
            "question": "1. Are large speculative participants net long or net short?",
            "answer": f"CFTC Managed Money is net {'LONG' if mm_net >= 0 else 'SHORT'} at {mm_net:,.0f} contracts (Long: {latest.managed_money_long or 0:,.0f}, Short: {latest.managed_money_short or 0:,.0f}, L/S Ratio: {latest.long_short_ratio or 0:.2f}x).",
        },
        {
            "question": "2. Are positions increasing or decreasing?",
            "answer": (
                f"Weekly Managed Money net positioning changed by {wk:+,.0f} contracts week-over-week."
                if wk is not None
                else "Insufficient prior weeks to calculate weekly change."
            ),
        },
        {
            "question": "3. Is institutional positioning becoming crowded?",
            "answer": (
                f"52-week Managed Money crowding percentile stands at {crowd:.1f}%. "
                + ("Positioning is elevated (>80th percentile), raising long-liquidation risk on hawkish shocks." if crowd >= 80 else "Positioning is within normal historical bounds (<80th percentile).")
                if crowd is not None
                else "Insufficient multi-week history to compute 52-week crowding percentile."
            ),
        },
        {
            "question": "4. Are ETF flows supporting Gold?",
            "answer": etf_summary,
        },
        {
            "question": "5. What does available central bank data suggest?",
            "answer": cb_summary,
        },
        {
            "question": "6. What are the limitations and reporting delays?",
            "answer": f"CFTC COT data is as of {latest.report_date.strftime('%Y-%m-%d')} (released Fridays 15:30 ET with a 3-day lag). Private OTC bank flows are not publicly observable; ETF dollar-volume flows are delayed daily estimates.",
        },
    ]
    return {"questions": questions}
