import smtplib
from email.message import EmailMessage
from typing import Any, Dict, Optional
from sqlalchemy.orm import Session

from app.config import get_settings
from app.data_sources.base import fetch_with_retry
from app.models.entities import Notification, UserSettings
from app.utils.logger import logger


def create_notification(
    db: Session,
    event_type: str,
    title: str,
    message: str,
    severity: str = "INFO",
    metadata: Optional[Dict[str, Any]] = None,
) -> Notification:
    notif = Notification(
        event_type=event_type,
        severity=severity,
        title=title[:256],
        message=message,
        channel="dashboard",
        delivered=True,
        metadata_json=metadata or {},
    )
    db.add(notif)
    db.commit()
    db.refresh(notif)

    _dispatch_external_channels(db, title, message)
    return notif


def _dispatch_external_channels(db: Session, title: str, message: str) -> None:
    settings = get_settings()
    pref = db.query(UserSettings).filter(UserSettings.key == "preferences").first()
    prefs = pref.value if pref and isinstance(pref.value, dict) else {}

    if prefs.get("telegram_enabled") and settings.TELEGRAM_BOT_TOKEN and settings.TELEGRAM_CHAT_ID:
        try:
            url = f"https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}/sendMessage"
            import httpx
            with httpx.Client(timeout=10.0) as client:
                client.post(
                    url,
                    json={"chat_id": settings.TELEGRAM_CHAT_ID, "text": f"[GOLD AI] {title}\n{message}"},
                )
        except Exception as exc:
            logger.warning(f"Telegram alert delivery failed: {exc}")

    if (
        prefs.get("email_enabled")
        and settings.SMTP_HOST
        and settings.SMTP_USER
        and settings.SMTP_PASSWORD
        and settings.ALERT_EMAIL_TO
    ):
        try:
            msg = EmailMessage()
            msg["Subject"] = f"[GOLD AI INTELLIGENCE] {title}"
            msg["From"] = settings.SMTP_USER
            msg["To"] = settings.ALERT_EMAIL_TO
            msg.set_content(message)
            with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=10) as server:
                server.starttls()
                server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
                server.send_message(msg)
        except Exception as exc:
            logger.warning(f"Email alert delivery failed: {exc}")
