"""
Binance Futures client.
Використовує income history для точного PnL і leverage endpoint.
"""
import asyncio
import logging

import ccxt.async_support as ccxt

logger = logging.getLogger(__name__)
import aiohttp
import hmac
import hashlib
import time
from datetime import datetime, timedelta
from bot.security.crypto import decrypt
from bot.models.schema import Exchange


FAPI_BASE = "https://fapi.binance.com"


def _build_client(api_key: str, api_secret: str, market_type: str = "spot") -> ccxt.binance:
    return ccxt.binance({
        'apiKey': api_key,
        'secret': api_secret,
        'enableRateLimit': True,
        'options': {'defaultType': market_type},
    })


def _sign(params: dict, secret: str) -> str:
    query = "&".join(f"{k}={v}" for k, v in params.items())
    return hmac.new(secret.encode(), query.encode(), hashlib.sha256).hexdigest()


async def _fapi_get(path: str, api_key: str, api_secret: str, params: dict = None) -> dict | list:
    """Підписаний GET запит до Binance Futures API."""
    params = params or {}
    params['timestamp']  = int(time.time() * 1000)
    params['recvWindow'] = 10000
    params['signature']  = _sign(params, api_secret)

    url     = f"{FAPI_BASE}{path}"
    headers = {"X-MBX-APIKEY": api_key}

    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=8)) as session:
        async with session.get(url, params=params, headers=headers) as resp:
            data = await resp.json()
            if isinstance(data, dict) and data.get('code') and data['code'] != 200:
                raise Exception(f"Binance API error {data['code']}: {data.get('msg')}")
            return data


async def _fapi_public(path: str, params: dict = None) -> dict | list:
    """Публічний GET до Binance Futures (без підпису)."""
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=8)) as session:
        async with session.get(f"{FAPI_BASE}{path}", params=params or {}) as resp:
            return await resp.json()


async def test_connection(api_key: str, api_secret: str) -> dict:
    client = _build_client(api_key, api_secret, "spot")
    try:
        balance = await client.fetch_balance()
        return {'ok': True}
    except ccxt.AuthenticationError:
        return {'ok': False, 'error': 'Invalid API key or secret'}
    except Exception as e:
        return {'ok': False, 'error': str(e)[:200]}
    finally:
        await client.close()


def _parse_binance_leverage_field(raw) -> int | None:
    """Поле leverage з positionRisk; 0 / порожньо = невідомо (не підставляти 1)."""
    if raw is None:
        return None
    s = str(raw).strip()
    if s == "" or s == "0":
        return None
    try:
        v = int(float(s))
        return v if 1 <= v <= 200 else None
    except (TypeError, ValueError):
        return None


def _leverage_from_binance_position_item(item: dict) -> int | None:
    """
    USDS-M positionRisk / account position: leverage або notional/initialMargin (див. Binance Position V3).
    """
    if not item:
        return None
    lv = _parse_binance_leverage_field(item.get("leverage"))
    if lv is not None:
        return lv
    try:
        n = abs(float(item.get("notional") or 0))
        im = abs(
            float(
                item.get("initialMargin")
                or item.get("positionInitialMargin")
                or item.get("isolatedMargin")
                or 0
            )
        )
        if n > 1e-10 and im > 1e-10:
            est = int(round(n / im))
            if 1 <= est <= 200:
                return est
    except (TypeError, ValueError, ZeroDivisionError):
        pass
    return None


async def _resolve_binance_leverage(
    api_key: str,
    api_secret: str,
    symbol: str,
    *,
    account_positions: list | None = None,
) -> int:
    """
    Плече по символу: GET /fapi/v3 та v2 positionRisk?symbol=… (обидва пробуємо).
    Bulk-список без symbol часто **не містить** закриті позиції (див. UM API) → тільки per-symbol.
    Додатково: positions з GET /fapi/v3/account (передавайте один раз на sync у account_positions).
    """
    best = 1
    for endpoint in ("/fapi/v3/positionRisk", "/fapi/v2/positionRisk"):
        try:
            data = await _fapi_get(endpoint, api_key, api_secret, {"symbol": symbol})
        except Exception:
            continue
        if not isinstance(data, list):
            continue
        for item in data:
            lv = _leverage_from_binance_position_item(item)
            if lv is not None and lv > best:
                best = lv
    positions = account_positions
    if positions is None:
        try:
            acc = await _fapi_get("/fapi/v3/account", api_key, api_secret)
            positions = acc.get("positions") or []
        except Exception:
            positions = []
    for pos in positions:
        if pos.get("symbol") != symbol:
            continue
        lv = _leverage_from_binance_position_item(pos)
        if lv is not None and lv > best:
            best = lv
    return best


