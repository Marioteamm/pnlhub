"""
Трекер позицій — стан зберігається в БД (витримує перезапуск бота).
"""
import asyncio
import json
import logging
from datetime import datetime
from sqlalchemy.orm import Session
from telegram.error import BadRequest

from bot.models.schema import User, Trade, ActivePosition
from bot.services.mexc_client import (
    enrich_mexc_closed_trade,
    fetch_open_futures_positions as mexc_positions,
    normalize_closed_futures_position,
)

logger = logging.getLogger(__name__)
_close_lock = None  # asyncio.Lock — ініціалізується при першому виклику

def _get_close_lock():
    import asyncio
    global _close_lock
    if _close_lock is None:
        _close_lock = asyncio.Lock()
    return _close_lock


_user_track_locks: dict = {}


def _get_track_run_lock(user_id: int):
    """Lock на користувача — scheduler і /sync для одного user не перетинаються."""
    import asyncio
    lk = _user_track_locks.get(user_id)
    if lk is None:
        lk = asyncio.Lock()
        _user_track_locks[user_id] = lk
    return lk

# Позиції які вже були в БД при запуску бота — не надсилаємо "відкрита" для них
_boot_positions: set = set()
_boot_positions_loaded: bool = False

# Кеш живих повідомлень (в пам'яті — не критично якщо губиться)
_live_messages: dict[int, dict] = {}
_last_live_update_ts: dict[int, float] = {}
_live_msg_locks: dict = {}


def _get_live_msg_lock(user_id: int):
    import asyncio

    lk = _live_msg_locks.get(user_id)
    if lk is None:
        lk = asyncio.Lock()
        _live_msg_locks[user_id] = lk
    return lk


async def _get_binance_real_pnl(symbol_raw: str, api_key: str, api_secret: str) -> float:
    """
    Отримує реальний PnL з Binance income API за останні 2 хвилини.
    Включає REALIZED_PNL + COMMISSION + FUNDING_FEE.
    """
    import aiohttp, hmac, hashlib, time as _time
    FAPI = "https://fapi.binance.com"

    since_ms = int((_time.time() - 120) * 1000)  # останні 2 хвилини

    def _sign(params):
        q = "&".join(f"{k}={v}" for k, v in params.items())
        return hmac.new(api_secret.encode(), q.encode(), hashlib.sha256).hexdigest()

    total = 0.0
    for inc_type in ["REALIZED_PNL", "COMMISSION", "FUNDING_FEE"]:
        params = {
            "symbol":     symbol_raw,
            "incomeType": inc_type,
            "startTime":  since_ms,
            "limit":      50,
            "timestamp":  int(_time.time() * 1000),
            "recvWindow": 10000,
        }
        params["signature"] = _sign(params)
        try:
            async with aiohttp.ClientSession() as s:
                async with s.get(
                    f"{FAPI}/fapi/v1/income",
                    params=params,
                    headers={"X-MBX-APIKEY": api_key}
                ) as r:
                    data = await r.json()
                    if isinstance(data, list):
                        for item in data:
                            total += float(item.get("income", 0) or 0)
        except Exception as e:
            logger.warning(f"Binance income {inc_type} error: {e}")
    return total


