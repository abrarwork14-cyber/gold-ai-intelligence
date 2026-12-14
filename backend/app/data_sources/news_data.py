from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import hashlib
from typing import Any, Dict, List
import feedparser
from bs4 import BeautifulSoup
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.config import get_settings
from app.data_sources.base import fetch_with_retry, record_source_status
from app.intelligence.news_classifier import (
    classify_news_article,
    compute_content_hash,
    normalize_tokens,
)
from app.models.entities import NewsArticle, NewsSentiment
from app.utils.logger import logger

PUBLIC_RSS_FEEDS = [
    {"name": "Google News Gold & XAUUSD", "url": "https://news.google.com/rss/search?q=(XAUUSD+OR+%22gold+price%22+OR+%22gold+futures%22)+when:1d&hl=en-US&gl=US&ceid=US:en"},
    {"name": "Google News US Macro & Fed", "url": "https://news.google.com/rss/search?q=(FOMC+OR+%22Federal+Reserve%22+OR+%22US+CPI%22+OR+%22US+PPI%22+OR+NFP+OR+PCE)+when:1d&hl=en-US&gl=US&ceid=US:en"},
    {"name": "Google News All Currencies & FX", "url": "https://news.google.com/rss/search?q=(EURUSD+OR+GBPUSD+OR+USDJPY+OR+AUDUSD+OR+USDCAD+OR+ECB+OR+BOE+OR+BOJ+OR+forex)+when:1d&hl=en-US&gl=US&ceid=US:en"},
    {"name": "Federal Reserve", "url": "https://www.federalreserve.gov/feeds/press_all.xml"},
    {"name": "US Bureau of Labor Statistics", "url": "https://www.bls.gov/feed/bls_latest.rss"},
    {"name": "CNBC Economy", "url": "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=20910258"},
    {"name": "MarketWatch Top Stories", "url": "https://feeds.content.dowjones.io/public/rss/mw_topstories"},
    {"name": "Investing.com Commodities", "url": "https://www.investing.com/rss/news_14.rss"},
    {"name": "Investing.com Economy", "url": "https://www.investing.com/rss/news_95.rss"},
    {"name": "FXStreet News", "url": "https://www.fxstreet.com/rss/news"},
]

RELEVANT_KEYWORDS = (
    "gold",
    "xau",
    "bullion",
    "fed",
    "fomc",
    "powell",
    "inflation",
    "cpi",
    "pce",
    "payroll",
    "nfp",
    "treasury",
    "yield",
    "dollar",
    "dxy",
    "rate",
    "central bank",
    "silver",
    "tariff",
    "geopolit",
    "recession",
    "gdp",
    "bls",
    "employment",
    "eur",
    "gbp",
    "jpy",
    "aud",
    "cad",
    "chf",
    "nzd",
    "cny",
    "ecb",
    "boe",
    "boj",
    "rba",
    "boc",
    "snb",
    "forex",
    "currency",
    "fx",
)


def _clean_html(raw: str) -> str:
    if not raw:
        return ""
    soup = BeautifulSoup(raw, "html.parser")
    return " ".join(soup.get_text(" ").split())[:600]


def _parse_pub_date(entry: Any) -> datetime:
    for attr in ("published", "updated", "pubDate"):
        val = getattr(entry, attr, None) or entry.get(attr)
        if val:
            try:
                dt = parsedate_to_datetime(val)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt.astimezone(timezone.utc)
            except Exception:
                try:
                    dt = datetime.fromisoformat(str(val).replace("Z", "+00:00"))
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=timezone.utc)
                    return dt.astimezone(timezone.utc)
                except Exception:
                    pass
    return datetime.now(timezone.utc)


def _is_relevant(headline: str, summary: str, source: str) -> bool:
    if source in ("Federal Reserve", "US Bureau of Labor Statistics"):
        return True
    txt = f"{headline} {summary}".lower()
    return any(k in txt for k in RELEVANT_KEYWORDS)


def _find_duplicate_group_and_conflicts(
    db: Session, headline: str, gold_bias: str
) -> tuple[str | None, bool]:
    cutoff = datetime.now(timezone.utc) - timedelta(hours=36)
    recent = (
        db.query(NewsArticle)
        .filter(NewsArticle.published_at >= cutoff)
        .order_by(desc(NewsArticle.published_at))
        .limit(80)
        .all()
    )
    tokens = normalize_tokens(headline)
    if not tokens:
        return None, False

    dup_group = None
    conflict = False
    for art in recent:
        other_tokens = normalize_tokens(art.headline)
        if not other_tokens:
            continue
        inter = len(tokens & other_tokens)
        union = len(tokens | other_tokens)
        jaccard = inter / union if union else 0.0
        if jaccard >= 0.45:
            dup_group = art.duplicate_group_id or hashlib.md5(art.headline.encode()).hexdigest()[:12]
            if not art.duplicate_group_id:
                art.duplicate_group_id = dup_group
            if art.sentiment and (
                (gold_bias == "BULLISH_GOLD" and art.sentiment.gold_bias == "BEARISH_GOLD")
                or (gold_bias == "BEARISH_GOLD" and art.sentiment.gold_bias == "BULLISH_GOLD")
            ):
                conflict = True
                art.is_conflicting = True
    return dup_group, conflict


