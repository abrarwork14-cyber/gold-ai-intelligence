from datetime import datetime, timezone
from typing import Any, Dict, List
import feedparser
from bs4 import BeautifulSoup
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.config import get_settings
from app.data_sources.base import fetch_with_retry, record_source_status
from app.intelligence.sentiment_analyzer import (
    classify_social_post,
    compute_post_hash,
    is_spam_or_bot,
)
from app.models.entities import SocialPost, SocialSentiment
from app.utils.logger import logger

REDDIT_FEEDS = [
    ("Gold", "https://www.reddit.com/r/Gold/new.json?limit=25"),
    ("wallstreetbets", "https://www.reddit.com/r/wallstreetbets/search.json?q=gold+OR+GLD+OR+XAUUSD&restrict_sr=1&sort=new&limit=20"),
    ("investing", "https://www.reddit.com/r/investing/search.json?q=gold+OR+treasury+yields+OR+inflation&restrict_sr=1&sort=new&limit=20"),
    ("Forex", "https://www.reddit.com/r/Forex/search.json?q=XAUUSD+OR+gold&restrict_sr=1&sort=new&limit=20"),
]


def sync_social_sentiment(db: Session) -> Dict[str, Any]:
    settings = get_settings()
    added = 0
    errors: List[str] = []
    reddit_ok = 0

    ua = settings.REDDIT_USER_AGENT or "GoldAIIntelligence/1.0"
    oauth_headers: Dict[str, str] = {"User-Agent": ua}
    use_oauth = False
    if settings.REDDIT_CLIENT_ID and settings.REDDIT_CLIENT_SECRET:
        try:
            import httpx

            tok_resp = httpx.post(
                "https://www.reddit.com/api/v1/access_token",
                auth=(settings.REDDIT_CLIENT_ID, settings.REDDIT_CLIENT_SECRET),
                data={"grant_type": "client_credentials"},
                headers={"User-Agent": ua},
                timeout=12.0,
            )
            tok_resp.raise_for_status()
            token = tok_resp.json().get("access_token")
            if token:
                oauth_headers = {"Authorization": f"bearer {token}", "User-Agent": ua}
                use_oauth = True
        except Exception as exc:
            logger.warning(f"Reddit OAuth token fetch failed: {exc}")
            errors.append(f"OAuth: {exc}")

    for sub, url in REDDIT_FEEDS:
        try:
            target_url = (
                url.replace("https://www.reddit.com", "https://oauth.reddit.com").replace(".json", "")
                if use_oauth
                else url
            )
            resp = fetch_with_retry(
                target_url,
                headers=oauth_headers,
                timeout=12.0,
                retries=1,
            )
            reddit_ok += 1
            children = resp.json().get("data", {}).get("children", [])
            for item in children:
                d = item.get("data", {})
                title = (d.get("title") or "").strip()
                body = (d.get("selftext") or "").strip()
                permalink = d.get("permalink") or ""
                post_url = f"https://www.reddit.com{permalink}" if permalink else (d.get("url") or "")
                author = d.get("author") or "reddit_user"
                combined = f"{title}\n{body}".strip()
                if not combined or not post_url:
                    continue

                p_hash = compute_post_hash("reddit", post_url, combined)
                if db.query(SocialPost.id).filter(SocialPost.post_hash == p_hash).first():
                    continue

                spam, reason = is_spam_or_bot(combined, author)
                created_utc = d.get("created_utc")
                pub_dt = (
                    datetime.fromtimestamp(float(created_utc), tz=timezone.utc)
                    if created_utc
                    else datetime.now(timezone.utc)
                )
                score_val = int(d.get("score") or 0) + int(d.get("num_comments") or 0)

                post = SocialPost(
                    post_hash=p_hash,
                    platform="reddit",
                    author=f"u/{author} (r/{sub})",
                    author_type="retail",
                    title=title[:512] if title else None,
                    content=combined[:2000],
                    source_url=post_url[:1024],
                    published_at=pub_dt,
                    engagement_score=score_val,
                    is_filtered_spam=spam,
                    filter_reason=reason,
                )
                db.add(post)
                db.flush()

                if not spam:
                    cls = classify_social_post(combined, "retail")
                    db.add(
                        SocialSentiment(
                            post_id=post.id,
                            classification=cls["classification"],
                            narrative_tags=cls["narrative_tags"],
                            emotion_flags=cls["emotion_flags"],
                            sentiment_score=cls["sentiment_score"],
                            confidence=cls["confidence"],
                        )
                    )
                added += 1
            db.commit()
        except Exception as exc:
            logger.warning(f"Reddit social feed error ({sub}): {exc}")
            errors.append(f"r/{sub}: {exc}")

    if reddit_ok > 0 and not errors:
        record_source_status(db, "Reddit Public JSON", "HEALTHY", "live")
    elif reddit_ok > 0:
        record_source_status(db, "Reddit Public JSON", "DEGRADED", "live", "; ".join(errors[:2]))
    else:
        record_source_status(db, "Reddit Public JSON", "UNAVAILABLE", "unavailable", "; ".join(errors[:2]))

    # Optional YouTube Data API when key provided
    if settings.YOUTUBE_API_KEY:
        try:
            yt_resp = fetch_with_retry(
                "https://www.googleapis.com/youtube/v3/search",
                params={
                    "part": "snippet",
                    "q": "XAUUSD gold market analysis",
                    "type": "video",
                    "order": "date",
                    "maxResults": 10,
                    "key": settings.YOUTUBE_API_KEY,
                },
            )
            for item in yt_resp.json().get("items", []):
                vid_id = (item.get("id") or {}).get("videoId")
                snip = item.get("snippet") or {}
                if not vid_id:
                    continue
                url = f"https://www.youtube.com/watch?v={vid_id}"
                title = snip.get("title") or ""
                desc_txt = snip.get("description") or ""
                combined = f"{title}\n{desc_txt}".strip()
                p_hash = compute_post_hash("youtube", url, combined)
                if db.query(SocialPost.id).filter(SocialPost.post_hash == p_hash).first():
                    continue
                pub_str = snip.get("publishedAt") or ""
                try:
                    pub_dt = datetime.fromisoformat(pub_str.replace("Z", "+00:00"))
                except Exception:
                    pub_dt = datetime.now(timezone.utc)

                spam, reason = is_spam_or_bot(combined, snip.get("channelTitle"))
                post = SocialPost(
                    post_hash=p_hash,
                    platform="youtube",
                    author=snip.get("channelTitle"),
                    author_type="analyst",
                    title=title[:512],
                    content=combined[:1500],
                    source_url=url,
                    published_at=pub_dt,
                    engagement_score=1,
                    is_filtered_spam=spam,
                    filter_reason=reason,
                )
                db.add(post)
                db.flush()
                if not spam:
                    cls = classify_social_post(combined, "analyst")
                    db.add(
                        SocialSentiment(
                            post_id=post.id,
                            classification=cls["classification"],
                            narrative_tags=cls["narrative_tags"],
                            emotion_flags=cls["emotion_flags"],
                            sentiment_score=cls["sentiment_score"],
                            confidence=cls["confidence"],
                        )
                    )
                added += 1
            db.commit()
            record_source_status(db, "YouTube Data API / X API", "HEALTHY", "live")
        except Exception as exc:
            record_source_status(db, "YouTube Data API / X API", "UNAVAILABLE", "unavailable", str(exc))

    # TradingView public ideas RSS (if reachable)
    try:
        tv_resp = fetch_with_retry("https://www.tradingview.com/feed/?symbol=XAUUSD", timeout=10.0, retries=0)
        parsed = feedparser.parse(tv_resp.text)
        tv_added = 0
        for entry in parsed.entries[:15]:
            title = (entry.get("title") or "").strip()
            link = (entry.get("link") or "").strip()
            summary = BeautifulSoup(entry.get("summary") or "", "html.parser").get_text(" ")
            combined = f"{title}\n{summary}".strip()
            if not combined or not link:
                continue
            p_hash = compute_post_hash("tradingview", link, combined)
            if db.query(SocialPost.id).filter(SocialPost.post_hash == p_hash).first():
                continue
            spam, reason = is_spam_or_bot(combined, entry.get("author"))
            post = SocialPost(
                post_hash=p_hash,
                platform="tradingview",
                author=entry.get("author") or "TradingView Author",
                author_type="analyst",
                title=title[:512],
                content=combined[:1500],
                source_url=link[:1024],
                published_at=datetime.now(timezone.utc),
                engagement_score=1,
                is_filtered_spam=spam,
                filter_reason=reason,
            )
            db.add(post)
            db.flush()
            if not spam:
                cls = classify_social_post(combined, "analyst")
                db.add(
                    SocialSentiment(
                        post_id=post.id,
                        classification=cls["classification"],
                        narrative_tags=cls["narrative_tags"],
                        emotion_flags=cls["emotion_flags"],
                        sentiment_score=cls["sentiment_score"],
                        confidence=cls["confidence"],
                    )
                )
            added += 1
            tv_added += 1
        db.commit()
        record_source_status(db, "TradingView Public Ideas", "HEALTHY", "live")
    except Exception as tv_exc:
        record_source_status(db, "TradingView Public Ideas", "UNAVAILABLE", "unavailable", str(tv_exc))

    return {"added": added, "errors": errors}


