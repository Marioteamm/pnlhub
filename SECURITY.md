# Security Policy

## Supported Versions

| Version | Supported |
|---------|-----------|
| `v20260329` (current) | ✅ |
| Older builds | ❌ |

---

## Reporting a Vulnerability

**Do not** open public GitHub issues for security vulnerabilities.

Please report privately via GitHub **Security Advisories** (Preferred) or contact the maintainer directly.

Include:

- Description of the vulnerability
- Steps to reproduce
- Impact assessment
- Suggested fix (if any)

We aim to respond within **72 hours**.

---

## Secrets Handling

### Environment variables (`.env`)

| Variable | Sensitivity | Storage |
|----------|-------------|---------|
| `BOT_TOKEN` | **Critical** | `.env` only — never commit |
| `MASTER_KEY` | **Critical** | `.env` only — encrypts all user API keys |
| `ADMIN_ID` / `ADMIN_TELEGRAM_IDS` | Medium | `.env` or `data/admin_ids.txt` |

### User API credentials

- Stored **encrypted** (Fernet) in `data/bot.db`
- Briefly held in `ctx.user_data` during connect wizard
- User messages containing keys are **deleted** from Telegram chat after receipt
- Disconnect clears encrypted fields from database

### Files that must never reach Git

```
.env
data/bot.db
data/bot.log
data/exports/*
data/admin_ids.txt
venv/
```

Verify before every commit:

```bash
git status
git check-ignore -v .env data/bot.db data/bot.log
```

---

## Known Leak Vectors

| Vector | Risk | Mitigation |
|--------|------|------------|
| `data/bot.log` | May contain sensitive runtime data | Gitignored; `httpx`/`httpcore` log level set to WARNING in `main.py` |
| `main.py` startup log | Previously logged admin ID list | Now logs admin **count** only |
| `debug_mexc_fields.py` | Can decrypt and print API keys from DB | **Gitignored** — dev-only, never run on production |
| Duplicate bot process | Token conflict, duplicate replies | PID lock via `data/bot.pid` (`bot/single_instance.py`) |
| Sync/download error messages | Exception text sent to user (truncated) | Review error handling in PRs |
| `data/exports/*.pdf` | May contain PnL data with user IDs | Gitignored via `data/` |
| Multiple bot instances | Token visible in process list / logs | Run single instance per token |

---

## Operational Security

### API key permissions

Users are instructed to create exchange API keys with **Read** permission only. The bot cannot enforce this server-side — it is the user's responsibility.

### `MASTER_KEY` rotation

There is **no built-in re-encryption** path. If `MASTER_KEY` changes:

1. All stored API credentials become unreadable
2. Users must reconnect exchanges via `/connect`

Plan key rotation during maintenance windows.

### Channel subscription gate

- Bot must be **administrator** of required channels
- Failed API checks block users (fail-closed for access)
- Admins bypass subscription checks

### Deployment checklist

- [ ] `.env` permissions: `chmod 600 .env` on Linux
- [ ] `data/` owned by service user only
- [ ] Firewall: no public ports needed (outbound HTTPS only)
- [ ] One bot process per `BOT_TOKEN`
- [ ] Regular backup of `data/bot.db` (encrypted at rest, still sensitive)
- [ ] Do not expose `data/bot.log` via web server

---

## Dependency Security

```bash
pip audit          # if pip-audit installed
pip list --outdated
```

Keep `python-telegram-bot`, `ccxt`, and `cryptography` updated for security patches.

---

## Scope

This bot:

- ✅ Reads trade/position data via exchange APIs
- ✅ Stores encrypted credentials locally
- ❌ Does **not** execute trades
- ❌ Does **not** withdraw funds
- ❌ Does **not** transmit credentials to third parties (except exchange APIs)