def sync_news_feeds(db: Session) -> Dict[str, Any]:
    settings = get_settings()
    added = 0
    feed_errors: List[str] = []
    feeds_ok = 0

    for feed_info in PUBLIC_RSS_FEEDS:
        try:
            resp = fetch_with_retry(feed_info["url"], timeout=12.0, retries=1)
            parsed = feedparser.parse(resp.text)
            feeds_ok += 1
            for entry in parsed.entries[:25]:
                headline = _clean_html(entry.get("title", "")).strip()
                link = (entry.get("link") or "").strip()
                if not headline or not link:
                    continue
                summary = _clean_html(entry.get("summary", "") or entry.get("description", ""))
                if not _is_relevant(headline, summary, feed_info["name"]):
                    continue

                c_hash = compute_content_hash(headline, link)
                if db.query(NewsArticle.id).filter(NewsArticle.content_hash == c_hash).first():
                    continue

                pub_dt = _parse_pub_date(entry)
                cls = classify_news_article(headline, summary, feed_info["name"])
                dup_group, is_conflict = _find_duplicate_group_and_conflicts(
                    db, headline, cls["gold_bias"]
                )

                art = NewsArticle(
                    content_hash=c_hash,
                    headline=headline[:512],
                    summary=summary,
                    source=feed_info["name"],
                    source_url=link[:1024],
                    category=cls["category"],
                    claim_type=cls["claim_type"],
                    published_at=pub_dt,
                    affected_instruments=cls["affected_instruments"],
                    important_facts=cls["important_facts"],
                    importance_level=cls["importance_level"],
                    duplicate_group_id=dup_group,
                    is_conflicting=is_conflict,
                )
                db.add(art)
                db.flush()

                sent = NewsSentiment(
                    article_id=art.id,
                    gold_bias=cls["gold_bias"],
                    usd_impact=cls["usd_impact"],
                    sentiment_score=cls["sentiment_score"],
                    confidence=cls["confidence"],
                    rationale=cls["rationale"],
                )
                db.add(sent)
                added += 1
            db.commit()
        except Exception as exc:
            logger.warning(f"RSS feed error ({feed_info['name']}): {exc}")
            feed_errors.append(f"{feed_info['name']}: {exc}")

    rss_source = "Public Financial RSS (Fed / BLS / MarketWatch / FXStreet)"
    if feeds_ok > 0 and not feed_errors:
        record_source_status(db, rss_source, "HEALTHY", "live")
    elif feeds_ok > 0:
        record_source_status(db, rss_source, "DEGRADED", "live", "; ".join(feed_errors[:2]))
    else:
        record_source_status(db, rss_source, "UNAVAILABLE", "unavailable", "; ".join(feed_errors[:2]))

    # Optional NewsAPI
    if settings.NEWSAPI_KEY:
        try:
            resp = fetch_with_retry(
                "https://newsapi.org/v2/everything",
                params={
                    "q": "gold OR XAUUSD OR federal reserve OR inflation",
                    "language": "en",
                    "sortBy": "publishedAt",
                    "pageSize": 20,
                    "apiKey": settings.NEWSAPI_KEY,
                },
            )
            for item in resp.json().get("articles", []):
                headline = (item.get("title") or "").strip()
                link = (item.get("url") or "").strip()
                if not headline or not link:
                    continue
                c_hash = compute_content_hash(headline, link)
                if db.query(NewsArticle.id).filter(NewsArticle.content_hash == c_hash).first():
                    continue
                summary = (item.get("description") or "")[:600]
                src_name = (item.get("source") or {}).get("name") or "NewsAPI"
                pub_str = item.get("publishedAt") or ""
                try:
                    pub_dt = datetime.fromisoformat(pub_str.replace("Z", "+00:00"))
                except Exception:
                    pub_dt = datetime.now(timezone.utc)

                cls = classify_news_article(headline, summary, src_name)
                dup_group, is_conflict = _find_duplicate_group_and_conflicts(
                    db, headline, cls["gold_bias"]
                )
                art = NewsArticle(
                    content_hash=c_hash,
                    headline=headline[:512],
                    summary=summary,
                    source=src_name,
                    source_url=link[:1024],
                    category=cls["category"],
                    claim_type=cls["claim_type"],
                    published_at=pub_dt,
                    affected_instruments=cls["affected_instruments"],
                    important_facts=cls["important_facts"],
                    importance_level=cls["importance_level"],
                    duplicate_group_id=dup_group,
                    is_conflicting=is_conflict,
                )
                db.add(art)
                db.flush()
                db.add(
                    NewsSentiment(
                        article_id=art.id,
                        gold_bias=cls["gold_bias"],
                        usd_impact=cls["usd_impact"],
                        sentiment_score=cls["sentiment_score"],
                        confidence=cls["confidence"],
                        rationale=cls["rationale"],
                    )
                )
                added += 1
            db.commit()
            record_source_status(db, "NewsAPI", "HEALTHY", "delayed")
        except Exception as exc:
            record_source_status(db, "NewsAPI", "UNAVAILABLE", "unavailable", str(exc))

    return {"added": added, "feeds_ok": feeds_ok, "errors": feed_errors}