def get_sentiment_summary(db: Session) -> Dict[str, Any]:
    posts = (
        db.query(SocialPost)
        .filter(SocialPost.is_filtered_spam == False)  # noqa: E712
        .order_by(desc(SocialPost.published_at))
        .limit(200)
        .all()
    )
    spam_count = db.query(SocialPost).filter(SocialPost.is_filtered_spam == True).count()  # noqa: E712
    total = len(posts)
    if total == 0:
        return {
            "total_posts": 0,
            "filtered_spam_count": spam_count,
            "bullish_pct": 0.0,
            "bearish_pct": 0.0,
            "neutral_pct": 0.0,
            "crowd_state": "NO DATA",
            "retail_bias": "NEUTRAL",
            "platform_breakdown": {},
            "dominant_topics": [],
            "top_bullish_arguments": [],
            "top_bearish_arguments": [],
        }

    bull = 0
    bear = 0
    neut = 0
    platforms: Dict[str, Dict[str, Any]] = {}
    topic_counts: Dict[str, int] = {}
    bull_args: List[str] = []
    bear_args: List[str] = []
    fomo_cnt = 0
    panic_cnt = 0

    for p in posts:
        if not p.sentiment:
            continue
        cls = p.sentiment.classification
        is_b = "BULLISH" in cls
        is_s = "BEARISH" in cls
        if is_b:
            bull += 1
            if p.title and len(bull_args) < 5:
                bull_args.append(p.title)
        elif is_s:
            bear += 1
            if p.title and len(bear_args) < 5:
                bear_args.append(p.title)
        else:
            neut += 1

        plat = platforms.setdefault(p.platform, {"count": 0, "bull": 0, "bear": 0})
        plat["count"] += 1
        if is_b:
            plat["bull"] += 1
        elif is_s:
            plat["bear"] += 1

        for t in p.sentiment.narrative_tags or []:
            topic_counts[t] = topic_counts.get(t, 0) + 1
        for em in p.sentiment.emotion_flags or []:
            if em == "fomo":
                fomo_cnt += 1
            elif em == "panic":
                panic_cnt += 1

    for plat, stats in platforms.items():
        c = stats["count"] or 1
        stats["bullish_pct"] = (stats["bull"] / c) * 100.0
        stats["bearish_pct"] = (stats["bear"] / c) * 100.0

    bull_pct = (bull / total) * 100.0
    bear_pct = (bear / total) * 100.0
    neut_pct = (neut / total) * 100.0

    if bull_pct > 70 or fomo_cnt >= 4:
        crowd_state = "OVERCROWDED BULLISH / FOMO"
    elif bear_pct > 70 or panic_cnt >= 4:
        crowd_state = "PANIC / CAPITULATION"
    else:
        crowd_state = "BALANCED"

    retail_bias = "BULLISH" if bull_pct - bear_pct > 10 else ("BEARISH" if bear_pct - bull_pct > 10 else "NEUTRAL")
    top_topics = [k for k, _ in sorted(topic_counts.items(), key=lambda kv: kv[1], reverse=True)[:8]]

    return {
        "total_posts": total,
        "filtered_spam_count": spam_count,
        "bullish_pct": round(bull_pct, 1),
        "bearish_pct": round(bear_pct, 1),
        "neutral_pct": round(neut_pct, 1),
        "crowd_state": crowd_state,
        "retail_bias": retail_bias,
        "platform_breakdown": platforms,
        "dominant_topics": top_topics,
        "top_bullish_arguments": bull_args,
        "top_bearish_arguments": bear_args,
    }
