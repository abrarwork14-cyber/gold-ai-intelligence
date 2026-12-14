from apscheduler.schedulers.background import BackgroundScheduler
from app.config import get_settings
from app.database.session import SessionLocal
from app.data_sources.market_data import sync_market_data
from app.data_sources.news_data import sync_news_feeds
from app.data_sources.calendar_data import sync_economic_calendar
from app.data_sources.institutional_data import sync_institutional_all
from app.data_sources.social_data import sync_social_sentiment
from app.analysis.technical import compute_technical_snapshot
from app.prediction.ensemble import evaluate_matured_predictions
from app.utils.logger import logger

scheduler = BackgroundScheduler(timezone="UTC")


def _job_market_sync():
    db = SessionLocal()
    try:
        sync_market_data(db)
        compute_technical_snapshot(db, "XAUUSD", "1h")
        evaluate_matured_predictions(db)
    except Exception as exc:
        logger.error(f"Scheduled market sync failed: {exc}")
    finally:
        db.close()


def _job_news_sync():
    db = SessionLocal()
    try:
        sync_news_feeds(db)
    except Exception as exc:
        logger.error(f"Scheduled news sync failed: {exc}")
    finally:
        db.close()


def _job_calendar_sync():
    db = SessionLocal()
    try:
        sync_economic_calendar(db)
    except Exception as exc:
        logger.error(f"Scheduled calendar sync failed: {exc}")
    finally:
        db.close()


def _job_sentiment_sync():
    db = SessionLocal()
    try:
        sync_social_sentiment(db)
    except Exception as exc:
        logger.error(f"Scheduled sentiment sync failed: {exc}")
    finally:
        db.close()


def _job_institutional_sync():
    db = SessionLocal()
    try:
        sync_institutional_all(db)
    except Exception as exc:
        logger.error(f"Scheduled institutional sync failed: {exc}")
    finally:
        db.close()


def start_scheduler():
    if scheduler.running:
        return
    settings = get_settings()
    scheduler.add_job(_job_market_sync, "interval", minutes=settings.MARKET_SYNC_INTERVAL_MIN, id="market_sync", replace_existing=True)
    scheduler.add_job(_job_news_sync, "interval", minutes=settings.NEWS_SYNC_INTERVAL_MIN, id="news_sync", replace_existing=True)
    scheduler.add_job(_job_calendar_sync, "interval", minutes=settings.CALENDAR_SYNC_INTERVAL_MIN, id="calendar_sync", replace_existing=True)
    scheduler.add_job(_job_sentiment_sync, "interval", minutes=settings.SENTIMENT_SYNC_INTERVAL_MIN, id="sentiment_sync", replace_existing=True)
    scheduler.add_job(_job_institutional_sync, "interval", minutes=settings.INSTITUTIONAL_SYNC_INTERVAL_MIN, id="inst_sync", replace_existing=True)
    scheduler.start()
    logger.info("Background intelligence scheduler started.")


def stop_scheduler():
    if scheduler.running:
        scheduler.shutdown(wait=False)