def _normalize_binance_closed(pos: dict, user_id: int, real_pnl: float = None) -> dict:
    """
    PnL для закритої Binance позиції.
    Якщо real_pnl передано — використовує його (з income API).
    Інакше рахує приблизно за формулою.
    """
    from datetime import datetime as _dt
    BINANCE_FEE = 0.0004

    symbol   = str(pos.get('symbol', '')).replace('_', '/')
    pos_type = 'LONG' if pos.get('positionType') == 1 else 'SHORT'
    leverage = int(pos.get('leverage', 1) or 1)
    entry    = float(pos.get('openAvgPrice', 0) or 0)
    qty      = float(pos.get('holdVol', 0) or 0)
    exit_p   = float(pos.get('currentPrice', 0) or
                     pos.get('markPrice', 0) or entry)

    # Якщо є реальний PnL з income — ціна виходу з openAvg + PnL/qty (mark часто не збігається з філлом)
    if real_pnl is not None and abs(real_pnl) > 1e-8 and qty > 1e-12 and entry > 0:
        if pos_type == 'LONG':
            exit_p = entry + real_pnl / qty
        else:
            exit_p = entry - real_pnl / qty

    if pos_type == 'LONG':
        price_pnl = (exit_p - entry) * qty
    else:
        price_pnl = (entry - exit_p) * qty

    notional  = entry * qty
    fees      = notional * BINANCE_FEE * 2

    if real_pnl is not None and real_pnl != 0.0:
        total = real_pnl
    else:
        total = price_pnl - fees

    _mt = str(pos.get('marginType', '') or '').lower()
    if _mt == 'isolated':
        _margin = 'ISOLATED'
    elif _mt == 'cross':
        _margin = 'CROSS'
    else:
        _iso = float(pos.get('isolatedWallet', 0) or 0)
        _margin = 'ISOLATED' if _iso > 0.0001 else 'CROSS'

    return {
        'user_id':       user_id,
        'exchange':      'binance',
        'trade_id':      f"fut_{pos.get('positionId', '')}",
        'date':          _dt.utcnow(),
        'pair':          symbol,
        'position_type': pos_type,
        'margin_type':   _margin,
        'leverage':      leverage,
        'entry_price':   entry,
        'exit_price':    exit_p,
        'amount':        qty,
        'profit_loss':   price_pnl,
        'fees':          fees,
        'total_pnl':     total,
        'raw_data':      str(pos)[:500],
    }

EXCHANGE_META = {
    'mexc':    {'label': 'MEXC',    'icon': '🟣'},
    'binance': {'label': 'Binance', 'icon': '🟡'},
    'okx':     {'label': 'OKX',     'icon': '🔵'},
    'bingx':   {'label': 'BingX',   'icon': '🟤'},
    'gate':    {'label': 'Gate.io', 'icon': '🟢'},
}

def _ex_icon(n):  return EXCHANGE_META.get(n, {}).get('icon', '📌')
def _ex_label(n): return EXCHANGE_META.get(n, {}).get('label', n.upper())


# ── Робота зі станом в БД ─────────────────────────────────────────────────────

def _load_saved_positions(db: Session, user_id: int, exchange: str) -> dict:
    """Завантажує збережені позиції з БД."""
    rows = db.query(ActivePosition).filter_by(user_id=user_id, exchange=exchange).all()
    result = {}
    for row in rows:
        try:
            data = json.loads(row.raw_data) if row.raw_data else {}
        except Exception:
            data = {}
        # Перезаписуємо ключові поля з колонок БД (найнадійніше)
        data['positionId']   = row.position_id
        data['symbol']       = row.symbol
        data['positionType'] = 1 if row.position_type == 'LONG' else 2
        data['leverage']     = row.leverage
        data['openAvgPrice'] = float(row.entry_price or 0)
        data['holdVol']      = float(row.hold_vol or 0)
        if data.get('_info_json'):
            try:
                data['info'] = json.loads(data['_info_json'])
            except Exception:
                data['info'] = {}
            data.pop('_info_json', None)
        result[row.position_id] = data
    return result


def _save_positions(db: Session, user_id: int, exchange: str, positions: dict):
    """Зберігає поточні позиції в БД. Плече не знижуємо, якщо біржа на мить повернула 1x."""
    existing_lev = {}
    for row in db.query(ActivePosition).filter_by(user_id=user_id, exchange=exchange).all():
        existing_lev[str(row.position_id)] = int(row.leverage or 1)
    db.query(ActivePosition).filter_by(user_id=user_id, exchange=exchange).delete()
    for pos_id, pos in positions.items():
        pos = dict(pos)
        pid = str(pos_id)
        new_lev = int(pos.get('leverage', 1) or 1)
        old_lev = existing_lev.get(pid, 0)
        if old_lev > new_lev and old_lev > 1:
            pos['leverage'] = old_lev
        pos_type = 'LONG' if pos.get('positionType') == 1 else 'SHORT'
        lev_col = int(pos.get('leverage', 1) or 1)
        rd = {
            k: v for k, v in pos.items()
            if k not in ('raw_data', 'info') and isinstance(v, (str, int, float, type(None), bool))
        }
        if isinstance(pos.get('info'), dict):
            rd['_info_json'] = json.dumps(pos['info'], default=str)
        raw_payload = rd | {
            'currentPrice':  float(pos.get('currentPrice', 0) or 0),
            'markPrice':     float(pos.get('markPrice', 0) or pos.get('currentPrice', 0) or 0),
            'unrealised':    float(pos.get('unrealised', 0) or 0),
            '_contractSize': float(pos.get('_contractSize', 1) or 1),
        }
        db.add(ActivePosition(
            user_id       = user_id,
            exchange      = exchange,
            position_id   = pid,
            symbol        = str(pos.get('symbol', '')),
            position_type = pos_type,
            leverage      = lev_col,
            entry_price   = float(pos.get('openAvgPrice', 0) or 0),
            hold_vol      = float(pos.get('holdVol', 0) or 0),
            raw_data      = json.dumps(raw_payload, default=str),
            updated_at    = datetime.utcnow(),
        ))
    db.commit()


