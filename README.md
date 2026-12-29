# Multi-Broker Trading Bot

منصة تداول آلي متعددة الوسطاء تدعم **Binance** و **Exness** و **Capital.com** بالإضافة إلى محرك **Paper Trading** و **Multi-Broker Backtesting** عبر واجهة برمجية موحدة (`BaseBroker`).

## المعمارية (Architecture)

```text
trading-bot/
├── app/
│   ├── brokers/
│   │   ├── base.py              # BaseBroker ABC interface
│   │   ├── registry.py          # Central broker registry & config export
│   │   ├── paper.py             # Full Paper Trading simulator + live Binance price feed
│   │   ├── binance/             # Spot, Futures (USDT-M), WebSocket auto-reconnect
│   │   ├── exness/              # Direct REST API + optional Windows MT5 bridge
│   │   └── capital/             # REST API with <10-min auto session refresh + WebSocket
│   ├── indicators/              # SMA, EMA, RSI, ATR, Bollinger Bands
│   ├── strategies/              # EMA Crossover, RSI Mean Reversion
│   ├── risk/                    # Position sizing, drawdown guards, cost estimator
│   ├── backtesting/             # Historical backtest & 3-broker net cost comparison
│   ├── execution/               # Automated Strategy Bot Runner
│   ├── database/                # SQLite order & backtest history store
│   └── api/                     # FastAPI REST + WebSocket endpoints
├── frontend/                    # React + Vite + TypeScript + Tailwind RTL/LTR dashboard
├── tests/                       # Pytest unit & integration tests
└── docker-compose.yml
```

## التشغيل المحلي (Local Development)

### 1. Backend (FastAPI)

```powershell
copy .env.example .env
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

> **ملاحظة:** بيانات سوق Binance العامة ومحرك Paper Trading والاختبار التاريخي تعمل مباشرة **بدون الحاجة لأي مفاتيح API**. لتنفيذ الأوامر على Binance Testnet، أضف `BINANCE_API_KEY` و `BINANCE_API_SECRET` في ملف `.env` أو من خلال نافذة `API Keys` في الواجهة.

### 2. Frontend (React + Vite)

```powershell
cd frontend
npm run dev
```

افتح المتصفح على: `http://localhost:5173`

### 3. التشغيل عبر Docker

```powershell
copy .env.example .env
docker compose up --build
```

- الواجهة الأمامية: `http://localhost:3000`
- توثيق API (Swagger): `http://localhost:8000/docs`

## تشغيل الاختبارات (Tests)

```powershell
.\.venv\Scripts\pytest.exe -v
```
