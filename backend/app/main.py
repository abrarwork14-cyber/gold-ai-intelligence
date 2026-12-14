import asyncio
import gc
import os
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.routes import build_overview_payload, router as api_router
from app.background_jobs.scheduler import start_scheduler, stop_scheduler
from app.config import BASE_DIR, get_settings
from app.data_sources.base import ensure_data_source_catalog
from app.database.session import SessionLocal, init_db
from app.models.entities import EconomicEvent, MarketPrice
from app.utils.logger import logger

settings = get_settings()


def _bootstrap_initial_sync_if_empty() -> None:
    """Populate initial market, calendar, news, institutional & ML predictions on fresh cloud boot."""
    db = SessionLocal()
    try:
        ev_count = db.query(EconomicEvent).count()
        mp_count = db.query(MarketPrice).count()
        if ev_count > 0 and mp_count > 0:
            return
        logger.info("Fresh database detected — running background bootstrap sync...")
        from app.analysis.technical import compute_technical_snapshot
        from app.ai_engine.quant_models import train_and_calibrate_models
        from app.data_sources.calendar_data import sync_economic_calendar
        from app.data_sources.institutional_data import sync_institutional_all
        from app.data_sources.market_data import sync_market_data
        from app.data_sources.news_data import sync_news_feeds
        from app.data_sources.social_data import sync_social_sentiment
        from app.prediction.ensemble import generate_ensemble_prediction

        sync_economic_calendar(db)
        sync_news_feeds(db)
        sync_market_data(db)
        sync_institutional_all(db)
        sync_social_sentiment(db)
        compute_technical_snapshot(db, "XAUUSD", "1h")
        gc.collect()
        train_and_calibrate_models(db)
        gc.collect()
        for tf in ("5m", "15m", "30m", "1h", "4h", "1d"):
            try:
                generate_ensemble_prediction(db, tf)
            except Exception:
                pass
        gc.collect()
        logger.info("Initial bootstrap sync completed.")
    except Exception as exc:
        logger.warning(f"Bootstrap sync error: {exc}")
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    db = SessionLocal()
    try:
        ensure_data_source_catalog(db)
    finally:
        db.close()
    if not os.environ.get("PYTEST_CURRENT_TEST"):
        threading.Thread(target=_bootstrap_initial_sync_if_empty, daemon=True).start()
    start_scheduler()
    logger.info("GOLD AI INTELLIGENCE backend initialized (Standalone Research Mode).")
    yield
    stop_scheduler()


app = FastAPI(
    title="GOLD AI INTELLIGENCE API",
    description="Standalone Institutional Gold (XAUUSD) Research & AI Prediction Platform. No broker or MT5 connectivity.",
    version="1.0.0",
    lifespan=lifespan,
)

cors_origins = settings.cors_origin_list
allow_all = "*" in cors_origins
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if allow_all else cors_origins,
    allow_credentials=not allow_all,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)


@app.websocket("/ws/live")
async def live_stream(websocket: WebSocket):
    await websocket.accept()
    try:
        while True:
            db = SessionLocal()
            try:
                payload = build_overview_payload(db)
            finally:
                db.close()
            await websocket.send_json({"type": "overview_update", "payload": payload})
            await asyncio.sleep(30)
    except WebSocketDisconnect:
        pass
    except Exception as exc:
        logger.debug(f"WebSocket closed: {exc}")


# Serve built React frontend in single-container production deployments (e.g. HF Spaces / Docker / VPS)
_DIST_CANDIDATES = [
    BASE_DIR / "frontend" / "dist",
    Path("/app/frontend/dist"),
]
_FRONTEND_DIST = next((p for p in _DIST_CANDIDATES if (p / "index.html").exists()), None)

if _FRONTEND_DIST is not None:
    assets_dir = _FRONTEND_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str):
        if full_path.startswith(("api/", "ws/")):
            raise HTTPException(status_code=404, detail="Not found")
        dist_root = _FRONTEND_DIST.resolve()
        target = (dist_root / full_path).resolve()
        if full_path and target.is_relative_to(dist_root) and target.is_file():
            return FileResponse(str(target))
        return FileResponse(str(dist_root / "index.html"))
