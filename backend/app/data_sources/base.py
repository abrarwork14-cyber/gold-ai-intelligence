from datetime import datetime, timezone
from typing import Any, Dict, Optional
import httpx
from sqlalchemy.orm import Session
from app.config import get_settings
from app.models.entities import DataSourceStatus, SystemLog
from app.utils.logger import logger

DATA_SOURCE_CATALOG = [
    {
        "source_name": "Yahoo Finance (yfinance)",
        "category": "market",
        "provider_type": "free_public",
        "rate_limit_status": "Unofficial rate limits; cached 5m intervals",
        "limitations": "Delayed quotes; XAUUSD=X is OTC spot proxy without volume; GC=F volume is COMEX futures only.",
        "docs_url": "https://finance.yahoo.com/",
    },
    {
        "source_name": "FRED (Federal Reserve Economic Data)",
        "category": "market",
        "provider_type": "api_key_optional",
        "rate_limit_status": "120 req/min with API key; public CSV fallback for DFII10",
        "limitations": "Daily real yield (DFII10) updates with 1-business-day lag.",
        "docs_url": "https://fred.stlouisfed.org/docs/api/fred/",
    },
    {
        "source_name": "CFTC Disaggregated COT",
        "category": "institutional",
        "provider_type": "free_public",
        "rate_limit_status": "Socrata Open Data API (free public)",
        "limitations": "Weekly Tuesday positions released Friday 15:30 ET (3-day reporting lag).",
        "docs_url": "https://publicreporting.cftc.gov/",
    },
    {
        "source_name": "Gold ETFs (GLD / IAU / GLDM / SGOL)",
        "category": "institutional",
        "provider_type": "free_public",
        "rate_limit_status": "Daily delayed ETF price & dollar-volume proxy",
        "limitations": "True physical ounce creation/redemption lags by T+1; dollar-volume flow is an estimate.",
        "docs_url": "https://www.spdrgoldshares.com/",
    },
    {
        "source_name": "World Gold Council / Central Banks",
        "category": "institutional",
        "provider_type": "free_public",
        "rate_limit_status": "Public official reserve announcements & RSS",
        "limitations": "Central bank reserve disclosures are monthly or quarterly with reporting lag.",
        "docs_url": "https://www.gold.org/",
    },
    {
        "source_name": "Public Financial RSS (Fed / BLS / MarketWatch / FXStreet)",
        "category": "news",
        "provider_type": "free_public",
        "rate_limit_status": "Polled every 15 minutes",
        "limitations": "Headlines & summaries only; paywalled full-text articles are never bypassed.",
        "docs_url": "https://www.federalreserve.gov/feeds/feeds.htm",
    },
    {
        "source_name": "NewsAPI",
        "category": "news",
        "provider_type": "api_key_optional",
        "rate_limit_status": "100 req/day on free developer tier",
        "limitations": "Developer tier has 24-hour delay on some outlets.",
        "docs_url": "https://newsapi.org/docs",
    },
    {
        "source_name": "Finnhub",
        "category": "calendar",
        "provider_type": "api_key_optional",
        "rate_limit_status": "60 calls/min on free key",
        "limitations": "Economic calendar endpoint requires paid tier on some plans; public calendar fallback active.",
        "docs_url": "https://finnhub.io/docs/api",
    },
    {
        "source_name": "FXStreet Economic Calendar API",
        "category": "calendar",
        "provider_type": "free_public",
        "rate_limit_status": "Public calendar-api JSON (-5d to +10d, all major currencies)",
        "limitations": "Covers major global currencies with Actual, Consensus (Forecast), and Previous values.",
        "docs_url": "https://www.fxstreet.com/economic-calendar",
    },
    {
        "source_name": "ForexFactory / FairEconomy Public Calendar",
        "category": "calendar",
        "provider_type": "free_public",
        "rate_limit_status": "Weekly JSON feed; cached 60m",
        "limitations": "Covers major scheduled macro releases (CPI, NFP, FOMC, GDP, Claims).",
        "docs_url": "https://www.forexfactory.com/calendar",
    },
    {
        "source_name": "TradingView Public Ideas",
        "category": "social",
        "provider_type": "free_public",
        "rate_limit_status": "Public XAUUSD ideas RSS feed",
        "limitations": "Public analyst/trader published chart ideas only; does not represent actual capital flow.",
        "docs_url": "https://www.tradingview.com/symbols/XAUUSD/ideas/",
    },
    {
        "source_name": "Reddit Public JSON",
        "category": "social",
        "provider_type": "api_key_optional",
        "rate_limit_status": "OAuth recommended (unauthenticated JSON may return 403)",
        "limitations": "Retail sentiment sample only; post volume does not equal capital positioning.",
        "docs_url": "https://www.reddit.com/dev/api/",
    },
    {
        "source_name": "Alpha Vantage",
        "category": "market",
        "provider_type": "api_key_optional",
        "rate_limit_status": "25 req/day on free key",
        "limitations": "Strict daily quota; used only as supplemental FX/commodity backup.",
        "docs_url": "https://www.alphavantage.co/documentation/",
    },
    {
        "source_name": "YouTube Data API / X API",
        "category": "social",
        "provider_type": "api_key_required",
        "rate_limit_status": "Requires API key / Bearer token",
        "limitations": "Disabled until YOUTUBE_API_KEY or X_BEARER_TOKEN is configured in .env.",
        "docs_url": "https://developers.google.com/youtube/v3",
    },
]


