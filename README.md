# Multi-Broker Trading Bot

منصة تداول آلي متعددة الوسطاء تدعم **Binance** (Spot / Testnet + OCO + Futures) و **Exness** (Direct API + MT5) و **Capital.com** (مع تجديد الجلسة التلقائي كل 9 دقائق) بالإضافة إلى محرك **Paper Trading**، و **Multi-Broker Backtesting** مع **Parameter Grid Search**، واستراتيجية **AI Decision** الاختيارية عبر واجهة برمجية موحدة (`BaseBroker`).

## أبرز المميزات (Highlights)

- **غرفة القيادة (Command Center):** لوحة مؤسسية بثلاثة أعمدة مع ثيمين (`Desk` و `Terminal`)، فلترة مترابطة حسب الأصل، رسم الأرباح والخسائر التفاعلي، وتصدير **CSV** مباشر.
- **أوامر OCO أصلية على Binance Spot:** عند فتح صفقة شراء على `Binance Testnet / Live` مع تحديد `SL` و `TP` يتم مطابقة الكمية والسعر مع فلاتر `LOT_SIZE` / `PRICE_FILTER` وإرسال أمر `POST /api/v3/orderList/oco` تلقائياً لحماية الصفقة على خوادم Binance.
- **فحص الوسطاء الحي (Verify & Dry-Run):** اختبار شامل من بطاقة كل وسيط (`Ping`، الرصيد، الشموع، فلاتر `exchangeInfo`، واختبار توقيع `POST /api/v3/order/test` بدون إنفاق أموال).
- **5 استراتيجيات جاهزة:** `EMA Crossover`، `RSI Mean Reversion`، `Trend Pullback (EMA50+RSI)`، `Bollinger Breakout`، و `AI Decision (LLM + Multi-Factor Quant)` مع دعم اختياري لـ **Gemini** أو أي API متوافق مع **OpenAI**.
- **تنفيذ متعدد الأزواج (Multi-Symbol Sleeves):** تشغيل عدة أزواج بالتوازي مع منع التكرار، فترة تهدئة (`Cooldown`)، إغلاق تلقائي للـ `SL/TP/Trailing Stop`، وقفل الخسارة اليومية (`Daily Drawdown Guard`).
- **تنبيهات فورية وحفظ دائم:** تنبيهات **Telegram / Discord**، وحفظ كامل في **SQLite (WAL)** + جاهزية للنشر **24/7 على VPS عبر Docker** (انظر [deploy/VPS_DEPLOY.md](deploy/VPS_DEPLOY.md)).

## المعمارية (Architecture)

```text
trading-bot/
├── app/
│   ├── ai/                      # Optional Gemini / OpenAI-compatible AIAdvisor
│   ├── analytics/               # Command Center metrics & trade blotter aggregation
│   ├── brokers/
│   │   ├── base.py              # BaseBroker ABC interface + verify_connection()
│   │   ├── registry.py          # Central broker registry & SQLite state persistence
│   │   ├── paper.py             # Paper Trading simulator + auto SL/TP & Trailing Stop
│   │   ├── binance/             # Spot (+ native OCO), Futures (USDT-M), WebSocket
│   │   ├── exness/              # Direct REST API + optional Windows MT5 bridge
│   │   └── capital/             # REST API (<10m auto session refresh) + WebSocket
│   ├── indicators/              # SMA, EMA, RSI, ATR, Bollinger Bands
│   ├── strategies/              # EMA, RSI, Trend Pullback, Bollinger, AI Decision
│   ├── risk/                    # Position sizing, daily drawdown guard, cost estimator
│   ├── backtesting/             # Historical backtest, Grid Search & 3-broker comparison
│   ├── execution/               # Multi-Symbol Sleeves runner & SL/TP watcher
│   ├── notifications/           # Telegram & Discord webhook alerts
│   ├── database/                # SQLite (WAL) orders, backtests & kv_state store
│   └── api/                     # FastAPI REST, CSV exports & WebSocket streams
├── deploy/                      # 24/7 VPS Docker & Caddy HTTPS deployment guide
├── frontend/                    # React + Vite + TypeScript + Tailwind RTL/LTR UI
├── tests/                       # Pytest unit & API integration tests
└── docker-compose.yml
```

## التشغيل المحلي (Local Development)

### تشغيل سريع عبر السكربتات (Start / Stop / Restart / Status / Logs)

- **Windows PowerShell:**
  ```powershell
  .\bot.ps1 start      # تشغيل Backend (:8000) و Frontend (:5173)
  .\bot.ps1 status     # عرض حالة الخادمين
  .\bot.ps1 restart    # إعادة التشغيل
  .\bot.ps1 logs       # عرض آخر السجلات
  .\bot.ps1 stop       # إيقاف المشروع بالكامل
  ```
- **Windows CMD (أو النقر المزدوج لقائمة تفاعلية):**
  ```cmd
  bot.bat start
  bot.bat restart
  bot.bat stop
  ```
- **Linux / macOS / Git Bash:**
  ```bash
  chmod +x bot.sh
  ./bot.sh start
  ./bot.sh restart
  ./bot.sh stop
  ```

### 1. Backend (FastAPI)

```powershell
copy .env.example .env
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

> **ملاحظة:** بيانات سوق Binance العامة ومحرك Paper Trading والاختبار التاريخي تعمل مباشرة **بدون مفاتيح API**. للربط مع **Binance Spot Testnet**، أنشئ مفاتيح مجانية من [testnet.binance.vision](https://testnet.binance.vision/) وأدخلها من زر `مفاتيح API` ثم اضغط `فحص تجريبي (Verify)`.

### 2. Frontend (React + Vite)

```powershell
cd frontend
npm run dev
```

افتح المتصفح على: `http://localhost:5173`

### 3. النشر عبر Docker / VPS 24/7

```bash
cp .env.example .env
docker compose up -d --build
```

- الواجهة الأمامية: `http://localhost:3000`
- توثيق API (Swagger): `http://localhost:8000/docs`
- دليل النشر الكامل على VPS مع HTTPS و `API_AUTH_TOKEN`: [deploy/VPS_DEPLOY.md](deploy/VPS_DEPLOY.md)

## تشغيل الاختبارات (Tests)

```powershell
.\.venv\Scripts\pytest.exe -v
```