# ── Форматування ──────────────────────────────────────────────────────────────

def _format_positions_text(all_groups: list, lang: str = "en") -> str:
    from bot.i18n import t
    if not all_groups:
        return t("no_positions", lang)

    now   = datetime.utcnow().strftime("%H:%M:%S")
    total = sum(g['count'] for g in all_groups)
    lines = [t("positions_header", lang, count=total, time=now)]

    total_unrealized = 0.0
    for group in all_groups:
        icon  = _ex_icon(group['exchange'])
        label = _ex_label(group['exchange'])
        for pos in group['positions']:
            symbol     = str(pos.get('symbol', '')).replace('_', '/').replace(':USDT', '')
            pos_type   = 'LONG' if pos.get('positionType') == 1 else 'SHORT'
            leverage   = pos.get('leverage', 1)
            entry      = float(pos.get('openAvgPrice', 0) or 0)
            current    = float(pos.get('currentPrice', 0) or 0)
            unrealized = float(pos.get('unrealised', 0) or 0)
            realised   = float(pos.get('realised', 0) or 0)
            hold_vol   = float(pos.get('holdVol', 0) or 0)
            liq_price  = float(pos.get('liquidatePrice', 0) or 0)
            margin     = float(pos.get('im', 0) or 0)
            notional   = float(pos.get('notional_usdt', 0) or 0)
            # MEXC: holdVol у контрактах — не використовуємо holdVol×entry без contractSize
            cs = float(pos.get('_contractSize', 0) or 0)
            if notional < 0.01 and hold_vol > 0 and entry > 0:
                if cs > 0:
                    mark = current if current > 0 else entry
                    notional = abs(hold_vol) * cs * mark
                else:
                    notional = hold_vol * entry

            total_unrealized += unrealized
            pnl_emoji = "🟢" if unrealized > 0 else "🔴" if unrealized < 0 else "⚪"
            pos_emoji = "📈" if pos_type == 'LONG' else "📉"

            lines.append(
                f"{pos_emoji} {icon} *{label}* | *{symbol}* | {pos_type} {leverage}x\n"
                f"  💵 `{entry}` → `{current}`\n"
                f"  {pnl_emoji} {t('pos_unrealized', lang)}: `{unrealized:+.4f}` USDT\n"
                f"  💰 {t('pos_realized', lang)}: `{realised:+.4f}` USDT\n"
                f"  📦 {t('pos_volume', lang)}: `{notional:.2f}` USDT | {t('pos_margin', lang)}: `{margin:.2f}` USDT\n"
                f"  ⚠️ {t('pos_liquidation', lang)}: `{liq_price}`\n"
            )

    total_emoji = "🟢" if total_unrealized > 0 else "🔴" if total_unrealized < 0 else "⚪"
    lines.append("━━━━━━━━━━━━━━━")
    lines.append(f"{total_emoji} *{t('pos_total_unrealized', lang)}: `{total_unrealized:+.4f}` USDT*")
    lines.append(t("pos_updates", lang))
    return "\n".join(lines)


# ── Отримання позицій з бірж ──────────────────────────────────────────────────

