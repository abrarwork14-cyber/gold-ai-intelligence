from datetime import datetime, timedelta, timezone
import hashlib
from io import StringIO
import re
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo
import pandas as pd
from bs4 import BeautifulSoup
from sqlalchemy.orm import Session

from app.config import get_settings
from app.data_sources.base import fetch_with_retry, record_source_status
from app.intelligence.event_analyzer import analyze_post_event, build_pre_event_scenarios
from app.models.entities import EconomicEvent
from app.utils.logger import logger

GOLD_RELEVANT_EVENT_KEYWORDS = (
    "cpi",
    "pce",
    "nfp",
    "non-farm",
    "nonfarm",
    "unemployment",
    "jobless",
    "fomc",
    "federal funds",
    "fed",
    "powell",
    "gdp",
    "ppi",
    "retail sales",
    "ism",
    "treasury",
    "consumer confidence",
    "michigan",
    "jolts",
    "adp",
)


def _classify_event_category(title: str) -> str:
    tl = title.lower()
    if any(k in tl for k in ("fomc", "fed", "powell", "rate", "monetary")):
        return "central_bank"
    if any(k in tl for k in ("cpi", "pce", "ppi", "inflation")):
        return "inflation"
    if any(k in tl for k in ("nfp", "payroll", "unemployment", "jobless", "jolts", "adp")):
        return "employment"
    if any(k in tl for k in ("gdp", "retail", "ism", "confidence", "michigan")):
        return "growth"
    return "macro"


def _fetch_fred_previous_values() -> Dict[str, Optional[str]]:
    """Fetch official latest US Previous macro prints from public FRED CSVs."""
    prev: Dict[str, Optional[str]] = {}
    specs = [
        ("cpi", "CPIAUCSL", "mom_pct"),
        ("ppi", "PPIFIS", "mom_pct"),
        ("nfp", "PAYEMS", "diff_k"),
        ("pce", "PCEPILFE", "mom_pct"),
        ("gdp", "A191RL1Q225SBEA", "raw_pct"),
        ("fomc", "DFEDTARU", "raw_pct"),
    ]
    for key, series_id, mode in specs:
        try:
            resp = fetch_with_retry(
                f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}",
                timeout=10.0,
                retries=1,
            )
            df = pd.read_csv(StringIO(resp.text))
            val_col = df.columns[1]
            df[val_col] = pd.to_numeric(df[val_col], errors="coerce")
            df = df.dropna(subset=[val_col])
            if len(df) < 2 and mode != "raw_pct":
                continue
            last_v = float(df[val_col].iloc[-1])
            prev_v = float(df[val_col].iloc[-2]) if len(df) >= 2 else last_v
            if mode == "mom_pct" and prev_v != 0:
                chg = ((last_v - prev_v) / prev_v) * 100.0
                prev[key] = f"{chg:+.2f}%"
            elif mode == "diff_k":
                diff = last_v - prev_v
                prev[key] = f"{diff:+.0f}K"
            else:
                prev[key] = f"{last_v:.2f}%"
        except Exception as exc:
            logger.debug(f"FRED prev fetch skipped for {series_id}: {exc}")
    return prev


