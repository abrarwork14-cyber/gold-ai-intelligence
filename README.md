---
title: GOLD AI INTELLIGENCE
emoji: 🥇
colorFrom: gray
colorTo: gray
sdk: docker
app_port: 7860
pinned: false
---

# GOLD AI INTELLIGENCE

**Institutional Gold (XAUUSD) Market Research, Global News Intelligence & Calibrated AI Prediction Platform**

## Strict Independence & Safety Guarantees
- **Standalone Architecture**: Completely independent of any trading bot, MT5 terminal, or broker execution API.
- **No Order Execution**: Research, evidence aggregation, and probability forecasting only.
- **Evidence & Transparency**: Never fabricates live quotes, news, institutional transactions, or uncalibrated ML probabilities. Missing or delayed data is explicitly flagged.

---

## Project Structure
```
gold-ai-intelligence/
├── backend/app/
│   ├── main.py              # FastAPI app + WebSocket live stream + scheduler
│   ├── config.py            # Environment-driven configuration (.env)
│   ├── database/            # SQLAlchemy engine & session management
│   ├── models/              # 17 relational models (MarketPrices, AIPredictions, etc.)
│   ├── data_sources/        # Yahoo Finance, FRED, CFTC COT, ETFs, RSS, Calendar, Reddit
│   ├── intelligence/        # News classifier, event scenario engine, social NLP
│   ├── analysis/            # Technical indicators + BOS/MSS/FVG/Order Blocks/Sessions
│   ├── ai_engine/           # Chronological ML training & isotonic/sigmoid calibration
│   ├── prediction/          # Multi-horizon ensemble & immutable performance ledger
│   ├── reports/             # 13-section institutional dossier generator
│   ├── notifications/       # Dashboard, Telegram & SMTP alert dispatcher
│   └── background_jobs/     # APScheduler periodic synchronization
├── frontend/src/            # React + TypeScript + Tailwind + Lightweight Charts
├── ml_models/               # Saved calibrated models & evaluation metadata
├── reports/                 # Generated Markdown research dossiers
└── tests/                   # Automated pytest verification suite
```

---

## Quick Start (Windows)

1. **Configure Environment**:
   ```powershell
   copy .env.example .env
   ```
   Optional API keys (`FRED_API_KEY`, `NEWSAPI_KEY`, `FINNHUB_API_KEY`, `ALPHA_VANTAGE_API_KEY`, `YOUTUBE_API_KEY`, `TELEGRAM_BOT_TOKEN`) can be added to `.env`. Free public feeds (Yahoo Finance, FRED DFII10 CSV, CFTC Disaggregated COT, FairEconomy Macro Calendar, Federal Reserve/BLS/MarketWatch/FXStreet RSS, Reddit public JSON) operate without paid keys.

2. **Start Both Backend & Frontend**:
   Run `start_all.bat` (or run `start_backend.bat` and `start_frontend.bat` separately).
   - Backend API & Docs: `http://127.0.0.1:8000/docs`
   - Frontend Terminal: `http://127.0.0.1:5173`

3. **Run Tests**:
   ```powershell
   .\venv\Scripts\pytest.exe tests -v
   ```

---

## API Source Capabilities & Limitations
- **Yahoo Finance (`yfinance`)**: Delayed quotes. `XAUUSD=X` is an OTC spot proxy without volume; `GC=F` reflects COMEX futures contracts and exchange futures volume (never mislabeled as spot volume).
- **FRED (`DFII10`)**: Official 10-Year TIPS real yield (updates daily with 1-business-day lag).
- **CFTC Disaggregated COT**: Official public Socrata API (`72hh-3qpy`). Tuesday positioning released Fridays 15:30 ET (3-day reporting lag).
- **Gold ETFs (`GLD`, `IAU`, `GLDM`, `SGOL`)**: Delayed daily ETF dollar-volume flow proxies.
- **Public Financial RSS**: Official Fed/BLS releases and public market RSS headlines/summaries only; paywalls are never bypassed.
- **Reddit Public JSON**: Sampled public retail sentiment; spam/bot posts filtered; post volume does not equal capital positioning.