async def _get_leverage_map(api_key: str, api_secret: str) -> dict[str, int]:
    """
    {symbol: leverage} з positionRisk (без symbol) — лише активні позиції/ризик.
    Для історії закриттів використовуй _resolve_binance_leverage per symbol.
    """
    out: dict[str, int] = {}
    for endpoint in ["/fapi/v3/positionRisk", "/fapi/v2/positionRisk"]:
        try:
            data = await _fapi_get(endpoint, api_key, api_secret)
            if not isinstance(data, list):
                continue
            for item in data:
                sym = item.get("symbol")
                if not sym:
                    continue
                lv = _leverage_from_binance_position_item(item)
                if lv is None:
                    continue
                out[sym] = max(out.get(sym, 1), lv)
            if out:
                return out
        except Exception:
            continue
    return out


async def _get_leverage_symbol(api_key: str, api_secret: str, symbol: str) -> int:
    """Зворотна сумісність: повне плече по символу (мінімум 1)."""
    return await _resolve_binance_leverage(api_key, api_secret, symbol, account_positions=None)


# Макс. інтервал між філами з realizedPnl (одне закриття позиції), мс
_BINANCE_CLOSE_CLUSTER_MS = 20_000


async def _fetch_user_trades_since(api_key: str, api_secret: str, symbol: str, since_ms: int) -> list:
    """
    Усі userTrades по символу з since. Binance: не можна одночасно fromId і startTime —
    перша сторінка з startTime, далі лише fromId.
    """
    all_ut: list = []
    from_id = None
    for _ in range(80):
        params: dict = {"symbol": symbol, "limit": 1000}
        if from_id is not None:
            params["fromId"] = int(from_id)
        elif since_ms is not None:
            params["startTime"] = int(since_ms)
        try:
            batch = await _fapi_get("/fapi/v1/userTrades", api_key, api_secret, params)
        except Exception:
            break
        chunk = batch if isinstance(batch, list) else []
        if not chunk:
            break
        all_ut.extend(chunk)
        if len(chunk) < 1000:
            break
        last_id = chunk[-1].get("id")
        if last_id is None:
            break
        from_id = int(last_id) + 1
    return all_ut


def _cluster_closing_fills(fills: list) -> list[list]:
    """fills — лише з ненульовим realizedPnl, відсортовані за часом."""
    if not fills:
        return []
    clusters: list[list] = []
    cur = [fills[0]]
    for i in range(1, len(fills)):
        t0 = int(fills[i - 1].get("time") or 0)
        t1 = int(fills[i].get("time") or 0)
        if t1 - t0 <= _BINANCE_CLOSE_CLUSTER_MS:
            cur.append(fills[i])
        else:
            clusters.append(cur)
            cur = [fills[i]]
    clusters.append(cur)
    return clusters


def _expand_cluster_with_same_order(all_ut: list, cl: list) -> list:
    """Додає філи з тим же orderId (частина легів закриття з realizedPnl=0)."""
    oids = {t.get("orderId") for t in cl if t.get("orderId") is not None}
    if not oids:
        return cl
    t_lo = min(int(t.get("time") or 0) for t in cl)
    t_hi = max(int(t.get("time") or 0) for t in cl)
    seen = {str(t.get("id")) for t in cl}
    out = list(cl)
    for t in all_ut:
        tid = str(t.get("id", ""))
        if tid in seen:
            continue
        if t.get("orderId") not in oids:
            continue
        tm = int(t.get("time") or 0)
        if tm < t_lo - 2000 or tm > t_hi + 2000:
            continue
        out.append(t)
        seen.add(tid)
    out.sort(key=lambda x: int(x.get("time") or 0))
    return out


def _pair_from_bnc_symbol(symbol: str) -> str:
    if symbol.endswith("USDT") and len(symbol) > 4:
        return symbol[:-4] + "/USDT"
    return symbol


