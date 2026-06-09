# Contributing to PnLHub

Thank you for your interest in contributing! This document explains how to set up a development environment and submit changes.

---

## 🚀 Development Setup

```bash
git clone https://github.com/YOUR_USERNAME/pnlhub.git
cd pnlhub/mexc-bot

python -m venv venv
source venv/bin/activate        # Linux/macOS
# venv\Scripts\activate         # Windows

pip install -r requirements.txt
cp .env.example .env            # Fill in BOT_TOKEN, MASTER_KEY, ADMIN_ID
python main.py
```

---

## 🧪 Running Tests

```bash
# Windows
.\run_tests.ps1

# Linux/macOS / direct
python -m unittest discover -s tests -p "test_*.py" -v
```

All 49 tests should pass before opening a pull request.

---

## 📐 Code Conventions

- Match existing style: async handlers, `SessionLocal()` per request, `logging` over `print()`
- Keep handlers thin — business logic belongs in `bot/services/`
- New user-facing strings → add to `bot/i18n.py` (uk, en, ru)
- Do not commit secrets, `.env`, `data/`, or generated exports
- Minimize scope — one feature or fix per PR

---

## 🔀 Pull Request Process

1. Fork the repository
2. Create a feature branch: `git checkout -b feature/my-feature`
3. Make changes and run tests
4. Verify `git status` shows no sensitive files
5. Open a PR with:
   - Clear description of what changed and why
   - Steps to test manually (if applicable)

---

## 🐛 Reporting Bugs

Open a GitHub issue with:

- Steps to reproduce
- Expected vs actual behavior
- Relevant log lines from `data/bot.log` (**redact tokens and API keys**)
- Python version and OS

For security vulnerabilities, see [SECURITY.md](SECURITY.md) — do **not** open public issues for secrets-related bugs.

---

## 📁 Areas That Need Care

| Area | Note |
|------|------|
| `bot/handlers/connect.py` | ConversationHandler — test connect/cancel flows |
| `bot/services/position_tracker.py` | Live PnL runs every 10s — watch for race conditions |
| `bot/handlers/subscription.py` | Channel gate affects all users |
| Exchange clients | API changes on exchange side may break sync |

---

## 🗑 Removed Legacy Code

Previously removed (do not reintroduce):

- `bot/handlers/summary.py` — use `data.summary_command`
- `bot/services/ccxt_trade_fetch.py` — unused ccxt helper

Shared helpers live in `bot/user_helpers.py` and `bot/telegram_reply.py`.
