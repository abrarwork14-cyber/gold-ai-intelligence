"""Initial intelligence synchronization & ML calibration script."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.database.session import SessionLocal, init_db  # noqa: E402
from app.data_sources.base import ensure_data_source_catalog  # noqa: E402
from app.data_sources.market_data import sync_market_data  # noqa: E402
from app.data_sources.news_data import sync_news_feeds  # noqa: E402
from app.data_sources.calendar_data import sync_economic_calendar  # noqa: E402
from app.data_sources.institutional_data import sync_institutional_all  # noqa: E402
from app.data_sources.social_data import sync_social_sentiment  # noqa: E402
from app.analysis.technical import compute_technical_snapshot  # noqa: E402
from app.ai_engine.quant_models import train_and_calibrate_models  # noqa: E402
from app.prediction.ensemble import generate_ensemble_prediction  # noqa: E402
from app.reports.generator import generate_research_report  # noqa: E402


def main():
    init_db()
    db = SessionLocal()
    try:
        ensure_data_source_catalog(db)
        print("1. Syncing market data...")
        print(sync_market_data(db))
        print("2. Computing technical snapshot...")
        print(compute_technical_snapshot(db, "XAUUSD", "1h") is not None)
        print("3. Syncing news feeds...")
        print(sync_news_feeds(db))
        print("4. Syncing economic calendar...")
        print(sync_economic_calendar(db))
        print("5. Syncing institutional CFTC/ETFs...")
        print(sync_institutional_all(db))
        print("6. Syncing social sentiment...")
        print(sync_social_sentiment(db))
        print("7. Training & calibrating ML models...")
        print(train_and_calibrate_models(db))
        print("8. Generating initial 1H ensemble prediction...")
        pred = generate_ensemble_prediction(db, "1h")
        print(f"Direction={pred.direction}, Status={pred.model_status}, Conf={pred.confidence_score}")
        print("9. Generating Daily Outlook report...")
        rep = generate_research_report(db, "daily_outlook")
        print(f"Report ID={rep.id}, Path={rep.markdown_path}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