def _cluster_income_rows_by_symbol(rows: list, gap_ms: int) -> list[tuple[str, list]]:
    """Кластери REALIZED_PNL по символу (сусідні події в gap_ms → одне закриття)."""
    from collections import defaultdict

    by: dict = defaultdict(list)
    for r in rows:
        s = r.get("symbol")
        if not s:
            continue
        by[s].append(r)
    chunks: list[tuple[str, list]] = []
    for sym in sorted(by.keys()):
        lst = by[sym]
        lst.sort(key=lambda x: int(x.get("time") or 0))
        cur = [lst[0]]
        for i in range(1, len(lst)):
            t0 = int(lst[i - 1].get("time") or 0)
            t1 = int(lst[i].get("time") or 0)
            if t1 - t0 <= gap_ms:
                cur.append(lst[i])
            else:
                chunks.append((sym, cur))
                cur = [lst[i]]
        chunks.append((sym, cur))
    return chunks


def _binance_existing_covers_income(rows: list, symbol: str, t_ms: int, pnl: float) -> bool:
    """Чи вже є рядок з userTrades з тим самим символом/часом/PnL (без дубля income)."""
    pair = _pair_from_bnc_symbol(symbol)
    tol = max(0.05, abs(pnl) * 1e-4)
    for r in rows:
        if r.get("pair") != pair:
            continue
        d = r.get("date")
        if d is None:
            continue
        try:
            rms = int(d.timestamp() * 1000)
        except Exception:
            continue
        if abs(rms - t_ms) > 120_000:
            continue
        rp = float(r.get("profit_loss") or 0)
        if abs(rp - pnl) <= tol:
            return True
    return False


async def _fetch_income_paginated(
    api_key: str, api_secret: str, since_ms: int | None, income_type: str | None
) -> list:
    """
    GET /fapi/v1/income з пагінацією. Якщо income_type is None — усі типи (Binance без фільтра).
    """
    all_rows: list = []
    next_start = since_ms
    for _ in range(120):
        params: dict = {"limit": 1000}
        if income_type is not None:
            params["incomeType"] = income_type
        if next_start is not None:
            params["startTime"] = int(next_start)
        try:
            data = await _fapi_get("/fapi/v1/income", api_key, api_secret, params)
        except Exception as e:
            logger.warning("Binance income error: %s", e)
            break
        chunk = data if isinstance(data, list) else []
        if not chunk:
            break
        all_rows.extend(chunk)
        if len(chunk) < 1000:
            break
        last_t = int(chunk[-1].get("time") or 0)
        if last_t <= 0:
            break
        next_start = last_t + 1
    return all_rows


async def fetch_income_history(api_key: str, api_secret: str, since_ms: int = None) -> list:
    """
    Отримує REALIZED_PNL записи з income history (з пагінацією: по 1000, далі startTime).
    Раніше був один запит limit=1000 — решта історії не потрапляла в БД.
    """
    return await _fetch_income_paginated(api_key, api_secret, since_ms, "REALIZED_PNL")


async def fetch_income_history_all_types(api_key: str, api_secret: str, since_ms: int = None) -> list:
    """Усі типи income — резерв для визначення символів, якщо REALIZED_PNL за період порожній."""
    return await _fetch_income_paginated(api_key, api_secret, since_ms, None)


async def fetch_open_futures_positions(exchange: Exchange) -> list:
    """Відкриті ф'ючерсні позиції."""
    api_key    = decrypt(exchange.encrypted_api_key)
    api_secret = decrypt(exchange.encrypted_api_secret)
    client     = _build_client(api_key, api_secret, "future")
    try:
        positions = await client.fetch_positions()
        return [p for p in positions if abs(float(p.get('contracts', 0) or 0)) > 0]
    except Exception as e:
        logger.warning("Binance positions error: %s", e)
        return []
    finally:
        await client.close()


