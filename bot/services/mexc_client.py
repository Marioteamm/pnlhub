"""
MEXC: спот (api.mexc.com v3) та USDT-M ф'ючерси (contract.mexc.com v1).
PnL закриття: пріоритет — поле realised з history_positions за positionId
(офіційне значення біржі), а не ручна формула без contractSize.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import time
from datetime import datetime
from typing import Any, Optional
from urllib.parse import urlencode

import aiohttp

from bot.security.crypto import decrypt

logger = logging.getLogger(__name__)

CONTRACT_BASE = "https://contract.mexc.com"
SPOT_BASE = "https://api.mexc.com"

# Топові пари для синхрону споту, якщо з балансу не вийшло зібрати символи
_DEFAULT_SPOT_SYMBOLS = frozenset({
    "BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT", "DOGEUSDT", "ADAUSDT",
    "AVAXUSDT", "DOTUSDT", "LINKUSDT", "MATICUSDT", "LTCUSDT", "BCHUSDT",
    "ATOMUSDT", "ETCUSDT", "FILUSDT", "APTUSDT", "ARBUSDT", "OPUSDT",
    "NEARUSDT", "SUIUSDT", "WIFUSDT", "PEPEUSDT", "SHIBUSDT", "TRXUSDT",
    "TONUSDT", "BNBUSDT", "UNIUSDT", "INJUSDT", "TIAUSDT", "SEIUSDT",
})

_contract_size_cache: dict[str, float] = {}


def _contract_sign_headers(path: str, query: str, api_key: str, api_secret: str) -> dict:
    ts = str(int(time.time() * 1000))
    raw = api_key + ts + query
    sig = hmac.new(api_secret.encode(), raw.encode(), hashlib.sha256).hexdigest()
    return {
        "ApiKey": api_key,
        "Request-Time": ts,
        "Signature": sig,
        "Content-Type": "application/json",
    }


async def _contract_get(path: str, api_key: str, api_secret: str) -> dict:
    q = ""
    if "?" in path:
        _, q = path.split("?", 1)
    url = CONTRACT_BASE + path.split("?", 1)[0]
    if q:
        url += "?" + q
    headers = _contract_sign_headers(path.split("?", 1)[0], q, api_key, api_secret)
    async with aiohttp.ClientSession() as session:
        async with session.get(url, headers=headers, timeout=aiohttp.ClientTimeout(total=25)) as resp:
            text = await resp.text()
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                return {"success": False, "message": text[:300]}


def _parse_history_records(resp: dict) -> list:
    if not resp.get("success"):
        return []
    d = resp.get("data")
    if isinstance(d, list):
        return d
    if isinstance(d, dict):
        return d.get("resultList") or d.get("list") or []
    return []


def _mexc_row_ts_ms(row: dict) -> int | None:
    """Час рядка history_positions → мс."""
    for k in ("updateTime", "closeTime", "createTime"):
        v = row.get(k)
        if v is None:
            continue
        try:
            if isinstance(v, (int, float)):
                x = int(v)
                return x if x > 10**12 else x * 1000
            s = str(v).strip()
            if s.isdigit():
                x = int(s)
                return x if x > 10**12 else x * 1000
        except (TypeError, ValueError):
            continue
    return None


async def fetch_futures_history_trades(exchange, since_ms: int) -> list[dict]:
    """
    Закриті ф'ючерсні позиції з history_positions (страниці по 100).
    Раніше /sync для MEXC не тягнув історію — лише трекер поточних позицій.
    """
    api_key = decrypt(exchange.encrypted_api_key)
    api_secret = decrypt(exchange.encrypted_api_secret)
    out: list[dict] = []
    for page in range(1, 80):
        path = f"/api/v1/private/position/list/history_positions?page_num={page}&page_size=100"
        try:
            resp = await _contract_get(path, api_key, api_secret)
        except Exception as e:
            logger.warning("mexc history_positions page %s: %s", page, e)
            break
        rows = _parse_history_records(resp)
        if not rows:
            break
        for row in rows:
            try:
                st = int(row.get("state") or 0)
            except (TypeError, ValueError):
                st = 0
            if st != 3:
                continue
            ts = _mexc_row_ts_ms(row)
            if since_ms and ts is not None and ts < since_ms:
                continue
            pid = row.get("positionId")
            sym = str(row.get("symbol") or "")
            realised = float(row.get("realised", 0) or 0)
            open_p = float(row.get("openAvgPrice", 0) or 0)
            close_p = float(row.get("closeAvgPrice", 0) or 0)
            hold_vol = float(row.get("holdVol", 0) or row.get("closeVol", 0) or 0)
            lev = int(row.get("leverage", 1) or 1)
            try:
                pt = int(row.get("positionType", 1) or 1)
            except (TypeError, ValueError):
                pt = 1
            pos_type = "LONG" if pt == 1 else "SHORT"
            try:
                ot = int(row.get("openType", 2) or 2)
            except (TypeError, ValueError):
                ot = 2
            mt = "ISOLATED" if ot == 1 else "CROSS"
            tid = f"mexc_hist_{pid}_{ts or 0}"
            dt = datetime.utcfromtimestamp(ts / 1000) if ts else datetime.utcnow()
            out.append(
                {
                    "user_id": exchange.user_id,
                    "exchange": "mexc",
                    "trade_id": tid,
                    "date": dt,
                    "pair": sym.replace("_", "/"),
                    "position_type": pos_type,
                    "margin_type": mt,
                    "leverage": lev,
                    "entry_price": open_p,
                    "exit_price": close_p or open_p,
                    "amount": abs(hold_vol),
                    "profit_loss": realised,
                    "fees": 0.0,
                    "total_pnl": realised,
                    "raw_data": json.dumps(row, default=str)[:2000],
                }
            )
        if len(rows) < 100:
            break
    return out


async def _fetch_history_position_record(
    api_key: str,
    api_secret: str,
    position_id: str | int,
    symbol: Optional[str] = None,
) -> Optional[dict]:
    """
    Шукає закриту позицію в history_positions за positionId (кілька сторінок).
    Тут же лежить коректне realised (реалізований PnL) від біржі.
    """
    pid = str(position_id)
    sym = symbol.strip() if symbol else None
    for page in range(1, 8):
        qs = f"page_num={page}&page_size=100"
        if sym:
            qs += f"&symbol={sym}"
        path = f"/api/v1/private/position/list/history_positions?{qs}"
        try:
            resp = await _contract_get(path, api_key, api_secret)
        except Exception as e:
            logger.warning(f"MEXC history_positions page {page}: {e}")
            break
        rows = _parse_history_records(resp)
        if not rows and page > 1:
            break
        for r in rows:
            if str(r.get("positionId")) == pid:
                return r
        if len(rows) < 100:
            break
    # без фільтра symbol — остання спроба (рідше, більше шуму)
    if sym:
        return await _fetch_history_position_record(api_key, api_secret, position_id, None)
    return None


async def get_mexc_real_pnl(
    symbol_raw: str,
    api_key: str,
    api_secret: str,
    *,
    position_id: str | int | None = None,
    pos_realised: float | None = None,
    pos_fee: float | None = None,
) -> Optional[float]:
    """
    Реалізований PnL при закритті.
    1) Якщо є position_id — беремо realised з history_positions (найточніше).
    2) Інакше fallback на знімок pos_realised з open_positions (може бути змішаним).
    pos_fee зарезервовано для сумісності виклику; комісія вже врахована в realised на біржі.
    """
    _ = pos_fee
    if position_id is not None:
        rec = await _fetch_history_position_record(api_key, api_secret, position_id, symbol_raw)
        if rec is not None and rec.get("realised") is not None:
            try:
                return float(rec["realised"])
            except (TypeError, ValueError):
                pass
    if pos_realised is not None:
        return float(pos_realised)
    return None


async def enrich_mexc_closed_trade(
    normalized: dict,
    api_key: str,
    api_secret: str,
    position_id: str | int,
    symbol_raw: str,
    pos_snapshot: dict,
) -> None:
    """
    Підміна PnL/ціни/комісії з history_positions (офіційні поля біржі).
    Якщо запис не знайдено — fallback на get_mexc_real_pnl (знімок realised).
    """
    rec = await _fetch_history_position_record(api_key, api_secret, position_id, symbol_raw)
    if rec:
        if rec.get("realised") is not None:
            rv = float(rec["realised"])
            normalized["total_pnl"] = rv
            normalized["profit_loss"] = rv
        cap = rec.get("closeAvgPrice")
        if cap is not None and float(cap or 0) > 0:
            normalized["exit_price"] = float(cap)
        hf = rec.get("holdFee")
        if hf is not None:
            normalized["fees"] = abs(float(hf))
        ot = rec.get("openType")
        if ot is not None and str(ot).strip() != "":
            try:
                oti = int(ot)
                normalized["margin_type"] = "ISOLATED" if oti == 1 else "CROSS"
            except (TypeError, ValueError):
                pass
        return
    _pos_real = float(
        pos_snapshot.get("realised", pos_snapshot.get("_realised_api", 0)) or 0
    ) or None
    alt = await get_mexc_real_pnl(
        symbol_raw,
        api_key,
        api_secret,
        position_id=None,
        pos_realised=_pos_real,
        pos_fee=None,
    )
    if alt is not None:
        normalized["total_pnl"] = alt
        normalized["profit_loss"] = alt


def infer_margin_type_from_snapshot(pos: dict) -> str:
    """
    CROSS / ISOLATED зі знімка позиції (різні біржі) для PDF/Excel.
    MEXC: openType 1 = isolated, 2 = cross. Якщо openType немає — раніше помилково підставляли 1;
    типовий USDT-M без поля — cross.
    """
    mm = pos.get("margin_mode")
    if mm in ("CROSS", "ISOLATED"):
        return mm
    for key in ("marginType", "margin_type"):
        mt = str(pos.get(key) or "").lower()
        if mt in ("cross", "isolated"):
            return "CROSS" if mt == "cross" else "ISOLATED"
    info = pos.get("info")
    if isinstance(info, dict):
        mgn = str(
            info.get("mgnMode")
            or info.get("marginType")
            or info.get("margin_mode")
            or ""
        ).lower()
        if mgn in ("cross", "isolated"):
            return "CROSS" if mgn == "cross" else "ISOLATED"
    ot = pos.get("openType")
    if ot is not None and str(ot).strip() != "":
        try:
            oti = int(ot)
            return "ISOLATED" if oti == 1 else "CROSS"
        except (TypeError, ValueError):
            pass
    return "CROSS"


def normalize_closed_futures_position(pos: dict, user_id: int) -> dict:
    """
    Fallback-нормалізація, якщо API історії недоступний.
    holdVol — кількість контрактів; обов'язково множимо на contractSize (об'єм у базовому активі).
    """
    symbol = str(pos.get("symbol", ""))
    pos_type = "LONG" if pos.get("positionType") == 1 else "SHORT"
    margin_type = infer_margin_type_from_snapshot(pos)
    leverage = int(pos.get("leverage", 1) or 1)
    entry = float(pos.get("openAvgPrice", 0) or 0)
    exit_p = float(
        pos.get("currentPrice")
        or pos.get("markPrice")
        or pos.get("closeAvgPrice")
        or 0
    ) or entry
    hold_vol = float(pos.get("holdVol", 0) or 0)
    cs = float(pos.get("_contractSize", 1) or 1)
    base_qty = hold_vol * cs
    if pos_type == "LONG":
        price_pnl = (exit_p - entry) * base_qty
    else:
        price_pnl = (entry - exit_p) * base_qty
    taker = 0.0006
    notional = entry * base_qty if entry and base_qty else 0.0
    fees = notional * taker * 2 if notional else 0.0
    total = price_pnl - fees
    return {
        "user_id": user_id,
        "exchange": "mexc",
        "trade_id": f"fut_{pos.get('positionId', '')}",
        "date": datetime.utcnow(),
        "pair": symbol.replace("_", "/"),
        "position_type": pos_type,
        "margin_type": margin_type,
        "leverage": leverage,
        "entry_price": entry,
        "exit_price": exit_p,
        "amount": base_qty,
        "profit_loss": price_pnl,
        "fees": fees,
        "total_pnl": total,
        "raw_data": json.dumps(pos, default=str)[:2000],
    }


def _spot_query_string(params: dict) -> str:
    """Параметри для підпису Spot v3 (sorted key=value)."""
    ts = int(time.time() * 1000)
    p = dict(params)
    p["timestamp"] = ts
    p["recvWindow"] = 5000
    return urlencode(sorted((k, str(v)) for k, v in p.items()))


async def _spot_signed_get(path: str, api_key: str, api_secret: str, params: dict) -> Any:
    qs_base = _spot_query_string(params)
    sig = hmac.new(api_secret.encode(), qs_base.encode(), hashlib.sha256).hexdigest()
    url = f"{SPOT_BASE}/api/v3/{path}?{qs_base}&signature={sig}"
    headers = {"X-MEXC-APIKEY": api_key}
    async with aiohttp.ClientSession() as session:
        async with session.get(url, headers=headers, timeout=aiohttp.ClientTimeout(total=25)) as resp:
            text = await resp.text()
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                return {"raw": text[:500]}


async def test_connection(api_key: str, api_secret: str) -> dict:
    try:
        r = await _contract_get("/api/v1/private/position/open_positions", api_key, api_secret)
        if r.get("success") is True or (r.get("code") in (0, "0", None) and "data" in r):
            return {"ok": True}
        msg = str(r.get("message") or r.get("msg") or r)[:200]
        return {"ok": False, "error": msg}
    except Exception as e:
        return {"ok": False, "error": str(e)[:200]}


def _decrypt_user_keys(user) -> tuple[str, str]:
    return decrypt(user.encrypted_api_key), decrypt(user.encrypted_api_secret)


def _normalize_mexc_contract_symbol(symbol: str) -> str:
    """BTC_USDT / BTCUSDT / BTC/USDT → BTC_USDT для публічних endpoint."""
    if not symbol:
        return ""
    s = symbol.strip().replace("/", "_").replace(":USDT", "").upper()
    if s.endswith("USDT") and not s.endswith("_USDT"):
        s = s[:-4] + "_USDT"
    return s


async def enrich_mexc_open_position(pos: dict) -> dict:
    """
    Підготовка полів для UI: holdVol у MEXC — у контрактах, не множити напряму на ціну для USDT-номіналу.
    Додає notional_usdt, currentPrice, unrealised (єдине поле unrealised в трекері).
    """
    p = dict(pos)
    cs = float(p.get("_contractSize", 1) or 1)
    sym = str(p.get("symbol", ""))
    hold = abs(float(p.get("holdVol", 0) or 0))
    entry = float(p.get("openAvgPrice", p.get("holdAvgPrice", 0)) or 0)
    pos_type = int(p.get("positionType", 1) or 1)

    u = p.get("unrealised")
    if u is None:
        u = p.get("unrealized")
    p["unrealised"] = float(u or 0)

    fp = float(p.get("fairPrice") or p.get("markPrice") or p.get("currentPrice") or 0)
    if fp <= 0:
        fp = await get_current_price(sym)
    p["currentPrice"] = fp
    p["markPrice"] = fp

    base_qty = hold * cs
    if abs(p["unrealised"]) < 1e-12 and fp > 0 and entry > 0 and base_qty > 0:
        if pos_type == 1:
            p["unrealised"] = (fp - entry) * base_qty
        else:
            p["unrealised"] = (entry - fp) * base_qty

    pv = p.get("positionValue")
    if pv is not None and float(pv or 0) > 0:
        p["notional_usdt"] = float(pv)
    else:
        im = float(p.get("im", 0) or 0)
        lev = int(p.get("leverage", 1) or 1)
        if im > 0 and lev > 0:
            p["notional_usdt"] = im * lev
        elif fp > 0 and hold > 0:
            p["notional_usdt"] = hold * cs * fp
        else:
            p["notional_usdt"] = 0.0

    return p


async def fetch_open_futures_positions(user) -> list[dict]:
    ak, ask = _decrypt_user_keys(user)
    r = await _contract_get("/api/v1/private/position/open_positions", ak, ask)
    if not r.get("success"):
        logger.warning(f"MEXC open_positions: {r.get('message') or r}")
        return []
    rows = r.get("data") or []
    if not rows:
        return []
    syms = [str(p.get("symbol", "")) for p in rows]
    sizes = await asyncio.gather(*[get_contract_size_cached(s) for s in syms])
    out = []
    for pos, contract_size in zip(rows, sizes):
        p = dict(pos)
        p["_realised_api"] = float(pos.get("realised", 0) or 0)
        p["_contractSize"] = contract_size
        out.append(await enrich_mexc_open_position(p))
    return out


async def get_contract_size_cached(symbol: str) -> float:
    if not symbol:
        return 1.0
    if symbol in _contract_size_cache:
        return _contract_size_cache[symbol]
    try:
        async with aiohttp.ClientSession() as session:
            url = f"{CONTRACT_BASE}/api/v1/contract/detail"
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=20)) as resp:
                data = await resp.json()
        arr = data.get("data") or []
        for c in arr:
            s = c.get("symbol")
            if s:
                _contract_size_cache[s] = float(c.get("contractSize", 1) or 1)
        return _contract_size_cache.get(symbol, 1.0)
    except Exception as e:
        logger.warning(f"contract/detail error: {e}")
        return 1.0


async def get_current_price(symbol: str) -> float:
    sym = _normalize_mexc_contract_symbol(symbol)
    if not sym:
        return 0.0

    async def _get(path_suffix: str, data_key: str) -> float:
        try:
            async with aiohttp.ClientSession() as session:
                url = f"{CONTRACT_BASE}/api/v1/contract/{path_suffix}/{sym}"
                async with session.get(url, timeout=aiohttp.ClientTimeout(total=10)) as resp:
                    data = await resp.json()
            if not data.get("success") or not data.get("data"):
                return 0.0
            d = data["data"]
            if isinstance(d, dict):
                v = d.get(data_key) or d.get("fairPrice") or d.get("indexPrice")
                return float(v or 0)
        except Exception as e:
            logger.debug(f"MEXC price {path_suffix} {sym}: {e}")
        return 0.0

    fp = await _get("fair_price", "fairPrice")
    if fp > 0:
        return fp
    fp = await _get("index_price", "indexPrice")
    return fp


def _mexc_pair_from_spot_symbol(sym: str) -> str:
    if sym.endswith("USDT"):
        base = sym[:-4]
        return f"{base}/USDT"
    return sym


def normalize_spot_trade(raw: dict, user_id: int) -> dict:
    price = float(raw.get("price", 0) or 0)
    qty = float(raw.get("qty", 0) or 0)
    fee = float(raw.get("commission", 0) or 0)
    ts = int(raw.get("time", 0) or 0)
    sym = str(raw.get("symbol", ""))
    pair = _mexc_pair_from_spot_symbol(sym)
    side = "BUY" if raw.get("isBuyer") else "SELL"
    dt = datetime.utcfromtimestamp(ts / 1000) if ts else datetime.utcnow()
    return {
        "user_id": user_id,
        "trade_id": f"spot_{raw.get('id', '')}",
        "date": dt,
        "pair": pair,
        "position_type": side,
        "margin_type": "SPOT",
        "leverage": 1,
        "entry_price": price,
        "exit_price": price,
        "amount": qty,
        "profit_loss": 0,
        "fees": fee,
        "total_pnl": -fee,
        "raw_data": json.dumps(raw, default=str)[:1500],
    }


def _collect_spot_symbols_from_account(account: dict) -> set[str]:
    out: set[str] = set()
    for b in account.get("balances") or []:
        asset = str(b.get("asset", "")).upper()
        if not asset or asset == "USDT":
            continue
        try:
            free = float(b.get("free", 0) or 0)
            locked = float(b.get("locked", 0) or 0)
        except (TypeError, ValueError):
            continue
        if free + locked <= 0:
            continue
        out.add(f"{asset}USDT")
    return out


async def fetch_spot_trades(user, since_ms: int) -> list[dict]:
    """Завантажує угоди споту (myTrades) по символах з балансу та дефолтному списку."""
    ak, sk = _decrypt_user_keys(user)
    acc = await _spot_signed_get("account", ak, sk, {})
    symbols = set(_DEFAULT_SPOT_SYMBOLS)
    if isinstance(acc, dict) and acc.get("balances"):
        symbols |= _collect_spot_symbols_from_account(acc)
    elif isinstance(acc, dict) and acc.get("code") not in (None, 200, "200"):
        logger.warning(f"MEXC spot account: {str(acc)[:200]}")
    out: list[dict] = []
    sem = asyncio.Semaphore(6)

    async def fetch_one(sym: str):
        async with sem:
            trades: list[dict] = []
            start = since_ms
            for _ in range(25):
                chunk = await _spot_signed_get(
                    "myTrades",
                    ak,
                    sk,
                    {"symbol": sym, "startTime": start, "limit": 1000},
                )
                if not isinstance(chunk, list):
                    break
                if not chunk:
                    break
                trades.extend(chunk)
                last_t = int(chunk[-1].get("time", 0) or 0)
                if last_t <= start or len(chunk) < 1000:
                    break
                start = last_t + 1
            return trades

    tasks = [fetch_one(s) for s in sorted(symbols)]
    chunks = await asyncio.gather(*tasks, return_exceptions=True)
    for ch in chunks:
        if isinstance(ch, Exception):
            logger.debug(f"spot trades chunk err: {ch}")
            continue
        out.extend(ch)
    return out
