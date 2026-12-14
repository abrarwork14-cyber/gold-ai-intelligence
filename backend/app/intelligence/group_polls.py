import hashlib
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from bs4 import BeautifulSoup
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.data_sources.base import fetch_with_retry
from app.models.entities import (
    CommunityPollVote,
    GroupSignalEntry,
    SocialPost,
    TrackedPublicChannel,
)
from app.utils.logger import logger


def parse_group_signal_text(
    raw_text: str,
    explicit_direction: Optional[str] = None,
    buy_pct: Optional[float] = None,
    sell_pct: Optional[float] = None,
) -> Dict[str, Any]:
    """Parse a Telegram/WhatsApp/Instagram poll or signal post into BUY/SELL/WAIT + levels."""
    txt = (raw_text or "").strip()
    low = txt.lower()

    # Determine direction from poll percentages, explicit button, or text cues
    if buy_pct is not None and sell_pct is not None:
        if buy_pct > sell_pct + 5:
            direction = "BUY"
        elif sell_pct > buy_pct + 5:
            direction = "SELL"
        else:
            direction = "WAIT"
    elif explicit_direction and explicit_direction.upper() in ("BUY", "SELL", "WAIT"):
        direction = explicit_direction.upper()
    else:
        buy_score = sum(
            1
            for kw in ("buy", "long", "bullish", "up", "tp", "call", "breakout above", "support bounce")
            if kw in low
        )
        sell_score = sum(
            1
            for kw in ("sell", "short", "bearish", "down", "drop", "put", "rejection", "breakdown")
            if kw in low
        )
        # Stronger explicit match for signal verbs
        if re.search(r"\b(buy|long)\b", low) and not re.search(r"\b(sell|short)\b", low):
            direction = "BUY"
        elif re.search(r"\b(sell|short)\b", low) and not re.search(r"\b(buy|long)\b", low):
            direction = "SELL"
        elif buy_score > sell_score:
            direction = "BUY"
        elif sell_score > buy_score:
            direction = "SELL"
        else:
            direction = "WAIT"

    # Extract optional Entry / TP / SL numbers (e.g., 3715.50 or 3720)
    levels: Dict[str, str] = {}
    entry_m = re.search(r"(?:entry|@|at|price|zone)\s*[:=]?\s*(\d{3,4}(?:\.\d{1,2})?)", low)
    tp_m = re.search(r"(?:tp\d?|target)\s*[:=]?\s*(\d{3,4}(?:\.\d{1,2})?)", low)
    sl_m = re.search(r"(?:sl|stop\s*loss|stop)\s*[:=]?\s*(\d{3,4}(?:\.\d{1,2})?)", low)
    if entry_m:
        levels["entry"] = entry_m.group(1)
    if tp_m:
        levels["tp"] = tp_m.group(1)
    if sl_m:
        levels["sl"] = sl_m.group(1)

    if buy_pct is not None and sell_pct is not None:
        ai_summary = f"Group poll shows {buy_pct:.0f}% BUY vs {sell_pct:.0f}% SELL → {direction} GOLD."
    else:
        lvl_parts = [f"{k.upper()}: {v}" for k, v in levels.items()]
        lvl_txt = f" ({', '.join(lvl_parts)})" if lvl_parts else ""
        ai_summary = f"Parsed group prediction: {direction} GOLD{lvl_txt}."

    return {
        "direction": direction,
        "extracted_levels": levels,
        "ai_summary": ai_summary,
    }


