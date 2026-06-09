# PnLHub

[![Python](https://img.shields.io/badge/Python-3.11%2B-blue?logo=python&logoColor=white)](https://www.python.org/)
[![python-telegram-bot](https://img.shields.io/badge/python--telegram--bot-21.5-blue)](https://python-telegram-bot.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Build](https://img.shields.io/badge/build-v20260329-informational)](bot/version.py)

> **Multi-exchange Telegram bot** for tracking futures PnL, live positions, trade history, and reports across MEXC, Binance, OKX, BingX, and Gate.io.

---

## 📖 About

**PnLHub** is a Telegram trading tracker that connects to exchange APIs (read-only), syncs closed futures/swap positions, tracks open positions in real time, and delivers Excel/PDF exports plus statistics.

Users interact through inline keyboards and commands. API credentials are encrypted with Fernet before storage in a local SQLite database.

> ⚠️ **Spot trading is not synced** — only futures/swap closed positions and open positions.

---

## ✨ Features

| Feature | Description |
|---------|-------------|
| 🔗 **Multi-exchange connect** | MEXC, Binance, OKX, BingX, Gate.io via API keys |
| 🔐 **Encrypted credentials** | API keys stored with Fernet (`MASTER_KEY`) |
| 🔄 **Trade sync** | Import closed positions for 10 / 20 / 30 days |
| 📈 **Live PnL** | Updates every 15 seconds with unrealized PnL |
| 🔔 **Notifications** | Open/close position alerts (toggle in settings) |
| 📊 **Reports** | Trade table, positions, weekly summary, 30-day chart |
| 📥 **Export** | Excel (`.xlsx`) and PDF per exchange or all combined |
| 📝 **Other PNL** | Manual PnL entries outside exchanges |
| 📢 **Channel gate** | Require subscription to Telegram channels |
| 🔧 **Admin panel** | Manage channels, view bot stats |
| 🌐 **i18n** | Ukrainian, English, Russian |

---

## 🏦 Supported Exchanges

| Exchange | Passphrase required | Sync scope |
|----------|---------------------|------------|
| 🟣 MEXC | No | Futures closed + open positions |
| 🟡 Binance | No | Futures closed + open positions |
| 🔵 OKX | **Yes** | Swap closed + open positions |
| 🟤 BingX | No | Swap closed + open positions |
| 🟢 Gate.io | No | Swap closed + open positions |

---

## 🛠 Tech Stack

| Technology | Role |
|------------|------|
| [python-telegram-bot](https://python-telegram-bot.org/) 21.5 | Bot framework, handlers, polling |
| [ccxt](https://github.com/ccxt/ccxt) 4.3 | Exchange API abstraction |
| [SQLAlchemy](https://www.sqlalchemy.org/) 2.0 | ORM + SQLite |
| [cryptography](https://cryptography.io/) (Fernet) | API key encryption |
| [APScheduler](https://apscheduler.readthedocs.io/) 3.10 | Live PnL + weekly digest cron |
| [openpyxl](https://openpyxl.readthedocs.io/) | Excel report generation |
| [reportlab](https://www.reportlab.com/) | PDF report generation |
| [matplotlib](https://matplotlib.org/) | `/stats` chart PNG |
| [aiohttp](https://docs.aiohttp.org/) | Direct REST calls (MEXC, etc.) |
| [nest-asyncio](https://github.com/erdewit/nest_asyncio) | Nested asyncio for scheduler + PTB |
| [python-dotenv](https://github.com/theskumar/python-dotenv) | `.env` configuration |

---

## 📸 Screenshots

> Add screenshots to `docs/screenshots/` before publishing (not included in repo by default).

| Screen | Description |
|--------|-------------|
| Main menu | Inline keyboard after `/start` |
| Sync result | Trade sync summary with exchange breakdown |
| Live positions | Real-time unrealized PnL message |
| Download | Excel/PDF export picker |
| Admin panel | Channel management (`/admin`) |

Example layout after clone:

```
docs/screenshots/
├── main-menu.png
├── sync-result.png
├── live-positions.png
└── download.png
```

---

## 🏗 Architecture

```
Telegram Update
       │
       ▼
┌──────────────────────┐
│  subscription_gate   │  group -1 — channel subscription check
└──────────┬───────────┘
           ▼
┌──────────────────────┐
│      Handlers        │  commands, callbacks, ConversationHandlers
│  start · connect ·   │
│  data · clear ·      │
│  other_pnl · admin   │
└──────────┬───────────┘
           ▼
┌──────────────────────┐
│      Services        │  exchange clients, sync, position tracker,
│  trade_sync ·        │  excel/pdf/chart generators
│  position_tracker    │
└──────────┬───────────┘
           ▼
┌──────────────────────┐
│  Models + Crypto     │  SQLAlchemy ORM, Fernet encrypt/decrypt
└──────────┬───────────┘
           ▼
   data/bot.db  +  data/exports/
```

### Scheduler jobs

| Job | Schedule | Action |
|-----|----------|--------|
| Live PnL | Every **15 seconds** | `track_positions()` — live message + close detection |
| Weekly summary | Monday **09:00 UTC** | Push weekly PnL digest to connected users |

---

## 📁 Project Structure

```
mexc-bot/
├── main.py                      # Entry point — env, DB, handlers, polling
├── requirements.txt
├── .env.example                 # Environment template (safe to commit)
├── run_bot.bat                  # Windows launcher
├── run_tests.ps1 / run_tests.bat
├── migrate_*.py                 # One-off DB migration scripts
├── bot/
│   ├── version.py               # BOT_BUILD string
│   ├── command_norm.py          # Command text normalization
│   ├── conversation_reset.py    # PTB conversation state reset
│   ├── i18n.py                  # uk / en / ru translations
│   ├── scheduler.py             # APScheduler jobs
│   ├── handlers/
│   │   ├── start.py             # /start, /help, /myid, /settings, main menu
│   │   ├── connect.py           # /connect, /exchanges, /disconnect
│   │   ├── data.py              # /sync, /positions, /table, /download, /summary, /stats
│   │   ├── clear.py             # Trade deletion menu
│   │   ├── other_pnl.py         # Manual PNL CRUD
│   │   ├── subscription.py      # Channel subscription gate
│   │   └── admin.py             # Admin panel + channel management
│   ├── user_helpers.py          # Shared get_or_create_user()
│   ├── telegram_reply.py        # Unified reply for commands + callbacks
│   ├── errors.py                # User-friendly error messages
│   ├── single_instance.py       # PID lock — one bot per machine
│   ├── services/
│   │   ├── mexc_client.py       # MEXC contract API
│   │   ├── binance_client.py    # Binance futures
│   │   ├── okx_client.py        # OKX swap
│   │   ├── bingx_client.py      # BingX swap
│   │   ├── gate_client.py       # Gate.io swap
│   │   ├── trade_sync.py        # Parallel per-exchange sync orchestrator
│   │   ├── position_tracker.py  # Live PnL + close notifications
│   │   ├── excel_generator.py   # XLSX reports
│   │   ├── pdf_generator.py     # PDF reports
│   │   ├── chart_generator.py   # Matplotlib stats chart
│   │   └── report_util.py       # Shared report helpers
│   ├── models/
│   │   ├── database.py          # SQLAlchemy engine + init_db()
│   │   ├── schema.py            # User, Exchange, Trade, ActivePosition, …
│   │   └── other_pnl_schema.py  # OtherPnl table
│   └── security/
│       └── crypto.py            # Fernet encrypt/decrypt
├── data/                        # Runtime — gitignored
│   ├── .gitkeep
│   ├── bot.db                   # SQLite database
│   ├── bot.log                  # Application log
│   ├── admin_ids.txt            # Fallback admin IDs
│   └── exports/                 # Generated XLSX/PDF files
└── tests/                       # 47 unit tests (unittest)
```

---

## ⚙️ Installation

### Prerequisites

- Python **3.11+**
- Telegram bot token from [@BotFather](https://t.me/BotFather)

### Steps

```bash
git clone https://github.com/YOUR_USERNAME/pnlhub.git
cd pnlhub/mexc-bot

python -m venv venv

# Windows
venv\Scripts\activate

# Linux / macOS
source venv/bin/activate

pip install -r requirements.txt
```

---

## 🔑 Environment Configuration

Copy the template and fill in your values:

```bash
cp .env.example .env
```

| Variable | Required | Description |
|----------|----------|-------------|
| `BOT_TOKEN` | ✅ | Telegram bot token from @BotFather |
| `MASTER_KEY` | ✅ | Fernet encryption key for API credentials |
| `ADMIN_ID` | Recommended | Your Telegram numeric ID |
| `ADMIN_TELEGRAM_IDS` | Optional | Comma-separated list of admin IDs |

**Generate `MASTER_KEY`:**

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

**Get your Telegram ID:** send `/myid` to the bot, or use [@userinfobot](https://t.me/userinfobot).

**Fallback admin list:** add numeric IDs to `data/admin_ids.txt` (one per line) if not using `.env`.

**Required channels** are configured at runtime via `/addreq` (see Admin commands). The bot must be a **channel administrator** for subscription checks to work.

---

## 🚀 Running

```bash
# Activate venv first, then:
python main.py
```

**Windows shortcut:**

```bat
run_bot.bat
```

> ⚠️ **One `BOT_TOKEN` = one running process.** The bot uses a PID lock (`data/bot.pid`). If responses duplicate in Telegram, stop other terminals/servers using the same bot.

### Tests

```powershell
# Windows
.\run_tests.ps1

# Or directly
python -m unittest discover -s tests -p "test_*.py" -v
```

---

## 📱 Bot Commands

### User commands

| Command | Description |
|---------|-------------|
| `/start` | Main menu (language picker on first visit) |
| `/help` | Help / main menu |
| `/myid` | Show your Telegram ID |
| `/settings` | Notifications, language, support |
| `/exchanges` | Manage connected exchanges |
| `/connect` | Connect exchange API (wizard) |
| `/disconnect` | Open exchanges management |
| `/cancel` | Cancel connect wizard |
| `/sync` | Sync trades (10 / 20 / 30 days) |
| `/positions` | Current open positions |
| `/table` | Last 10 trades |
| `/download` | Export Excel or PDF |
| `/summary` | Weekly statistics (7 days) |
| `/stats` | 30-day chart + statistics |
| `/clear` | Delete trades from database |

### Admin commands

| Command | Description |
|---------|-------------|
| `/admin` | Admin panel |
| `/listreq` or `/list` | List required channels |
| `/addreq` | Add/update required channel |
| `/delreq` | Remove channel by DB id |

**`/addreq` example:**

```
/addreq -1001234567890 https://t.me/+invite_link Channel Name
```

### Main menu buttons

🔄 Sync · 📈 Positions · 📊 Trades · 📅 Statistics · 📥 Download · 🏦 Exchanges · 🗑 Clear · ⚙️ Settings · 📝 Other PNL

---

## 💡 Usage Examples

### 1. Connect MEXC (read-only API)

1. Create API key on MEXC with **Read** permission only
2. `/connect` → select **MEXC** → send API Key → send API Secret
3. Bot validates connection and encrypts credentials

### 2. Connect OKX (requires passphrase)

1. `/connect` → **OKX** → API Key → API Secret → **Passphrase**

### 3. Sync and download report

```
/sync          → choose 30 days
/table         → view recent trades
/download      → Excel or PDF (all exchanges or per exchange)
```

### 4. Manual Other PNL

Main menu → **Other PNL** → add amount, source, optional note → view or export separately.

---

## 🔒 Security

| Measure | Implementation |
|---------|----------------|
| API permissions | Users guided to create **read-only** keys |
| Encryption at rest | Fernet (`MASTER_KEY`) before SQLite storage |
| Message cleanup | API key messages deleted from chat after input |
| Secrets in git | `.env`, `data/`, `*.db`, `*.log` — all gitignored |
| Subscription gate | Optional channel membership enforcement |

### Never commit

- `.env`
- `data/bot.db`
- `data/bot.log`
- `data/exports/`
- `data/admin_ids.txt`
- `venv/`

### Before first `git push`

```bash
git status
# Verify .env and data/ are NOT listed
```

See [SECURITY.md](SECURITY.md) for the full security policy and vulnerability reporting.

---

## ☁️ Deploy on VPS

### systemd service (recommended)

```ini
# /etc/systemd/system/pnlhub.service
[Unit]
Description=PnLHub Telegram Bot
After=network.target

[Service]
Type=simple
User=pnlhub
WorkingDirectory=/opt/pnlhub/mexc-bot
ExecStart=/opt/pnlhub/mexc-bot/venv/bin/python main.py
Restart=always
RestartSec=10
EnvironmentFile=/opt/pnlhub/mexc-bot/.env

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable pnlhub
sudo systemctl start pnlhub
sudo systemctl status pnlhub
```

### screen (quick alternative)

```bash
screen -S pnlhub
source venv/bin/activate && python main.py
# Detach: Ctrl+A, D
```

---

## 🗄 Database Migrations

For existing databases created before schema updates, run migration scripts once:

| Script | Purpose |
|--------|---------|
| `migrate_exchanges.py` | Create `exchanges` table, migrate keys from `users` |
| `migrate_lang.py` | Add `language` column to `users` |
| `migrate_passphrase.py` | Add `encrypted_passphrase` column (OKX) |
| `migrate_notifications.py` | Add `notifications_enabled` column |
| `migrate_active_positions.py` | Create `active_positions` table |
| `migrate_other_pnl.py` | Create `other_pnl` table |
| `migrate_language_fix.py` | Info about language column default |

Fresh installs: `init_db()` in `main.py` creates all tables automatically.

---

## 🔧 Troubleshooting

| Problem | Cause | Fix |
|---------|-------|-----|
| `BOT_TOKEN not found` | Missing `.env` | Copy `.env.example` → `.env`, set token |
| `Conflict: terminated by other getUpdates` | Two bot instances | Stop all `python main.py` processes; delete stale `data/bot.pid` if needed |
| `Бот уже запущений (PID …)` | PID lock active | Stop the other process or remove stale `data/bot.pid` |
| Duplicate Telegram replies | Same token on VPS + local | Run bot in **one place only** |
| Subscription check fails | Bot not channel admin | Add bot as admin to required channel |
| `/stats` fails from callback | Rare chart/generation issue | Retry `/stats`; check logs in `data/bot.log` |
| `matplotlib` import error | Missing dependency | `pip install -r requirements.txt` |
| Live PnL slow / skipped jobs | Exchange API latency > 10s | Normal under load; job skips if previous still running |
| `MASTER_KEY` changed | Old encrypted keys invalid | Users must reconnect exchanges |

**Check running processes (Windows):**

```powershell
Get-CimInstance Win32_Process -Filter "name='python.exe'" |
  Where-Object { $_.CommandLine -like '*main.py*' }
```

**View logs:**

```bash
tail -f data/bot.log
```

---

## 📄 License

This project is licensed under the [MIT License](LICENSE).

---

## 🤝 Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for development setup and pull request guidelines.