def ensure_data_source_catalog(db: Session) -> None:
    settings = get_settings()
    key_map = {
        "FRED (Federal Reserve Economic Data)": True,  # CSV fallback always available
        "NewsAPI": bool(settings.NEWSAPI_KEY),
        "Finnhub": bool(settings.FINNHUB_API_KEY),
        "Alpha Vantage": bool(settings.ALPHA_VANTAGE_API_KEY),
        "YouTube Data API / X API": bool(settings.YOUTUBE_API_KEY or settings.X_BEARER_TOKEN),
    }

    for entry in DATA_SOURCE_CATALOG:
        row = (
            db.query(DataSourceStatus)
            .filter(DataSourceStatus.source_name == entry["source_name"])
            .first()
        )
        configured = key_map.get(entry["source_name"], True)
        if not row:
            row = DataSourceStatus(
                source_name=entry["source_name"],
                category=entry["category"],
                provider_type=entry["provider_type"],
                is_configured=configured,
                status="NOT_CONFIGURED" if not configured else "UNKNOWN",
                freshness="unavailable",
                rate_limit_status=entry["rate_limit_status"],
                limitations=entry["limitations"],
                docs_url=entry["docs_url"],
            )
            db.add(row)
        else:
            row.is_configured = configured
            if not configured and row.status == "UNKNOWN":
                row.status = "NOT_CONFIGURED"
    db.commit()


def record_source_status(
    db: Session,
    source_name: str,
    status: str,
    freshness: str,
    error: Optional[str] = None,
    rate_limit_status: Optional[str] = None,
) -> None:
    now = datetime.now(timezone.utc)
    row = (
        db.query(DataSourceStatus)
        .filter(DataSourceStatus.source_name == source_name)
        .first()
    )
    if not row:
        row = DataSourceStatus(
            source_name=source_name,
            category="other",
            provider_type="free_public",
            is_configured=True,
        )
        db.add(row)

    row.status = status
    row.freshness = freshness
    row.last_attempt_at = now
    if status == "HEALTHY":
        row.last_success_at = now
        row.last_error = None
    elif error:
        row.last_error = error[:500]

    if rate_limit_status:
        row.rate_limit_status = rate_limit_status

    if error:
        db.add(SystemLog(level="WARNING", module=source_name, message=error[:500]))
    db.commit()


def fetch_with_retry(
    url: str,
    headers: Optional[Dict[str, str]] = None,
    params: Optional[Dict[str, Any]] = None,
    timeout: float = 15.0,
    retries: int = 2,
) -> httpx.Response:
    default_headers = {
        "User-Agent": get_settings().REDDIT_USER_AGENT or "GoldAIIntelligence/1.0",
        "Accept": "application/json,text/csv,application/xml,text/xml,*/*",
    }
    if headers:
        default_headers.update(headers)

    last_exc: Optional[Exception] = None
    for attempt in range(retries + 1):
        try:
            with httpx.Client(timeout=timeout, follow_redirects=True) as client:
                resp = client.get(url, headers=default_headers, params=params)
                resp.raise_for_status()
                return resp
        except Exception as exc:
            last_exc = exc
            logger.warning(f"HTTP fetch attempt {attempt + 1} failed for {url}: {exc}")
    assert last_exc is not None
    raise last_exc