async def fetch_futures_closed_trades(exchange: Exchange, since_ms: int = None) -> list:
    """
    USDT-M: лише **закриття позиції** — філи з /fapi/v1/userTrades, де realizedPnl ≠ 0
    (фандінг і чистий income без філу сюди не потрапляють). Кластери в часі → один рядок
    на закриття; є ціна входу/виходу та обсяг. Символи: спочатку REALIZED_PNL income;
    якщо порожньо — усі типи income; якщо знову порожньо — символи з positionRisk.
    """
    import hashlib

    api_key = decrypt(exchange.encrypted_api_key)
    api_secret = decrypt(exchange.encrypted_api_secret)

    income_records = await fetch_income_history(api_key, api_secret, since_ms)
    symbols_needed = sorted({r.get("symbol") for r in income_records if r.get("symbol")})
    if not symbols_needed:
        any_income = await fetch_income_history_all_types(api_key, api_secret, since_ms)
        symbols_needed = sorted({r.get("symbol") for r in any_income if r.get("symbol")})

    leverage_map = await _get_leverage_map(api_key, api_secret)
    if not symbols_needed:
        symbols_needed = sorted(s for s in leverage_map.keys() if s)

    if not symbols_needed:
        return []

    sem = asyncio.Semaphore(8)

    async def _ut_sym(sym: str) -> tuple[str, list]:
        async with sem:
            try:
                lo = since_ms or 0
                ut = await _fetch_user_trades_since(api_key, api_secret, sym, lo)
                return sym, ut
            except Exception:
                return sym, []

    user_trades_map = dict(await asyncio.gather(*[_ut_sym(s) for s in symbols_needed]))

    acc_positions: list = []
    try:
        acc = await _fapi_get("/fapi/v3/account", api_key, api_secret)
        acc_positions = acc.get("positions") or []
    except Exception:
        pass

    sem_lv = asyncio.Semaphore(12)

    async def _lv_one(sym: str) -> tuple[str, int]:
        async with sem_lv:
            return sym, await _resolve_binance_leverage(
                api_key, api_secret, sym, account_positions=acc_positions
            )

    lev_by_sym = dict(await asyncio.gather(*[_lv_one(s) for s in symbols_needed]))

    result: list = []
    for symbol in symbols_needed:
        ut_list = user_trades_map.get(symbol) or []
        closing = [
            t
            for t in ut_list
            if abs(float(t.get("realizedPnl", 0) or 0)) > 1e-10
        ]
        if not closing:
            continue
        closing.sort(key=lambda x: int(x.get("time") or 0))
        clusters = _cluster_closing_fills(closing)
        clusters = [_expand_cluster_with_same_order(ut_list, c) for c in clusters]

        lev = int(lev_by_sym.get(symbol, 1))

        pair = _pair_from_bnc_symbol(symbol)

        for cl in clusters:
            rp = sum(float(t.get("realizedPnl", 0) or 0) for t in cl)
            comm = sum(float(t.get("commission", 0) or 0) for t in cl)
            times = [int(t.get("time") or 0) for t in cl]
            t_max = max(times)
            ids = [str(t.get("id", "")) for t in cl]

            qty_sum = 0.0
            px_num = 0.0
            pos_side = "BOTH"
            side_first = ""
            for t in cl:
                q = abs(float(t.get("qty", 0) or 0))
                px = float(t.get("price", 0) or 0)
                qty_sum += q
                px_num += px * q
                ps = str(t.get("positionSide") or "BOTH")
                if ps in ("LONG", "SHORT"):
                    pos_side = ps
                side_first = str(t.get("side") or "")

            if qty_sum < 1e-12 or px_num <= 0:
                continue

            exit_p = px_num / qty_sum
            if pos_side == "LONG":
                pos_type = "LONG"
            elif pos_side == "SHORT":
                pos_type = "SHORT"
            else:
                pos_type = "SHORT" if side_first.upper() == "BUY" else "LONG"

            if pos_type == "LONG":
                entry = exit_p - rp / qty_sum
            else:
                entry = exit_p + rp / qty_sum

            net = rp + comm
            sig = hashlib.sha1("|".join(sorted(ids)).encode("utf-8", errors="replace")).hexdigest()[:14]
            trade_id = f"bnb_cls_{symbol}_{t_max}_{sig}"

            result.append(
                {
                    "user_id": exchange.user_id,
                    "exchange": "binance",
                    "trade_id": trade_id,
                    "date": datetime.fromtimestamp(t_max / 1000),
                    "pair": pair,
                    "position_type": pos_type,
                    "margin_type": "CROSS",
                    "leverage": lev,
                    "entry_price": entry,
                    "exit_price": exit_p,
                    "amount": qty_sum,
                    "profit_loss": rp,
                    "fees": abs(float(comm)),
                    "total_pnl": net,
                    "raw_data": str({"fills": len(cl), "rp": rp, "comm": comm})[:500],
                }
            )

    # Якщо по символу є REALIZED_PNL у income, але userTrades не зібрали рядок (API/філи/час),
    # додаємо рядок з офіційного income — PnL як у біржі; ціни/обсяг можуть бути 0.
    inc_clusters = _cluster_income_rows_by_symbol(income_records, _BINANCE_CLOSE_CLUSTER_MS)
    for sym, cl in inc_clusters:
        t_max = max(int(x.get("time") or 0) for x in cl)
        pnl_raw = sum(float(x.get("income", 0) or 0) for x in cl)
        if abs(pnl_raw) < 1e-12:
            continue
        if _binance_existing_covers_income(result, sym, t_max, pnl_raw):
            continue
        lev_fb = int(lev_by_sym.get(sym, 1))
        pair_fb = _pair_from_bnc_symbol(sym)
        tran_ids = sorted(str(x.get("tranId") or "") for x in cl)
        sig = hashlib.sha1("|".join(tran_ids).encode("utf-8", errors="replace")).hexdigest()[:14]
        tid_inc = f"bnb_inc_{sym}_{t_max}_{sig}"
        result.append(
            {
                "user_id": exchange.user_id,
                "exchange": "binance",
                "trade_id": tid_inc,
                "date": datetime.fromtimestamp(t_max / 1000),
                "pair": pair_fb,
                "position_type": "SHORT",
                "margin_type": "CROSS",
                "leverage": lev_fb,
                "entry_price": 0.0,
                "exit_price": 0.0,
                "amount": 0.0,
                "profit_loss": pnl_raw,
                "fees": 0.0,
                "total_pnl": pnl_raw,
                "raw_data": str({"source": "income_realized_pnl", "n": len(cl)})[:500],
            }
        )

    return result