async def _fetch_positions_for_exchange(exchange) -> list:
    name = exchange.name
    try:
        if name == 'mexc':
            class _FU:
                encrypted_api_key    = exchange.encrypted_api_key
                encrypted_api_secret = exchange.encrypted_api_secret
            # fetch_open_futures_positions вже додає _contractSize, ціну та notional_usdt
            return await mexc_positions(_FU())

        elif name == 'binance':
            from bot.services.binance_client import _fapi_get
            from bot.security.crypto import decrypt
            ak  = decrypt(exchange.encrypted_api_key)
            ask = decrypt(exchange.encrypted_api_secret)

            # Спочатку v3, якщо 404/error — fallback v2 (кешуємо який працює)
            _bnb_ep_cache = getattr(_fetch_positions_for_exchange, '_bnb_ep', "/fapi/v3/positionRisk")
            risk_data = []
            try:
                risk_data = await _fapi_get(_bnb_ep_cache, ak, ask)
                if not isinstance(risk_data, list):
                    raise Exception("not list")
            except Exception:
                fallback = "/fapi/v2/positionRisk" if "v3" in _bnb_ep_cache else "/fapi/v3/positionRisk"
                try:
                    risk_data = await _fapi_get(fallback, ak, ask)
                    if isinstance(risk_data, list):
                        _fetch_positions_for_exchange._bnb_ep = fallback
                except Exception:
                    risk_data = []

            result = []
            for p in (risk_data if isinstance(risk_data, list) else []):
                amt = float(p.get('positionAmt', 0) or 0)
                if abs(amt) < 0.0000001:
                    continue
                symbol      = p.get('symbol', '')
                pair        = symbol[:-4] + '/USDT' if symbol.endswith('USDT') else symbol
                side        = 'LONG' if amt > 0 else 'SHORT'
                entry       = float(p.get('entryPrice', 0) or 0)
                current     = float(p.get('markPrice', entry) or entry)
                liq         = float(p.get('liquidationPrice', 0) or 0)
                unrealized  = float(p.get('unRealizedProfit', 0) or 0)
                notional    = abs(float(p.get('notional', 0) or 0))
                init_margin = float(p.get('initialMargin', 0) or 0)
                iso_wallet  = float(p.get('isolatedWallet', 0) or 0)
                margin_val  = iso_wallet if iso_wallet > 0.0001 else init_margin

                if init_margin > 0.0001 and notional > 0:
                    leverage = max(1, round(notional / init_margin))
                else:
                    leverage = 1

                result.append({
                    'symbol':         pair,
                    'positionType':   1 if side == 'LONG' else 2,
                    'leverage':       leverage,
                    'openAvgPrice':   entry,
                    'currentPrice':   current,
                    'unrealised':     unrealized,
                    'realised':       0,
                    'holdVol':        abs(amt),
                    'liquidatePrice': liq,
                    'im':             margin_val,
                    'notional_usdt':  notional,
                    'positionId':     f"bnb_{symbol}_{side}",
                    'source':         'binance',
                    'marginType':     str(p.get('marginType', '') or '').lower(),
                    'isolatedWallet': float(p.get('isolatedWallet', 0) or 0),
                })
            return result

        elif name == 'okx':
            from bot.services.okx_client import fetch_open_futures_positions, normalize_open_position
            return [normalize_open_position(p, None) for p in await fetch_open_futures_positions(exchange)]

        elif name == 'bingx':
            from bot.services.bingx_client import fetch_open_futures_positions, normalize_open_position
            return [normalize_open_position(p, None) for p in await fetch_open_futures_positions(exchange)]

        elif name == 'gate':
            from bot.services.gate_client import fetch_open_futures_positions, normalize_open_position
            return [normalize_open_position(p, None) for p in await fetch_open_futures_positions(exchange)]

    except Exception as e:
        logger.error(f"Error fetching positions for {name}: {e}")
    return []


async def _get_all_open_positions(user: User) -> list:
    exs = list(user.connected_exchanges)
    if not exs:
        return []
    fetched = await asyncio.gather(
        *[_fetch_positions_for_exchange(ex) for ex in exs],
        return_exceptions=True,
    )
    result = []
    for ex, positions in zip(exs, fetched):
        if isinstance(positions, Exception):
            logger.error("positions fetch %s: %s", ex.name, positions)
            continue
        if positions:
            result.append(
                {"exchange": ex.name, "positions": positions, "count": len(positions)}
            )
    return result