def add_group_signal(
    db: Session,
    platform: str,
    group_name: str,
    entry_type: str,
    raw_text: str,
    direction: Optional[str] = None,
    buy_pct: Optional[float] = None,
    sell_pct: Optional[float] = None,
    source_url: Optional[str] = None,
) -> GroupSignalEntry:
    parsed = parse_group_signal_text(raw_text, direction, buy_pct, sell_pct)
    plat = platform.lower().strip() or "telegram"
    grp = group_name.strip() or f"{plat.title()} Group"
    txt = raw_text.strip() or parsed["ai_summary"]

    # Unique hash allowing updated polls with timestamp minute granularity
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M")
    e_hash = hashlib.sha256(f"{plat}|{grp}|{txt}|{stamp}".encode()).hexdigest()

    existing = db.query(GroupSignalEntry).filter(GroupSignalEntry.entry_hash == e_hash).first()
    if existing:
        return existing

    entry = GroupSignalEntry(
        entry_hash=e_hash,
        platform=plat,
        group_name=grp[:128],
        entry_type="poll" if (entry_type == "poll" or buy_pct is not None) else "signal",
        direction=parsed["direction"],
        buy_pct=buy_pct,
        sell_pct=sell_pct,
        extracted_levels=parsed["extracted_levels"],
        raw_text=txt[:1500],
        ai_summary=parsed["ai_summary"],
        source_url=source_url,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry


def sync_public_telegram_channel(db: Session, username: str) -> Dict[str, Any]:
    """Fetch public broadcast messages from https://t.me/s/<username> (public channels only)."""
    clean_user = username.strip().lstrip("@").replace("https://t.me/s/", "").replace("https://t.me/", "").strip("/")
    if not clean_user or not re.match(r"^[A-Za-z0-9_]{4,64}$", clean_user):
        raise ValueError("Invalid public Telegram channel username.")

    ch = db.query(TrackedPublicChannel).filter(TrackedPublicChannel.username == clean_user).first()
    if not ch:
        ch = TrackedPublicChannel(platform="public_telegram", username=clean_user, display_name=f"@{clean_user}")
        db.add(ch)
        db.commit()
        db.refresh(ch)

    url = f"https://t.me/s/{clean_user}"
    try:
        resp = fetch_with_retry(url, timeout=12.0, retries=1)
        soup = BeautifulSoup(resp.text, "html.parser")
        msgs = soup.select(".tgme_widget_message_wrap")
        added = 0
        for wrap in msgs[-12:]:
            txt_el = wrap.select_one(".tgme_widget_message_text")
            if not txt_el:
                continue
            txt = " ".join(txt_el.get_text(" ").split())
            if len(txt) < 12:
                continue
            if not any(k in txt.lower() for k in ("gold", "xau", "buy", "sell", "cpi", "fomc", "nfp", "usd")):
                continue
            msg_link_el = wrap.select_one("a.tgme_widget_message_date")
            msg_url = msg_link_el.get("href") if msg_link_el else url
            e_hash = hashlib.sha256(f"public_telegram|{clean_user}|{msg_url}|{txt[:120]}".encode()).hexdigest()
            if db.query(GroupSignalEntry.id).filter(GroupSignalEntry.entry_hash == e_hash).first():
                continue

            parsed = parse_group_signal_text(txt)
            db.add(
                GroupSignalEntry(
                    entry_hash=e_hash,
                    platform="public_telegram",
                    group_name=f"@{clean_user}",
                    entry_type="signal",
                    direction=parsed["direction"],
                    extracted_levels=parsed["extracted_levels"],
                    raw_text=txt[:1500],
                    ai_summary=parsed["ai_summary"],
                    source_url=msg_url,
                )
            )
            added += 1

        ch.last_synced_at = datetime.now(timezone.utc)
        ch.last_error = None
        db.commit()
        return {"channel": clean_user, "added": added, "status": "ok"}
    except Exception as exc:
        logger.warning(f"Public Telegram sync failed for @{clean_user}: {exc}")
        ch.last_error = str(exc)[:300]
        db.commit()
        return {"channel": clean_user, "added": 0, "status": "error", "error": str(exc)}


def sync_all_public_channels(db: Session) -> Dict[str, Any]:
    channels = db.query(TrackedPublicChannel).all()
    results = []
    for ch in channels:
        results.append(sync_public_telegram_channel(db, ch.username))
    return {"channels": results}


def build_community_polls_summary(db: Session) -> Dict[str, Any]:
    cutoff = datetime.now(timezone.utc) - timedelta(days=7)

    # 1. Platform Live Poll votes (last 7 days)
    votes = (
        db.query(CommunityPollVote)
        .filter(CommunityPollVote.created_at >= cutoff)
        .order_by(desc(CommunityPollVote.created_at))
        .all()
    )

    # 2. Group Signal & Poll entries (Telegram / WhatsApp / Instagram / Public Telegram)
    group_entries = (
        db.query(GroupSignalEntry)
        .order_by(desc(GroupSignalEntry.created_at))
        .limit(50)
        .all()
    )

    # 3. Public TradingView/Social posts
    social_posts = (
        db.query(SocialPost)
        .filter(SocialPost.is_filtered_spam == False)  # noqa: E712
        .order_by(desc(SocialPost.published_at))
        .limit(40)
        .all()
    )

    platforms: Dict[str, Dict[str, Any]] = {
        "telegram": {"label": "Telegram Groups", "buy": 0, "sell": 0, "wait": 0},
        "whatsapp": {"label": "WhatsApp Channels", "buy": 0, "sell": 0, "wait": 0},
        "instagram": {"label": "Instagram Channels", "buy": 0, "sell": 0, "wait": 0},
        "platform_poll": {"label": "Live Platform Poll", "buy": 0, "sell": 0, "wait": 0},
        "tradingview": {"label": "TradingView Crowd", "buy": 0, "sell": 0, "wait": 0},
    }

    total_buy = 0
    total_sell = 0
    total_wait = 0

    for v in votes:
        d = v.vote.upper()
        if d == "BUY":
            platforms["platform_poll"]["buy"] += 1
            total_buy += 1
        elif d == "SELL":
            platforms["platform_poll"]["sell"] += 1
            total_sell += 1
        else:
            platforms["platform_poll"]["wait"] += 1
            total_wait += 1

    for g in group_entries:
        pkey = "telegram" if "telegram" in g.platform else (
            g.platform if g.platform in platforms else "telegram"
        )
        if g.entry_type == "poll" and g.buy_pct is not None and g.sell_pct is not None:
            # Weight percentage poll softly as 1 consensus vote by majority (or proportional)
            if g.buy_pct > g.sell_pct + 5:
                platforms[pkey]["buy"] += 1
                total_buy += 1
            elif g.sell_pct > g.buy_pct + 5:
                platforms[pkey]["sell"] += 1
                total_sell += 1
            else:
                platforms[pkey]["wait"] += 1
                total_wait += 1
        else:
            if g.direction == "BUY":
                platforms[pkey]["buy"] += 1
                total_buy += 1
            elif g.direction == "SELL":
                platforms[pkey]["sell"] += 1
                total_sell += 1
            else:
                platforms[pkey]["wait"] += 1
                total_wait += 1

    for sp in social_posts:
        if not sp.sentiment:
            continue
        cls = sp.sentiment.classification
        if "BULL" in cls:
            platforms["tradingview"]["buy"] += 1
            total_buy += 1
        elif "BEAR" in cls:
            platforms["tradingview"]["sell"] += 1
            total_sell += 1
        else:
            platforms["tradingview"]["wait"] += 1
            total_wait += 1

    grand_total = total_buy + total_sell + total_wait
    buy_pct = round((total_buy / grand_total) * 100.0, 1) if grand_total else 0.0
    sell_pct = round((total_sell / grand_total) * 100.0, 1) if grand_total else 0.0
    wait_pct = round(max(0.0, 100.0 - buy_pct - sell_pct), 1) if grand_total else 0.0

    consensus = "BUY" if buy_pct > sell_pct + 10 else ("SELL" if sell_pct > buy_pct + 10 else "WAIT")

    tracked_channels = db.query(TrackedPublicChannel).all()

    return {
        "consensus": consensus,
        "total_signals": grand_total,
        "buy_count": total_buy,
        "sell_count": total_sell,
        "wait_count": total_wait,
        "buy_pct": buy_pct,
        "sell_pct": sell_pct,
        "wait_pct": wait_pct,
        "platform_breakdown": list(platforms.values()),
        "recent_group_entries": [
            {
                "id": g.id,
                "created_at": g.created_at.isoformat(),
                "platform": g.platform,
                "group_name": g.group_name,
                "entry_type": g.entry_type,
                "direction": g.direction,
                "buy_pct": g.buy_pct,
                "sell_pct": g.sell_pct,
                "extracted_levels": g.extracted_levels or {},
                "raw_text": g.raw_text,
                "ai_summary": g.ai_summary,
                "source_url": g.source_url,
            }
            for g in group_entries[:20]
        ],
        "recent_votes_count": len(votes),
        "tracked_public_channels": [
            {
                "id": c.id,
                "username": c.username,
                "last_synced_at": c.last_synced_at.isoformat() if c.last_synced_at else None,
                "last_error": c.last_error,
            }
            for c in tracked_channels
        ],
    }
