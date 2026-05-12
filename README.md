# SmartFlow AI — NQ Day Trading Assistant

AI-powered NASDAQ 100 futures trading assistant based on Smart Money Concepts (SMC).

## Quick Start

### 1. Backend Setup

```bash
cd backend
python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate
pip install -r requirements.txt

# Configure environment
cp .env.example .env
# Edit .env with your API keys

# Start PostgreSQL and create database
createdb smartflow
psql smartflow < ../database/schema.sql

# Run backend
python main.py
```

### 2. Frontend Setup

```bash
cd frontend
npm install
npm run dev
```

Open: http://localhost:5173

---

## Environment Variables

| Variable | Required | Description |
|---|---|---|
| `ANTHROPIC_API_KEY` | ✅ | Claude API key for AI analysis |
| `TV_USERNAME` | ✅ | TradingView username (tvdatafeed) |
| `TV_PASSWORD` | ✅ | TradingView password |
| `FINNHUB_API_KEY` | Recommended | News and economic calendar |
| `DATABASE_URL` | ✅ | PostgreSQL connection string |
| `IBKR_PAPER_MODE` | — | `true` for paper trading (default: true) |

---

## Architecture

```
Frontend (React + TypeScript)
  ├── Dashboard     — Live charts + active signal + news
  ├── Backtesting   — Historical SMC strategy testing
  ├── Signal History — Past AI signals log
  └── Settings      — Configuration and API keys

Backend (FastAPI + Python)
  ├── SMC Engine
  │   ├── bias.py        — HTF bias detection (HH/HL/LH/LL)
  │   ├── liquidity.py   — SSL/BSL level detection
  │   ├── sweeps.py      — Liquidity sweep detection
  │   ├── structure.py   — MSS + BOS detection
  │   └── confluences.py — FVG, OB, Premium/Discount, HTF POI
  ├── AI Engine
  │   ├── claude_technical.py — SMC setup validation
  │   └── claude_news.py      — News analysis with web_search
  ├── Data
  │   └── tv_fetcher.py  — TradingView OHLCV data
  └── Broker
      └── ibkr_connector.py — IBKR TWS/Gateway integration
```

## Signal Logic

A trade signal requires ALL of:
1. HTF Bias (Daily confirmed by Weekly) → BULLISH or BEARISH
2. Liquidity Sweep in bias direction
3. Market Structure Shift (MSS) after sweep
4. Break of Structure (BOS) confirming MSS
5. ≥2 confluences: FVG, Order Block, Discount/Premium, HTF POI
6. Price returned to entry zone
7. Claude AI validates setup (technical + news)
8. Minimum 2.0 RR ratio

## Important Notes

- **Never sends orders without user confirmation** — all IBKR orders require a button click
- **Default to paper trading** — `IBKR_PAPER_MODE=true`
- **News analysis is mandatory** — every ENTER signal runs Claude web_search
- **Zero lookahead bias** — backtest processes strictly candle by candle

## IBKR Connection Ports

| Mode | Platform | Port |
|---|---|---|
| Paper | TWS | 7497 |
| Paper | IB Gateway | 4002 |
| Live | TWS | 7496 |
| Live | IB Gateway | 4001 |