# ── Live повідомлення ─────────────────────────────────────────────────────────

def _is_not_modified_error(exc: BaseException) -> bool:
    s = str(exc).lower()
    return "not modified" in s or "message_not_modified" in s.replace(" ", "_")


async def _delete_chat_message_safe(app, chat_id, message_id) -> None:
    try:
        await app.bot.delete_message(chat_id=chat_id, message_id=message_id)
    except Exception as e:
        logger.debug("delete_message: %s", e)


async def update_live_message(app, user: User):
    async with _get_live_msg_lock(user.id):
        import time as _time

        now = _time.time()
        prev = _last_live_update_ts.get(user.id, 0)
        if now - prev < 2.5:
            return
        _last_live_update_ts[user.id] = now

        key = user.id

        # Якщо сповіщення вимкнені — прибираємо live з чату і з кешу
        notif_on = getattr(user, "notifications_enabled", True)
        if not notif_on:
            live = _live_messages.pop(key, None)
            if live:
                await _delete_chat_message_safe(app, live["chat_id"], live["message_id"])
            return

        all_pos = await _get_all_open_positions(user)
        live = _live_messages.get(key)

        if not all_pos:
            live = _live_messages.pop(key, None)
            if live:
                await _delete_chat_message_safe(app, live["chat_id"], live["message_id"])
            return

        text = _format_positions_text(all_pos, user.lang)

        if live:
            chat_id, message_id = live["chat_id"], live["message_id"]
            try:
                await app.bot.edit_message_text(
                    chat_id=chat_id,
                    message_id=message_id,
                    text=text,
                    parse_mode="Markdown",
                )
                return
            except BadRequest as e:
                if _is_not_modified_error(e):
                    return
                logger.debug("Live edit BadRequest: %s", e)
                _live_messages.pop(key, None)
                await _delete_chat_message_safe(app, chat_id, message_id)
            except Exception as e:
                if _is_not_modified_error(e):
                    return
                logger.warning("Live edit failed: %s", e)
                _live_messages.pop(key, None)
                await _delete_chat_message_safe(app, chat_id, message_id)

        try:
            msg = await app.bot.send_message(
                chat_id=user.telegram_id, text=text, parse_mode="Markdown"
            )
            _live_messages[key] = {"chat_id": msg.chat_id, "message_id": msg.message_id}
        except Exception as e:
            logger.error(f"Live message error: {e}")


async def delete_tracked_live_message(app, user: User) -> None:
    """Прибирає попереднє live-повідомлення з чату (щоб не лишалось «сироти» над «Нова позиція»)."""
    async with _get_live_msg_lock(user.id):
        key = user.id
        live = _live_messages.get(key)
        if not live:
            return
        try:
            await app.bot.delete_message(chat_id=live["chat_id"], message_id=live["message_id"])
        except Exception as e:
            logger.debug("delete_tracked_live_message: %s", e)
            return
        _live_messages.pop(key, None)


# ── Головний трекер ───────────────────────────────────────────────────────────

async def track_positions(
    db: Session, user: User, app=None, exchange=None, *, from_sync: bool = False
) -> dict:
    # Lock лише для повного циклу (scheduler, exchange=None). Синк однієї біржі з /sync
    # не бере lock — інакше /sync чекає, поки фоновий трекінг раз на 10 с тримає lock хвилинами.
    if exchange is not None:
        return await _track_positions_unlocked(db, user, app, exchange, from_sync=from_sync)
    async with _get_track_run_lock(user.id):
        return await _track_positions_unlocked(db, user, app, exchange, from_sync=from_sync)