def sync_economic_calendar(db: Session) -> Dict[str, Any]:
    settings = get_settings()
    upserted = 0
    errors: List[str] = []

    # 1. Public weekly macro calendar JSON (FairEconomy / ForexFactory mirror)
    try:
        resp = fetch_with_retry("https://nfs.faireconomy.media/ff_calendar_thisweek.json", timeout=15.0)
        items = resp.json()
        if isinstance(items, list):
            for item in items:
                country = (item.get("country") or "ALL").upper()
                title = (item.get("title") or "").strip()
                impact = (item.get("impact") or "LOW").upper()
                if not title:
                    continue

                date_str = item.get("date")
                if not date_str:
                    continue
                try:
                    ev_dt = datetime.fromisoformat(date_str).astimezone(timezone.utc)
                except Exception:
                    continue

                ext_id = hashlib.sha256(f"{country}|{title}|{ev_dt.isoformat()}".encode()).hexdigest()[:32]
                prev_val = item.get("previous") or None
                fc_val = item.get("forecast") or None
                act_val = item.get("actual") or None

                scenarios = build_pre_event_scenarios(title, prev_val, fc_val)
                post = analyze_post_event(title, prev_val, fc_val, act_val)

                existing = db.query(EconomicEvent).filter(EconomicEvent.external_id == ext_id).first()
                if existing:
                    existing.impact_level = impact if impact in ("HIGH", "MEDIUM", "LOW") else "MEDIUM"
                    existing.previous_value = prev_val or existing.previous_value
                    existing.forecast_value = fc_val or existing.forecast_value
                    existing.actual_value = act_val or existing.actual_value
                    existing.surprise = post["surprise"]
                    existing.surprise_direction = post["surprise_direction"]
                    existing.pre_event_scenarios = scenarios
                    existing.post_event_analysis = post
                    existing.data_quality = "released" if act_val else "scheduled"
                else:
                    db.add(
                        EconomicEvent(
                            external_id=ext_id,
                            title=title[:256],
                            country="US" if country == "USD" else country,
                            currency=country or "USD",
                            category=_classify_event_category(title),
                            event_time=ev_dt,
                            impact_level=impact if impact in ("HIGH", "MEDIUM", "LOW") else "MEDIUM",
                            previous_value=prev_val,
                            forecast_value=fc_val,
                            actual_value=act_val,
                            surprise=post["surprise"],
                            surprise_direction=post["surprise_direction"],
                            pre_event_scenarios=scenarios,
                            post_event_analysis=post,
                            source="FairEconomy Public Macro Calendar",
                            source_url="https://www.forexfactory.com/calendar",
                            data_quality="released" if act_val else "scheduled",
                        )
                    )
                upserted += 1
            db.commit()
            record_source_status(db, "ForexFactory / FairEconomy Public Calendar", "HEALTHY", "live")
    except Exception as exc:
        logger.warning(f"Public macro calendar sync failed: {exc}")
        errors.append(str(exc))
        record_source_status(
            db, "ForexFactory / FairEconomy Public Calendar", "UNAVAILABLE", "unavailable", str(exc)
        )

    # 2. Optional Finnhub (Economic Calendar on paid tier, or Free General/Forex News on free tier)
    if settings.FINNHUB_API_KEY:
        try:
            resp = fetch_with_retry(
                "https://finnhub.io/api/v1/calendar/economic",
                params={"token": settings.FINNHUB_API_KEY},
                retries=1,
            )
            data = resp.json().get("economicCalendar", [])
            for item in data[:40]:
                country = (item.get("country") or "US").upper()
                title = (item.get("event") or "").strip()
                time_str = item.get("time")
                if not title or not time_str:
                    continue
                try:
                    ev_dt = datetime.strptime(time_str, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
                except Exception:
                    continue
                ext_id = hashlib.sha256(f"finnhub|{country}|{title}|{ev_dt.isoformat()}".encode()).hexdigest()[:32]
                prev_val = str(item.get("prev")) if item.get("prev") is not None else None
                fc_val = str(item.get("estimate")) if item.get("estimate") is not None else None
                act_val = str(item.get("actual")) if item.get("actual") is not None else None
                impact = str(item.get("impact") or "medium").upper()
                if impact not in ("HIGH", "MEDIUM", "LOW"):
                    impact = "MEDIUM"
                post = analyze_post_event(title, prev_val, fc_val, act_val)
                scenarios = build_pre_event_scenarios(title, prev_val, fc_val)

                existing = db.query(EconomicEvent).filter(EconomicEvent.external_id == ext_id).first()
                if not existing:
                    db.add(
                        EconomicEvent(
                            external_id=ext_id,
                            title=title[:256],
                            country=country,
                            currency="USD" if country == "US" else country,
                            category=_classify_event_category(title),
                            event_time=ev_dt,
                            impact_level=impact,
                            previous_value=prev_val,
                            forecast_value=fc_val,
                            actual_value=act_val,
                            surprise=post["surprise"],
                            surprise_direction=post["surprise_direction"],
                            pre_event_scenarios=scenarios,
                            post_event_analysis=post,
                            source="Finnhub Economic Calendar",
                            source_url="https://finnhub.io/",
                            data_quality="released" if act_val else "scheduled",
                        )
                    )
                    upserted += 1
            db.commit()
            record_source_status(db, "Finnhub", "HEALTHY", "live")
        except Exception as exc:
            # Free Finnhub plans return 403 on economicCalendar; fall back cleanly to free Forex/General News
            try:
                from app.data_sources.news_data import _is_relevant, upsert_news_article

                fh_added = 0
                for cat in ("forex", "general"):
                    n_resp = fetch_with_retry(
                        "https://finnhub.io/api/v1/news",
                        params={"category": cat, "token": settings.FINNHUB_API_KEY},
                        retries=1,
                    )
                    for item in (n_resp.json() or [])[:30]:
                        headline = (item.get("headline") or "").strip()
                        link = (item.get("url") or "").strip()
                        summary = (item.get("summary") or "").strip()
                        if not headline or not link:
                            continue
                        if cat == "general" and not _is_relevant(headline, summary, "Finnhub"):
                            continue
                        ts = item.get("datetime")
                        pub_dt = (
                            datetime.fromtimestamp(float(ts), tz=timezone.utc)
                            if ts
                            else datetime.now(timezone.utc)
                        )
                        if upsert_news_article(
                            db, headline, link, summary, f"Finnhub ({item.get('source') or cat})", pub_dt
                        ):
                            fh_added += 1
                db.commit()
                record_source_status(db, "Finnhub", "HEALTHY", "live")
                logger.info(f"Finnhub free news fallback active (+{fh_added} articles).")
            except Exception as exc2:
                record_source_status(db, "Finnhub", "UNAVAILABLE", "unavailable", str(exc2 or exc))

    # 3. Official US BLS Upcoming CPI, NFP & PPI Schedules (HIGH Impact US Releases)
    fred_prev = _fetch_fred_previous_values()
    bls_specs = [
        ("US CPI m/m & y/y (Official BLS)", "inflation", "https://www.bls.gov/schedule/news_release/cpi.htm", fred_prev.get("cpi")),
        ("US Non-Farm Payrolls / Jobs (Official BLS)", "employment", "https://www.bls.gov/schedule/news_release/empsit.htm", fred_prev.get("nfp")),
        ("US PPI m/m & y/y (Official BLS)", "inflation", "https://www.bls.gov/schedule/news_release/ppi.htm", fred_prev.get("ppi")),
    ]
    et_tz = ZoneInfo("America/New_York")
    now_utc = datetime.now(timezone.utc)
    for ev_title, ev_cat, bls_url, prev_val in bls_specs:
        try:
            resp = fetch_with_retry(bls_url, timeout=12.0, retries=1)
            soup = BeautifulSoup(resp.text, "html.parser")
            for tr in soup.select("table.release-list tbody tr"):
                tds = [td.get_text(" ", strip=True) for td in tr.select("td")]
                if len(tds) < 3:
                    continue
                date_raw = tds[1].replace(".", "").strip()  # e.g. "Jan 13, 2027"
                time_raw = tds[2].strip()  # e.g. "08:30 AM"
                dt_parsed = None
                for fmt in ("%b %d, %Y %I:%M %p", "%B %d, %Y %I:%M %p"):
                    try:
                        dt_parsed = datetime.strptime(f"{date_raw} {time_raw}", fmt)
                        break
                    except ValueError:
                        continue
                if not dt_parsed:
                    continue
                ev_dt = dt_parsed.replace(tzinfo=et_tz).astimezone(timezone.utc)
                if ev_dt < now_utc:
                    continue
                ext_id = hashlib.sha256(f"bls|{ev_title}|{ev_dt.isoformat()}".encode()).hexdigest()[:32]
                existing_ev = db.query(EconomicEvent).filter(EconomicEvent.external_id == ext_id).first()
                if existing_ev:
                    if prev_val and not existing_ev.previous_value:
                        existing_ev.previous_value = prev_val
                        existing_ev.pre_event_scenarios = build_pre_event_scenarios(ev_title, prev_val, existing_ev.forecast_value)
                        upserted += 1
                else:
                    db.add(
                        EconomicEvent(
                            external_id=ext_id,
                            title=ev_title,
                            country="US",
                            currency="USD",
                            category=ev_cat,
                            event_time=ev_dt,
                            impact_level="HIGH",
                            previous_value=prev_val,
                            pre_event_scenarios=build_pre_event_scenarios(ev_title, prev_val, None),
                            source="US Bureau of Labor Statistics (Official)",
                            source_url=bls_url,
                            data_quality="scheduled",
                        )
                    )
                    upserted += 1
            db.commit()
        except Exception as exc:
            logger.warning(f"BLS schedule sync error ({bls_url}): {exc}")

    # 4. Official US BEA Schedule (GDP & Core PCE / Personal Income & Outlays - HIGH Impact)
    try:
        bea_url = "https://www.bea.gov/news/schedule"
        resp = fetch_with_retry(bea_url, timeout=12.0, retries=1)
        soup = BeautifulSoup(resp.text, "html.parser")
        seen_bea_ids = set()
        for tr in soup.select("table tbody tr"):
            tds = [td.get_text(" ", strip=True) for td in tr.select("td")]
            if len(tds) < 3:
                continue
            dt_str = tds[0].strip()  # e.g. "December 23 8:30 AM" or "January 29, 2027 8:30 AM"
            title_raw = tds[2].strip()
            tl = title_raw.lower()
            if not any(k in tl for k in ("gdp", "gross domestic product", "personal income and outlays", "pce")):
                continue
            # Clean year if missing (infer current/next year)
            dt_clean = dt_str.replace(",", "")
            if not re.search(r"20\d{2}", dt_clean):
                dt_clean = f"{dt_clean} {now_utc.year}"
            dt_parsed = None
            for fmt in ("%B %d %I:%M %p %Y", "%b %d %I:%M %p %Y", "%B %d %Y %I:%M %p", "%b %d %Y %I:%M %p"):
                try:
                    dt_parsed = datetime.strptime(dt_clean, fmt)
                    break
                except ValueError:
                    continue
            if not dt_parsed:
                continue
            ev_dt = dt_parsed.replace(tzinfo=et_tz).astimezone(timezone.utc)
            if ev_dt < now_utc - timedelta(days=30):
                # Likely next year if month already passed
                ev_dt = dt_parsed.replace(year=dt_parsed.year + 1, tzinfo=et_tz).astimezone(timezone.utc)
            if ev_dt < now_utc:
                continue

            ev_title = (
                "US Core PCE / Personal Income & Outlays (Official BEA)"
                if "personal income and outlays" in tl or "pce" in tl
                else "US GDP Release (Official BEA)"
            )
            ev_cat = "inflation" if "pce" in ev_title.lower() else "growth"
            bea_prev = fred_prev.get("pce") if ev_cat == "inflation" else fred_prev.get("gdp")
            ext_id = hashlib.sha256(f"bea|{ev_title}|{ev_dt.isoformat()}".encode()).hexdigest()[:32]
            if ext_id in seen_bea_ids:
                continue
            seen_bea_ids.add(ext_id)
            existing_bea = db.query(EconomicEvent).filter(EconomicEvent.external_id == ext_id).first()
            if existing_bea:
                if bea_prev and not existing_bea.previous_value:
                    existing_bea.previous_value = bea_prev
                    existing_bea.pre_event_scenarios = build_pre_event_scenarios(ev_title, bea_prev, existing_bea.forecast_value)
                    upserted += 1
            else:
                db.add(
                    EconomicEvent(
                        external_id=ext_id,
                        title=ev_title,
                        country="US",
                        currency="USD",
                        category=ev_cat,
                        event_time=ev_dt,
                        impact_level="HIGH",
                        previous_value=bea_prev,
                        pre_event_scenarios=build_pre_event_scenarios(ev_title, bea_prev, None),
                        source="US Bureau of Economic Analysis (Official)",
                        source_url=bea_url,
                        data_quality="scheduled",
                    )
                )
                upserted += 1
        db.commit()
    except Exception as exc:
        db.rollback()
        logger.warning(f"BEA schedule sync error: {exc}")

    # 5. Official Federal Reserve FOMC Calendar (HIGH Impact)
    try:
        fomc_url = "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"
        resp = fetch_with_retry(fomc_url, timeout=12.0, retries=1)
        soup = BeautifulSoup(resp.text, "html.parser")
        for panel in soup.select(".panel.panel-default")[:2]:
            heading = panel.select_one(".panel-heading")
            if not heading:
                continue
            yr_m = re.search(r"(20\d{2})", heading.get_text(" ", strip=True))
            if not yr_m:
                continue
            year = int(yr_m.group(1))
            for row in panel.select(".fomc-meeting"):
                m_el = row.select_one(".fomc-meeting__month")
                d_el = row.select_one(".fomc-meeting__date")
                if not m_el or not d_el:
                    continue
                month_txt = m_el.get_text(strip=True).split("/")[-1].strip()
                date_txt = d_el.get_text(" ", strip=True).replace("*", "")
                nums = re.findall(r"\d+", date_txt)
                if not nums:
                    continue
                day_num = int(nums[-1])
                try:
                    dt_naive = datetime.strptime(f"{month_txt} {day_num} {year} 14:00", "%B %d %Y %H:%M")
                except ValueError:
                    continue
                ev_dt = dt_naive.replace(tzinfo=et_tz).astimezone(timezone.utc)
                if ev_dt < now_utc:
                    continue
                ev_title = "FOMC Rate Decision & Statement (Official Fed)"
                ext_id = hashlib.sha256(f"fomc|{ev_dt.isoformat()}".encode()).hexdigest()[:32]
                if not db.query(EconomicEvent).filter(EconomicEvent.external_id == ext_id).first():
                    db.add(
                        EconomicEvent(
                            external_id=ext_id,
                            title=ev_title,
                            country="US",
                            currency="USD",
                            category="central_bank",
                            event_time=ev_dt,
                            impact_level="HIGH",
                            pre_event_scenarios=build_pre_event_scenarios(ev_title, None, None),
                            source="Federal Reserve (Official)",
                            source_url=fomc_url,
                            data_quality="scheduled",
                        )
                    )
                    upserted += 1
        db.commit()
    except Exception as exc:
        logger.warning(f"FOMC schedule sync error: {exc}")

    # 6. FXStreet Public Multi-Currency Calendar API (-5d to +10d with Actual, Consensus & Previous)
    try:
        start_s = (now_utc - timedelta(days=5)).strftime("%Y-%m-%dT00:00:00Z")
        end_s = (now_utc + timedelta(days=10)).strftime("%Y-%m-%dT23:59:59Z")
        fx_url = f"https://calendar-api.fxstreet.com/en/api/v1/eventDates/{start_s}/{end_s}"
        resp = fetch_with_retry(
            fx_url,
            headers={
                "Origin": "https://www.fxstreet.com",
                "Referer": "https://www.fxstreet.com/",
            },
            timeout=15.0,
            retries=1,
        )
        fx_items = resp.json()
        major_ccys = {"USD", "EUR", "GBP", "JPY", "AUD", "CAD", "CHF", "NZD", "CNY"}

        def _fmt_fx_val(val: Any, unit: Optional[str]) -> Optional[str]:
            if val is None or val == "":
                return None
            u = (unit or "").strip()
            return f"{val}{u}" if u in ("%", "K", "M", "B") else f"{val}{' ' + u if u else ''}".strip()

        if isinstance(fx_items, list):
            seen_fx_ids = set()
            for item in fx_items:
                ccy = (item.get("currencyCode") or "").upper()
                if ccy not in major_ccys:
                    continue
                title = (item.get("name") or "").strip()
                date_utc = item.get("dateUtc")
                if not title or not date_utc:
                    continue
                try:
                    ev_dt = datetime.fromisoformat(date_utc.replace("Z", "+00:00")).astimezone(timezone.utc)
                except Exception:
                    continue

                vol = (item.get("volatility") or "LOW").upper()
                impact = vol if vol in ("HIGH", "MEDIUM", "LOW") else "LOW"
                unit = item.get("unit")
                act_val = _fmt_fx_val(item.get("actual"), unit)
                fc_val = _fmt_fx_val(item.get("consensus"), unit)
                prev_val = _fmt_fx_val(item.get("previous"), unit)
                country = (item.get("countryCode") or ccy[:2]).upper()

                # Cross-enrich matching existing BLS/FairEconomy events (same currency & timestamp within 5m)
                win_lo = ev_dt - timedelta(minutes=5)
                win_hi = ev_dt + timedelta(minutes=5)
                candidates = (
                    db.query(EconomicEvent)
                    .filter(
                        EconomicEvent.currency == ccy,
                        EconomicEvent.source != "FXStreet Economic Calendar API",
                        EconomicEvent.event_time >= win_lo,
                        EconomicEvent.event_time <= win_hi,
                    )
                    .all()
                )
                title_low = title.lower()
                matched_ff = False
                for cand in candidates:
                    c_low = cand.title.lower()
                    is_ppi = ("producer price" in title_low or "ppi" in title_low) and "ppi" in c_low
                    is_cpi = ("consumer price" in title_low or "cpi" in title_low) and "cpi" in c_low
                    is_nfp = ("nonfarm" in title_low or "non-farm" in title_low) and ("payroll" in c_low or "nfp" in c_low)
                    is_tankan = "tankan" in title_low and "tankan" in c_low
                    is_retail = "retail sales" in title_low and "retail sales" in c_low
                    is_gdp = "gross domestic" in title_low and "gdp" in c_low
                    is_jobs = ("unemployment" in title_low or "claimant" in title_low) and ("unemployment" in c_low or "claimant" in c_low or "employment" in c_low)
                    is_rate = ("rate decision" in title_low or "monetary policy" in title_low or "interest rate" in title_low) and ("rate" in c_low or "policy" in c_low)
                    t_words = {w for w in title_low.replace("-", " ").split() if len(w) >= 4}
                    c_words = {w for w in c_low.replace("-", " ").split() if len(w) >= 4}
                    overlap = len(t_words & c_words) >= 2
                    same_words = title_low[:12] in c_low or c_low[:12] in title_low
                    if is_ppi or is_cpi or is_nfp or is_tankan or is_retail or is_gdp or is_jobs or is_rate or overlap or same_words:
                        if fc_val and not cand.forecast_value:
                            cand.forecast_value = fc_val
                        if prev_val and not cand.previous_value:
                            cand.previous_value = prev_val
                        if act_val and not cand.actual_value:
                            cand.actual_value = act_val
                            cand.data_quality = "released"
                        cand.pre_event_scenarios = build_pre_event_scenarios(
                            cand.title, cand.previous_value, cand.forecast_value
                        )
                        cand.post_event_analysis = analyze_post_event(
                            cand.title, cand.previous_value, cand.forecast_value, cand.actual_value
                        )
                        cand.surprise = cand.post_event_analysis["surprise"]
                        cand.surprise_direction = cand.post_event_analysis["surprise_direction"]
                        if cand.source == "FairEconomy Public Macro Calendar":
                            matched_ff = True

                ext_id = hashlib.sha256(f"fxstreet|{ccy}|{title}|{ev_dt.isoformat()}".encode()).hexdigest()[:32]
                if ext_id in seen_fx_ids:
                    continue
                seen_fx_ids.add(ext_id)

                existing = db.query(EconomicEvent).filter(EconomicEvent.external_id == ext_id).first()
                # If Forex Factory (FairEconomy) already covers this exact event/time, keep Forex Factory's authoritative rating and remove duplicate FXStreet copy
                if matched_ff:
                    if existing:
                        db.delete(existing)
                    continue

                scenarios = build_pre_event_scenarios(title, prev_val, fc_val)
                post = analyze_post_event(title, prev_val, fc_val, act_val)

                if existing:
                    existing.impact_level = impact
                    existing.previous_value = prev_val or existing.previous_value
                    existing.forecast_value = fc_val or existing.forecast_value
                    existing.actual_value = act_val or existing.actual_value
                    existing.surprise = post["surprise"]
                    existing.surprise_direction = post["surprise_direction"]
                    existing.pre_event_scenarios = scenarios
                    existing.post_event_analysis = post
                    existing.data_quality = "released" if existing.actual_value else "scheduled"
                else:
                    db.add(
                        EconomicEvent(
                            external_id=ext_id,
                            title=title[:256],
                            country=country,
                            currency=ccy,
                            category=_classify_event_category(title),
                            event_time=ev_dt,
                            impact_level=impact,
                            previous_value=prev_val,
                            forecast_value=fc_val,
                            actual_value=act_val,
                            surprise=post["surprise"],
                            surprise_direction=post["surprise_direction"],
                            pre_event_scenarios=scenarios,
                            post_event_analysis=post,
                            source="FXStreet Economic Calendar API",
                            source_url="https://www.fxstreet.com/economic-calendar",
                            data_quality="released" if act_val else "scheduled",
                        )
                    )
                upserted += 1
            db.commit()
            record_source_status(db, "FXStreet Economic Calendar API", "HEALTHY", "live")
    except Exception as exc:
        db.rollback()
        logger.warning(f"FXStreet calendar API sync error: {exc}")
        record_source_status(
            db, "FXStreet Economic Calendar API", "UNAVAILABLE", "unavailable", str(exc)
        )

    return {"upserted": upserted, "errors": errors}
