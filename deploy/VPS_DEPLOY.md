# دليل النشر والتشغيل 24/7 على سيرفر VPS عبر Docker

هذا الدليل يوضح كيفية تشغيل **Multi-Broker Trading Bot** بشكل دائم (24/7) وآمن على أي سيرفر Linux VPS (مثل Ubuntu 22.04 / 24.04) مع حماية الـ API برمز أمان `API_AUTH_TOKEN` وشهادة HTTPS تلقائية.

---

## 1. المتطلبات على السيرفر
- سيرفر Ubuntu 22.04 / 24.04 (يكفي 1 vCPU و 1–2 GB RAM).
- تثبيت Docker و Docker Compose:

```bash
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker $USER
newgrp docker
```

---

## 2. سحب المشروع وتجهيز ملف `.env`

```bash
git clone https://github.com/mPhpMaster/trading-bot-py.git
cd trading-bot-py
cp .env.example .env
```

ولّد رمز أمان قوي لحماية أوامر التداول (`POST / PUT / DELETE`):

```bash
openssl rand -hex 32
```

افتح `.env` وعدّل القيم الأساسية:

```env
APP_ENV=production
API_AUTH_TOKEN=PUT_YOUR_GENERATED_64_HEX_TOKEN_HERE
CORS_ORIGINS=https://bot.yourdomain.com

# Binance Spot Testnet (ابدأ بالتستنت قبل Live)
BINANCE_MODE=testnet
BINANCE_API_KEY=your_testnet_api_key
BINANCE_API_SECRET=your_testnet_api_secret

# اختياري: AI Decision Strategy
AI_PROVIDER=gemini
AI_MODEL=gemini-3.5-flash-lite
GEMINI_API_KEY=
```

> **مهم أمنياً:** في `docker-compose.yml`، الـ Backend يرتبط افتراضياً بـ `127.0.0.1:8010` فقط ولا يُفتح للإنترنت مباشرة، بينما واجهة Nginx (على المنفذ `3000`) هي التي تمرر `/api/*` داخلياً بأمان.

---

## 3. التشغيل الدائم (24/7)

```bash
docker compose up -d --build
docker compose ps
docker compose logs -f backend
```

للتحقق من صحة السيرفر محلياً:

```bash
curl http://127.0.0.1:8010/api/health
# Expected: {"status":"ok","service":"multi-broker-trading-bot"}
```

---

## 4. تفعيل HTTPS تلقائياً باستخدام Caddy

```bash
sudo apt update && sudo apt install -y caddy
sudo cp deploy/Caddyfile.example /etc/caddy/Caddyfile
sudo nano /etc/caddy/Caddyfile   # عدّل bot.yourdomain.com إلى دومينك
sudo systemctl reload caddy
```

افتح الجدار الناري للـ SSH و HTTP/HTTPS فقط (لا تفتح المنفذ 8000 أو 3000 للعامة):

```bash
sudo ufw allow OpenSSH
sudo ufw allow 80
sudo ufw allow 443
sudo ufw enable
```

---

## 5. ربط الواجهة مع `API_AUTH_TOKEN`

1. افتح الداشبورد عبر `https://bot.yourdomain.com`.
2. اضغط على زر **الإعدادات (Settings)** في الشريط العلوي.
3. انتقل إلى تبويب **AI والأمان (AI & Security)**.
4. أدخل نفس قيمة `API_AUTH_TOKEN` الموجودة في `.env` واضغط **حفظ**.
5. سيقوم المتصفح تلقائياً بإرسال الرمز في الترويسة `X-API-Key` مع كل أمر تداول أو تعديل إعدادات.

---

## 6. النسخ الاحتياطي والتحديث

- قاعدة البيانات والوضع المحفوظ يقعان في `./data/trading_bot.db` (مربوط عبر Docker Volume).
- للنسخ الاحتياطي الآمن لقاعدة بيانات SQLite (WAL):

```bash
sqlite3 data/trading_bot.db ".backup data/backup_$(date +%F).db"
```

- لتحديث البوت لآخر إصدار من GitHub دون فقدان البيانات:

```bash
git pull origin main
docker compose up -d --build
```