async def _track_positions_unlocked(
    db: Session, user: User, app=None, exchange=None, *, from_sync: bool = False
) -> dict:
    from bot.i18n import t
    lang = user.lang
    exchanges_to_track = [exchange] if exchange else user.connected_exchanges

    closed_count = 0
    opened_count = 0
    deleted_live_before_open_notifs = False

    import asyncio as _asyncio

    async def _track_one(ex):
        return ex, await _fetch_positions_for_exchange(ex)

    # Паралельно запитуємо всі біржі одночасно
    fetch_results = await _asyncio.gather(
        *[_track_one(ex) for ex in exchanges_to_track],
        return_exceptions=True
    )

    for fetch_res in fetch_results:
        if isinstance(fetch_res, Exception):
            logger.error(f"Exchange fetch error: {fetch_res}")
            continue
        ex, current_list = fetch_res
        icon  = _ex_icon(ex.name)
        label = _ex_label(ex.name)

        current_ids  = {str(pos.get('positionId', '')): pos for pos in current_list}

        # Завантажуємо попередній стан З БД (витримує перезапуск!)
        prev_ids = _load_saved_positions(db, user.id, ex.name)

        # При першому запуску — запам'ятовуємо всі існуючі позиції щоб не надсилати "відкрита"
        global _boot_positions, _boot_positions_loaded
        if not _boot_positions_loaded:
            for pid in prev_ids:
                _boot_positions.add(pid)
            logger.info(f"Boot positions registered: {_boot_positions}")
        _boot_positions_loaded = True

        logger.info(f"[{ex.name}] current={list(current_ids.keys())} prev={list(prev_ids.keys())}")

        # ── Закриті позиції ───────────────────────────────────────────────────
        for pos_id, pos_data in prev_ids.items():
            if pos_id not in current_ids:
                logger.info(f"[{ex.name}] CLOSED detected: {pos_id}")
                try:
                    pos_data = dict(pos_data)

                    if from_sync:
                        if ex.name == 'binance':
                            normalized = _normalize_binance_closed(pos_data, user.id, real_pnl=None)
                        else:
                            normalized = normalize_closed_futures_position(pos_data, user.id)
                            if ex.name == 'gate':
                                from bot.services.gate_client import enrich_gate_closed_trade
                                enrich_gate_closed_trade(normalized, pos_data)

                    else:
                        # ── Свіжа ціна закриття залежно від біржі ────────────
                        if ex.name == 'mexc':
                            from bot.services.mexc_client import get_current_price as _p
                            sym_raw = str(pos_data.get('symbol', ''))
                            fp = await _p(sym_raw)
                            if fp > 0:
                                pos_data['currentPrice'] = fp
                                pos_data['markPrice']    = fp

                        elif ex.name == 'binance':
                            try:
                                import aiohttp
                                sym_raw = str(pos_data.get('symbol', '')).replace('/', '').replace('_', '')
                                url = f"https://fapi.binance.com/fapi/v1/ticker/price?symbol={sym_raw}"
                                async with aiohttp.ClientSession() as _s:
                                    async with _s.get(url) as _r:
                                        _d = await _r.json()
                                        fp = float(_d.get('price', 0) or 0)
                                        if fp > 0:
                                            pos_data['currentPrice'] = fp
                                            pos_data['markPrice']    = fp
                            except Exception as _e:
                                logger.warning(f"Binance fresh price error: {_e}")

                        elif ex.name in ('okx', 'bingx', 'gate'):
                            try:
                                from bot.security.crypto import decrypt as _dec
                                _ak   = _dec(ex.encrypted_api_key)
                                _ask  = _dec(ex.encrypted_api_secret)
                                sym_raw = str(pos_data.get('_raw_symbol', pos_data.get('symbol', '')))
                                if ex.name == 'okx':
                                    from bot.services.okx_client import get_current_price as _gcp
                                    _pp = _dec(ex.encrypted_passphrase) if ex.encrypted_passphrase else ""
                                    fp  = await _gcp(sym_raw, _ak, _ask, _pp)
                                elif ex.name == 'bingx':
                                    from bot.services.bingx_client import get_current_price as _gcp
                                    fp  = await _gcp(sym_raw, _ak, _ask)
                                else:
                                    from bot.services.gate_client import get_current_price as _gcp
                                    fp  = await _gcp(sym_raw, _ak, _ask)
                                if fp > 0:
                                    pos_data['currentPrice'] = fp
                                    pos_data['markPrice']    = fp
                            except Exception as _e:
                                logger.warning(f"{ex.name} fresh price error: {_e}")

                        # ── Нормалізація ──────────────────────────────────────
                        if ex.name == 'binance':
                            # Реальний PnL з income API (включає funding + комісію)
                            real_pnl = None
                            try:
                                from bot.security.crypto import decrypt as _dec
                                _ak  = _dec(ex.encrypted_api_key)
                                _ask = _dec(ex.encrypted_api_secret)
                                sym_raw = str(pos_data.get('symbol', '')).replace('/', '').replace('_', '')
                                real_pnl = await _get_binance_real_pnl(sym_raw, _ak, _ask)
                                logger.info(f"[binance] real_pnl from income API: {real_pnl}")
                            except Exception as _e:
                                logger.warning(f"Binance real_pnl error: {_e}")
                            normalized = _normalize_binance_closed(pos_data, user.id, real_pnl=real_pnl)
                        else:
                            normalized = normalize_closed_futures_position(pos_data, user.id)
                            if ex.name == 'gate':
                                from bot.services.gate_client import enrich_gate_closed_trade
                                enrich_gate_closed_trade(normalized, pos_data)
                            if ex.name == 'mexc':
                                try:
                                    from bot.security.crypto import decrypt as _dec
                                    _ak  = _dec(ex.encrypted_api_key)
                                    _ask = _dec(ex.encrypted_api_secret)
                                    sym_raw = str(pos_data.get('symbol', ''))
                                    await enrich_mexc_closed_trade(
                                        normalized, _ak, _ask, pos_id, sym_raw, pos_data
                                    )
                                    logger.info(
                                        f"[mexc] close PnL: total={normalized.get('total_pnl')} "
                                        f"exit={normalized.get('exit_price')}"
                                    )
                                except Exception as _e:
                                    logger.warning(f"MEXC enrich closed trade error: {_e}")

                            elif ex.name in ('okx', 'bingx', 'gate'):
                                try:
                                    from bot.security.crypto import decrypt as _dec
                                    _ak   = _dec(ex.encrypted_api_key)
                                    _ask  = _dec(ex.encrypted_api_secret)
                                    sym_raw = str(pos_data.get('_raw_symbol', pos_data.get('symbol', '')))
                                    if ex.name == 'okx':
                                        from bot.services.okx_client import get_real_pnl as _grp
                                        _pp = _dec(ex.encrypted_passphrase) if ex.encrypted_passphrase else ""
                                        real_pnl = await _grp(sym_raw, _ak, _ask, _pp)
                                    elif ex.name == 'bingx':
                                        from bot.services.bingx_client import get_real_pnl as _grp
                                        real_pnl = await _grp(sym_raw, _ak, _ask)
                                    else:  # gate
                                        from bot.services.gate_client import get_real_pnl as _grp
                                        # Gate потребує contract у форматі BTC_USDT
                                        _contract = str(pos_data.get('_contract', sym_raw))
                                        real_pnl = await _grp(_contract, _ak, _ask)
                                    if real_pnl is not None:
                                        logger.info(f"[{ex.name}] real_pnl: {real_pnl}")
                                        normalized['total_pnl'] = real_pnl
                                        normalized['profit_loss'] = real_pnl
                                except Exception as _e:
                                    logger.warning(f"{ex.name} real_pnl error: {_e}")

                    normalized['date']     = datetime.utcnow()
                    normalized['exchange'] = ex.name

                    pnl    = normalized['total_pnl']
                    symbol = str(pos_data.get('symbol', '')).replace('_', '/')
                    lev    = normalized.get('leverage', pos_data.get('leverage', 1))
                    ptype  = 'LONG' if pos_data.get('positionType') == 1 else 'SHORT'
                    emoji  = "🟢" if pnl >= 0 else "🔴"

                    # ── Зберігаємо і надсилаємо тільки якщо ще немає ────
                    # Включаємо дату в trade_id — кожне закриття унікальне
                    import time as _ts
                    _close_minute = int(_ts.time() // 60)  # унікальний per-хвилина
                    trade_id = f"fut_{pos_id}_{_close_minute}"
                    normalized['trade_id'] = trade_id  # оновлюємо в normalized!
                    async with _get_close_lock():
                        exists = db.query(Trade).filter_by(
                            user_id=user.id, exchange=ex.name, trade_id=trade_id
                        ).first()
                    if not exists:
                        db.add(Trade(**normalized))
                        closed_count += 1
                        logger.info(f"[{ex.name}] trade saved to DB")
                        notif_on = getattr(user, 'notifications_enabled', True)
                        if app and notif_on:
                            try:
                                msg_text = t("pos_closed_msg", lang,
                                           emoji=emoji, exchange_icon=icon,
                                           exchange_name=label, symbol=symbol,
                                           type=ptype, leverage=lev,
                                           pnl=float(pnl))
                                await app.bot.send_message(
                                    chat_id=user.telegram_id,
                                    text=msg_text,
                                    parse_mode="Markdown"
                                )
                                logger.info(f"[{ex.name}] closed msg sent OK")
                            except Exception as send_err:
                                logger.error(f"[{ex.name}] send_message error: {send_err}")
                    else:
                        logger.info(f"[{ex.name}] trade already in DB, skipping notification")
                except Exception as e:
                    import traceback
                    logger.error(f"Error processing closed position [{ex.name}]: {e}")
                    logger.error(traceback.format_exc())
                    try:
                        db.rollback()
                    except Exception:
                        pass

        try:
            db.commit()
        except Exception as commit_err:
            logger.error(f"db.commit error: {commit_err}")
            try:
                db.rollback()
            except Exception:
                pass

        # ── Нові позиції ──────────────────────────────────────────────────────
        for pos_id, pos_data in current_ids.items():
            if pos_id not in prev_ids:
                # Пропускаємо позиції що вже були при старті бота
                if pos_id in _boot_positions:
                    logger.info(f"[{ex.name}] boot position {pos_id} — skip open notification")
                    _boot_positions.discard(pos_id)
                    continue
                notif_on = getattr(user, "notifications_enabled", True)
                if app and notif_on and not deleted_live_before_open_notifs:
                    await delete_tracked_live_message(app, user)
                    deleted_live_before_open_notifs = True
                opened_count += 1
                symbol = str(pos_data.get('symbol', '')).replace('_', '/')
                lev    = pos_data.get('leverage', 1)
                ptype  = 'LONG' if pos_data.get('positionType') == 1 else 'SHORT'
                entry  = float(pos_data.get('openAvgPrice', 0) or 0)
                # Розмір позиції = margin × leverage
                margin_val = float(pos_data.get('im', 0) or 0)
                lev_int    = int(lev or 1)
                if margin_val > 0.001:
                    size_usdt = margin_val * lev_int
                else:
                    # fallback: holdVol × entry або notional
                    hold_vol  = float(pos_data.get('holdVol', 0) or 0)
                    notional  = float(pos_data.get('notional_usdt', 0) or 0)
                    if notional > 0.01:
                        size_usdt = notional
                    elif hold_vol > 0 and entry > 0:
                        size_usdt = hold_vol * entry
                    else:
                        size_usdt = 0.0
                if app and notif_on:
                    try:
                        await app.bot.send_message(
                            chat_id=user.telegram_id,
                            text=t("pos_opened_msg", lang,
                                   exchange_icon=icon, exchange_name=label,
                                   symbol=symbol, type=ptype, leverage=lev,
                                   entry=entry, size_usdt=size_usdt),
                            parse_mode="Markdown"
                        )
                    except Exception as e:
                        logger.error(f"Error sending opened notification: {e}")

        # Зберігаємо поточний стан В БД
        _save_positions(db, user.id, ex.name, current_ids)
        logger.info(f"[{ex.name}] saved {len(current_ids)} positions to DB")

    # Одне свіже live після сповіщень (старе live вже видалено перед першою «Нова позиція»).
    import asyncio as _asyncio2
    # Повне оновлення live лише з глобального циклу (не з /sync по одній біржі — інакше дублікати).
    if app and exchange is None:
        await _asyncio2.sleep(1.5)
        await update_live_message(app, user)

    return {'closed': closed_count, 'opened': opened_count}


async def get_active_positions_text(user: User, lang: str = None) -> str:
    lang    = lang or user.lang
    all_pos = await _get_all_open_positions(user)
    return _format_positions_text(all_pos, lang)