async def fetch_spot_trades(exchange: Exchange, since_ms: int = None) -> list:
    """Спотові угоди через ccxt."""
    api_key    = decrypt(exchange.encrypted_api_key)
    api_secret = decrypt(exchange.encrypted_api_secret)
    client     = _build_client(api_key, api_secret, "spot")
    all_trades = []
    try:
        markets    = await client.load_markets()
        usdt_pairs = [s for s in markets if s.endswith('/USDT') and ':' not in s][:40]
        for symbol in usdt_pairs:
            try:
                trades = await client.fetch_my_trades(symbol=symbol, since=since_ms, limit=100)
                all_trades.extend(trades)
            except Exception:
                continue
    except Exception:
        pass
    finally:
        await client.close()
    return all_trades


def normalize_spot_trade(raw: dict, user_id: int) -> dict:
    side = raw.get('side', '').lower()
    fee  = float(raw.get('fee', {}).get('cost', 0) or 0)
    return {
        'user_id':       user_id,
        'exchange':      'binance',
        'trade_id':      f"bnb_spot_{raw.get('id', '')}",
        'date':          datetime.fromtimestamp(raw['timestamp'] / 1000) if raw.get('timestamp') else datetime.utcnow(),
        'pair':          raw.get('symbol', 'UNKNOWN'),
        'position_type': 'BUY' if side == 'buy' else 'SELL',
        'margin_type':   'SPOT',
        'leverage':      1,
        'entry_price':   float(raw.get('price', 0) or 0),
        'exit_price':    float(raw.get('price', 0) or 0),
        'amount':        float(raw.get('amount', 0) or 0),
        'profit_loss':   0.0,
        'fees':          fee,
        'total_pnl':     -fee,
        'raw_data':      str(raw)[:500],
    }


def normalize_open_position(pos: dict, user_id: int) -> dict:
    """Нормалізує відкриту позицію ccxt для трекера."""
    side      = str(pos.get('side', 'long')).upper()
    symbol    = str(pos.get('symbol', '')).replace(':USDT', '')
    return {
        'symbol':         symbol,
        'positionType':   1 if side == 'LONG' else 2,
        'leverage':       int(float(pos.get('leverage', 1) or 1)),
        'openAvgPrice':   float(pos.get('entryPrice', 0) or 0),
        'currentPrice':   float(pos.get('markPrice', 0) or 0),
        'unrealised':     float(pos.get('unrealizedPnl', 0) or 0),
        'realised':       0,
        'holdVol':        abs(float(pos.get('contracts', 0) or 0)),
        'liquidatePrice': float(pos.get('liquidationPrice', 0) or 0),
        'im':             float(pos.get('initialMargin', 0) or 0),
        'positionId':     f"bnb_{symbol}_{side}",
        'source':         'binance',
    }
