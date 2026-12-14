import sys
from pathlib import Path
from datetime import datetime, timezone

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

# Ensure backend/ is importable
BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database.session import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models.entities import MarketPrice, InstitutionalPosition  # noqa: E402
from app.intelligence.news_classifier import classify_news_article  # noqa: E402
from app.intelligence.sentiment_analyzer import classify_social_post, is_spam_or_bot  # noqa: E402
from app.intelligence.event_analyzer import analyze_post_event, build_pre_event_scenarios  # noqa: E402
from app.analysis.technical import compute_technical_snapshot  # noqa: E402
from app.ai_engine import quant_models  # noqa: E402
from app.prediction.ensemble import generate_ensemble_prediction, compute_performance_report  # noqa: E402
from app.reports import generator as report_generator  # noqa: E402

TEST_DB_URL = "sqlite:///./data/test_gold_intelligence.db"


@pytest.fixture()
def db_session():
    engine = create_engine(TEST_DB_URL, connect_args={"check_same_thread": False})
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = TestingSession()
    try:
        yield db
    finally:
        db.close()
        engine.dispose()
        test_db_file = Path("data/test_gold_intelligence.db")
        if test_db_file.exists():
            test_db_file.unlink()


def _seed_synthetic_bars(db, count: int = 160):
    rng = pd.date_range("2026-01-01", periods=count, freq="1h", tz="UTC")
    price = 2650.0
    for i, ts in enumerate(rng):
        step = np.sin(i / 6.0) * 4.5 + 0.25
        o = price
        c = price + step
        h = max(o, c) + 2.0
        l = min(o, c) - 2.0
        db.add(
            MarketPrice(
                symbol="XAUUSD",
                instrument_type="spot",
                timeframe="1h",
                timestamp=ts.to_pydatetime(),
                open=round(o, 2),
                high=round(h, 2),
                low=round(l, 2),
                close=round(c, 2),
                volume=None,
                data_quality="historical",
                source="test_fixture",
            )
        )
        price = c
    db.commit()


def test_health_and_isolation():
    client = TestClient(app)
    res = client.get("/api/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["independent_mode"] is True
    assert body["broker_execution"] == "disabled"


def test_news_classification_distinguishes_opinion_and_bias():
    bull = classify_news_article(
        "Federal Reserve signals rate cut as Treasury yields fall",
        "Policymakers noted cooling inflation supports easing.",
        "Federal Reserve",
    )
    assert bull["gold_bias"] == "BULLISH_GOLD"
    assert bull["claim_type"] == "official_announcement"

    opinion = classify_news_article(
        "Goldman strategist sees gold rising on safe haven demand",
        "Analyst forecast targets higher bullion prices.",
        "MarketWatch",
    )
    assert opinion["claim_type"] == "analyst_opinion"


def test_social_spam_filter_and_sentiment():
    spam, reason = is_spam_or_bot("Join my telegram for 100% win rate guaranteed profit!", "bot1")
    assert spam is True
    assert reason is not None

    clean_res = classify_social_post("Bullish breakout on XAUUSD as Fed rate cuts approach", "retail")
    assert "BULLISH" in clean_res["classification"]
    assert "fed_policy" in clean_res["narrative_tags"]


def test_event_scenarios_and_post_surprise():
    scen = build_pre_event_scenarios("US CPI m/m", "0.3%", "0.2%")
    assert "bullish_scenario" in scen
    assert "bullish_invalidation" in scen

    post = analyze_post_event("US CPI m/m", "0.3%", "0.2%", "0.4%")
    assert post["surprise"] == pytest.approx(0.2)
    assert post["surprise_direction"] == "BEAT"


def test_technical_ml_ensemble_and_reports(db_session, tmp_path, monkeypatch):
    test_model_dir = tmp_path / "models"
    test_model_dir.mkdir(parents=True, exist_ok=True)
    test_reports_dir = tmp_path / "reports"
    test_reports_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(quant_models, "MODEL_DIR", test_model_dir)
    monkeypatch.setattr(quant_models, "META_PATH", test_model_dir / "training_metadata.json")
    monkeypatch.setattr(report_generator, "REPORTS_DIR", test_reports_dir)

    _seed_synthetic_bars(db_session, 160)
    db_session.add(
        InstitutionalPosition(
            report_date=datetime(2026, 1, 6, tzinfo=timezone.utc),
            managed_money_long=210000,
            managed_money_short=45000,
            managed_money_net=165000,
            weekly_change_mm_net=12000,
            long_short_ratio=4.67,
            bias="BULLISH",
            source="CFTC Disaggregated COT",
        )
    )
    db_session.commit()

    tech = compute_technical_snapshot(db_session, "XAUUSD", "1h")
    assert tech is not None
    assert tech["rsi_14"] is not None
    assert tech["atr_14"] is not None

    # Preliminary prediction before ML training
    prelim = generate_ensemble_prediction(db_session, "1h")
    assert prelim.model_status == "preliminary_rule_based"
    assert prelim.bullish_probability is None  # never invented

    # Chronological ML calibration
    train_res = quant_models.train_and_calibrate_models(db_session)
    assert train_res["status"] == "calibrated"
    assert len(train_res["models"]) >= 1

    # Calibrated prediction
    calib = generate_ensemble_prediction(db_session, "1h")
    assert calib.model_status == "calibrated_ml_ensemble"
    assert calib.bullish_probability is not None
    assert calib.bearish_probability is not None

    perf = compute_performance_report(db_session)
    assert perf["metrics"]["total_predictions"] >= 2

    rep = report_generator.generate_research_report(db_session, "daily_outlook")
    assert rep.id is not None
    assert "executive_summary" in rep.sections
    assert (test_reports_dir / Path(rep.markdown_path).name).exists()

    # Verify single-page /api/simple-dashboard endpoint
    def _override_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = _override_db
    try:
        client = TestClient(app)
        resp = client.get("/api/simple-dashboard?timeframe=1h")
        assert resp.status_code == 200
        payload = resp.json()
        assert payload["hero_signal"]["action"] in ("BUY", "SELL", "WAIT")
        assert len(payload["predictions_by_group"]) == 4
        assert all(g["id"] != "internet_analysts" for g in payload["predictions_by_group"])
        assert "current_news" in payload["news_center"]
        assert "upcoming_news" in payload["news_center"]
        assert "past_news" in payload["news_center"]
        assert "crowd_positioning" in payload["news_spike"]
        assert "volatility_stats" in payload["news_spike"]
        assert "upcoming_news" in payload["news_center"]
        assert "past_news" in payload["news_center"]
        assert "current_news" in payload["news_center"]
        assert "auto_research_poll" in payload
        assert payload["auto_research_poll"]["verdict"] in ("BUY", "SELL", "WAIT")
        assert "community_polls" in payload

        # Test live poll vote & Telegram/WhatsApp group signal parsing
        v_resp = client.post("/api/polls/vote", json={"vote": "BUY", "timeframe": "1h"})
        assert v_resp.status_code == 200
        assert v_resp.json()["community_polls"]["buy_count"] >= 1

        g_resp = client.post(
            "/api/group-signals",
            json={
                "platform": "telegram",
                "group_name": "Gold VIP",
                "entry_type": "signal",
                "raw_text": "XAUUSD Buy 3715 TP 3735 SL 3705",
            },
        )
        assert g_resp.status_code == 200
        assert g_resp.json()["direction"] == "BUY"
    finally:
        app.dependency_overrides.clear()
