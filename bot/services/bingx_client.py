"""
BingX API client via ccxt.
"""
import asyncio
import logging
import time as time_mod

import ccxt.async_support as ccxt
from datetime import datetime
from bot.security.crypto import decrypt
from bot.models.schema import Exchange

logger = logging.getLogger(__name__)


def _build_client(api_key: str, api_secret: str, market_type: str = "spot") -> ccxt.bingx:
    return ccxt.bingx({
        'apiKey': api_key,
        'secret': api_secret,
        'enableRateLimit': True,
        'options': {'defaultType': market_type},
    })


async def test_connection(api_key: str, api_secret: str) -> dict:
    client = _build_client(api_key, api_secret, "spot")
    try:
        balance = await client.fetch_balance()
        return {'ok': True, 'balance': balance.get('total', {})}
    except ccxt.AuthenticationError:
        return {'ok': False, 'error': 'Invalid API key or secret'}
    except Exception as e:
        return {'ok': False, 'error': str(e)[:200]}
    finally:
        await client.close()


async def fetch_spot_trades(exchange: Exchange, since_ms: int = None) -> list:
    api_key    = decrypt(exchange.encrypted_api_key)
    api_secret = decrypt(exchange.encrypted_api_secret)
    client = _build_client(api_key, api_secret, "spot")
    all_trades = []
    try:
        markets = await client.load_markets()
        usdt_pairs = [s for s in markets if s.endswith('/USDT') and ':' not in s][:50]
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


# Типи потоку, які не є закриттям угоди / реалізованим PnL з трейду
# Якщо income не дав символів — все одно перевірити типові пари (часті угоди).
_MAJOR_SWAP = (
    "BTC/USDT:USDT",
    "ETH/USDT:USDT",
    "SOL/USDT:USDT",
    "XRP/USDT:USDT",
    "DOGE/USDT:USDT",
    "BNB/USDT:USDT",
    "ADA/USDT:USDT",
    "AVAX/USDT:USDT",
    "LINK/USDT:USDT",
    "DOT/USDT:USDT",
    "POL/USDT:USDT",
    "MATIC/USDT:USDT",
    "LTC/USDT:USDT",
    "OP/USDT:USDT",
    "ARB/USDT:USDT",
    "SUI/USDT:USDT",
)

# Повне сканування всіх USDT-M пар дає сотні секунд; обмежуємо fillHistory + positionHistory.
_BINGX_MAX_HEAVY_SYMBOLS = 80


def _bingx_heavy_symbols(symbols_all: list[str], income_syms: set[str], markets: dict) -> list[str]:
    """Пріоритет: символи з income → major → решта, не більше _BINGX_MAX_HEAVY_SYMBOLS."""
    cap = _BINGX_MAX_HEAVY_SYMBOLS
    if len(symbols_all) <= cap:
        return symbols_all
    pr: list[str] = []
    seen: set[str] = set()

    def _push(s: str) -> bool:
        if len(pr) >= cap:
            return False
        if s not in seen and s in markets:
            pr.append(s)
            seen.add(s)
        return len(pr) < cap

    for s in sorted(income_syms):
        if not _push(s):
            return pr
    for s in _MAJOR_SWAP:
        if not _push(s):
            return pr
    for s in symbols_all:
        if s not in seen:
            _push(s)
        if len(pr) >= cap:
            break
    return pr[:cap]


_BINGX_INCOME_SKIP = frozenset({
    "FUNDING_FEE",
    "TRANSFER",
    "INSURANCE",
    "REFERRAL",
    "BONUS",
    "COUPON",
    "SYSTEM",
})


def _api_symbol_to_ccxt_swap(sym: str) -> str:
    """BTC-USDT → BTC/USDT:USDT"""
    s = (sym or "").strip()
    if not s:
        return "UNKNOWN/USDT:USDT"
    if "-USDT" in s:
        base = s.replace("-USDT", "").split("-")[0]
        return f"{base}/USDT:USDT"
    return f"{s}/USDT:USDT"


def _realized_pnl_from_bingx_fill(f: dict) -> float:
    """Різні назви полів у fillHistory / allFillOrders / inverse."""
    if not isinstance(f, dict):
        return 0.0
    for k in (
        "realisedPNL",
        "realizedPNL",
        "realizedPnl",
        "realisedPnl",
        "realisedProfit",
        "realizedProfit",
        "netProfit",
    ):
        if k in f:
            try:
                return float(f[k] or 0)
            except (TypeError, ValueError):
                pass
    for k, v in f.items():
        lk = str(k).lower()
        if "unreal" in lk:
            continue
        if "realised" in lk or "realized" in lk:
            try:
                return float(v or 0)
            except (TypeError, ValueError):
                continue
    return 0.0


def _fills_from_fillhistory_data(data) -> list:
    """Різні версії API обгортають масив по-різному."""
    if data is None:
        return []
    if isinstance(data, list):
        return [x for x in data if isinstance(x, dict)]
    if not isinstance(data, dict):
        return []
    for key in (
        "fill_history_orders",
        "fillOrders",
        "fill_orders",
        "fills",
        "orders",
        "list",
        "data",
    ):
        raw = data.get(key)
        if isinstance(raw, list) and raw:
            got = [x for x in raw if isinstance(x, dict)]
            if got:
                return got
    return []


def _income_rows_from_response(resp: dict) -> list[dict]:
    """data може бути list або object з вкладеним масивом."""
    if not isinstance(resp, dict):
        return []
    data = resp.get("data")
    if isinstance(data, list):
        return [x for x in data if isinstance(x, dict)]
    if isinstance(data, dict):
        for key in ("incomeList", "list", "rows", "data", "records"):
            inner = data.get(key)
            if isinstance(inner, list) and inner:
                return [x for x in inner if isinstance(x, dict)]
    return []


def _bingx_response_ok(resp: dict) -> bool:
    if not isinstance(resp, dict):
        return False
    code = resp.get("code")
    if code is None:
        return True
    s = str(code).strip()
    return s in ("0", "00", "") or code in (0,)


def _synthetic_trade_from_income(row: dict) -> dict | None:
    """
    Рядок GET /openApi/swap/v2/user/income → структура для normalize_trade.
    """
    itype = str(row.get("incomeType") or "").upper()
    if itype in _BINGX_INCOME_SKIP:
        return None
    ts = int(row.get("time") or 0)
    if ts <= 0:
        return None
    inc = float(row.get("income") or 0)
    tran = str(row.get("tranId") or "").strip()
    tr = str(row.get("tradeId") or "").strip()
    sym_ccxt = _api_symbol_to_ccxt_swap(row.get("symbol") or "")
    uid = tran or tr or f"t{ts}"
    iid = f"bx_inc_{uid}_{ts}_{itype}"
    info_txt = str(row.get("info") or "")
    ps = "LONG"
    if "SHORT" in info_txt.upper() or "short" in info_txt.lower():
        ps = "SHORT"
    elif "LONG" in info_txt.upper():
        ps = "LONG"
    return {
        "id": iid,
        "timestamp": ts,
        "symbol": sym_ccxt,
        "side": "buy" if ps == "LONG" else "sell",
        "price": 0.0,
        "amount": 0.0,
        "average": 0.0,
        "fee": {"cost": 0.0, "currency": "USDT"},
        "info": {
            "realizedPnl": inc,
            "positionSide": ps,
            "incomeType": itype,
            "tranId": tran,
            "tradeId": tr,
            "incomeRemark": info_txt,
        },
    }


async def _fetch_user_income_page(
    client: ccxt.bingx, since_ms: int, end_ms: int, income_type: str | None
) -> list[dict]:
    out: list[dict] = []
    cursor = since_ms
    for _ in range(200):
        req: dict = {"limit": 1000, "startTime": cursor, "endTime": end_ms}
        if income_type:
            req["incomeType"] = income_type
        try:
            resp = await client.swapV2PrivateGetUserIncome(req)
        except Exception as e:
            logger.debug("bingx swapV2PrivateGetUserIncome %s: %s", income_type or "all", e)
            break
        if not isinstance(resp, dict):
            break
        if not _bingx_response_ok(resp):
            logger.debug("bingx user/income code=%s msg=%s", resp.get("code"), resp.get("msg"))
            break
        chunk = _income_rows_from_response(resp)
        if not chunk:
            break
        out.extend(chunk)
        if len(chunk) < 1000:
            break
        last_t = int(chunk[-1].get("time") or 0)
        if last_t <= cursor:
            break
        cursor = last_t + 1
        await asyncio.sleep(0.06)
    return out


async def _fetch_user_income_swaps(client: ccxt.bingx, since_ms: int | None) -> list[dict]:
    """
    Пагінація swap/v2/user/income (весь акаунт), як у Binance income.
    Спочатку без incomeType; якщо порожньо — кілька типових значень (різні регіони/API).
    """
    end_ms = int(time_mod.time() * 1000)
    start = int(since_ms) if since_ms else end_ms - 90 * 86400 * 1000

    merged: list[dict] = []
    seen_tran: set[str] = set()

    def _add_chunk(chunk: list[dict]) -> None:
        for r in chunk:
            if not isinstance(r, dict):
                continue
            # Раніше ключ був лише tranId|time — порожні tranId зливали десятки рядків в один.
            k = "|".join(
                (
                    str(r.get("tranId") or ""),
                    str(r.get("tradeId") or ""),
                    str(r.get("time") or ""),
                    str(r.get("incomeType") or ""),
                    str(r.get("income") or ""),
                    str(r.get("symbol") or ""),
                )
            )
            if k in seen_tran:
                continue
            seen_tran.add(k)
            merged.append(r)

    _add_chunk(await _fetch_user_income_page(client, start, end_ms, None))
    if not merged:
        for itype in ("REALIZED_PNL", "REALIZED_PROFIT", "TRADING_PROFIT", "POSITION_CLOSE"):
            _add_chunk(await _fetch_user_income_page(client, start, end_ms, itype))
            if merged:
                break
            await asyncio.sleep(0.06)

    return merged


def _synthetic_trade_from_fill_history(
    f: dict, sym_ccxt: str, ts_ms: int
) -> dict | None:
    """
    Рядок fill_history_orders (realisedPNL на закриваючому філі).
    """
    rp = _realized_pnl_from_bingx_fill(f)
    if abs(rp) < 1e-12:
        return None
    comm = float(f.get("commission") or 0)
    price = float(f.get("price") or f.get("tradePrice") or 0)
    vol = abs(float(f.get("volume") or f.get("qty") or 0))
    pos_side = str(f.get("positionSide") or "").upper()
    side = str(f.get("side") or "").upper()
    if pos_side in ("LONG", "SHORT"):
        ps = pos_side
    elif side == "BUY":
        ps = "LONG"
    elif side == "SELL":
        ps = "SHORT"
    else:
        ps = "LONG"
    oid = str(f.get("orderId") or f.get("tradeId") or "")
    tid = f"bx_fh_{oid}_{ts_ms}_{rp}"
    return {
        "id": tid,
        "timestamp": ts_ms,
        "symbol": sym_ccxt,
        "side": "buy" if ps == "LONG" else "sell",
        "price": price,
        "amount": vol,
        "average": price,
        "fee": {"cost": abs(comm), "currency": "USDT"},
        "info": {
            "realizedPnl": rp,
            "positionSide": ps,
            "leverage": int(float(f.get("leverage") or 1)),
            "fill_row": f,
        },
    }


async def _fetch_fill_history_symbol(
    client: ccxt.bingx,
    market_id: str,
    sym_ccxt: str,
    since_ms: int,
    end_ms: int,
    trading_unit: str | None = None,
) -> list[dict]:
    """Пагінація swap/v2/trade/fillHistory по одному символу (як get_real_pnl)."""
    out: list[dict] = []
    cursor = int(since_ms)
    for _ in range(150):
        req: dict = {
            "symbol": market_id,
            "startTs": cursor,
            "limit": 100,
        }
        if trading_unit:
            req["tradingUnit"] = trading_unit
        if end_ms and end_ms > cursor:
            req["endTs"] = int(end_ms)
        try:
            resp = await client.swapV2PrivateGetTradeFillHistory(req)
        except Exception as e:
            logger.debug("bingx fillHistory %s: %s", market_id, e)
            break
        if not _bingx_response_ok(resp):
            logger.debug("bingx fillHistory code=%s msg=%s", resp.get("code"), resp.get("msg"))
            break
        data = resp.get("data") if isinstance(resp, dict) else {}
        fills = _fills_from_fillhistory_data(data)
        if not fills:
            break
        page_ts: list[int] = []
        for f in fills:
            if not isinstance(f, dict):
                continue
            ft = f.get("filledTime") or f.get("filledTm")
            tms = client.parse8601(ft) if ft else 0
            if not tms and isinstance(ft, (int, float)):
                tms = int(ft)
            if not tms:
                tms = cursor
            page_ts.append(tms)
            st = _synthetic_trade_from_fill_history(f, sym_ccxt, tms)
            if st:
                out.append(st)
        if len(fills) < 100:
            break
        if not page_ts:
            break
        last_ms = max(page_ts)
        if last_ms <= cursor:
            last_ms = cursor + 60_000
        cursor = last_ms + 1
        await asyncio.sleep(0.06)
    return out


def _synthetic_trade_from_position_history(p: dict) -> dict:
    """
    Результат ccxt fetch_position_history → структура для normalize_trade.
    У BingX my_trades / allFillOrders часто не дають потрібного для синку; історія позицій — надійніше.
    """
    info = dict(p.get("info") or {})
    pid = str(p.get("id") or info.get("positionId") or "")
    ts = p.get("lastUpdateTimestamp") or p.get("timestamp")
    sym = p.get("symbol") or ""
    rp = p.get("realizedPnl")
    if rp is None:
        net = float(
            info.get("netProfit")
            or info.get("realisedProfit")
            or info.get("realizedProfit")
            or 0
        )
    else:
        net = float(rp or 0)
    comm = float(info.get("positionCommission") or 0)
    entry = float(p.get("entryPrice") or info.get("avgPrice") or 0)
    exit_p = float(info.get("avgClosePrice") or entry)
    amt = abs(float(p.get("contracts") or info.get("closePositionAmt") or info.get("positionAmt") or 0))
    ps = str(info.get("positionSide") or p.get("side") or "").upper()
    if ps not in ("LONG", "SHORT"):
        ps = "LONG" if str(p.get("side", "")).lower() == "long" else "SHORT"
    return {
        "id": f"bx_ph_{pid}_{ts}",
        "timestamp": ts,
        "symbol": sym,
        "side": "buy" if ps == "LONG" else "sell",
        "price": entry,
        "amount": amt,
        "average": exit_p,
        "fee": {"cost": abs(comm), "currency": "USDT"},
        "info": {
            **info,
            "realizedPnl": net,
            "positionSide": ps,
            "leverage": int(float(info.get("leverage") or p.get("leverage") or 1)),
        },
    }


def _raw_from_ccxt_my_trade(t: dict) -> dict | None:
    """fetch_my_trades (swap / allFillOrders) → raw для normalize_trade; PnL у сирому info."""
    info = t.get("info") if isinstance(t.get("info"), dict) else {}
    rp = _realized_pnl_from_bingx_fill(info)
    if abs(rp) < 1e-12:
        return None
    sym = str(t.get("symbol") or "")
    ts = int(t.get("timestamp") or 0)
    oid = str(t.get("order") or info.get("orderId") or t.get("id") or "")
    ps = str(info.get("positionSide") or "").upper()
    if ps not in ("LONG", "SHORT"):
        sd = str(t.get("side") or "").lower()
        ps = "LONG" if sd == "buy" else "SHORT"
    return {
        "id": f"bx_my_{oid}_{ts}_{rp}",
        "timestamp": ts,
        "symbol": sym,
        "side": "buy" if ps == "LONG" else "sell",
        "price": float(t.get("price") or 0),
        "amount": float(t.get("amount") or 0),
        "average": float(t.get("price") or 0),
        "fee": t.get("fee") if isinstance(t.get("fee"), dict) else {"cost": 0.0, "currency": "USDT"},
        "info": {
            **info,
            "realizedPnl": rp,
            "positionSide": ps,
        },
    }


async def _fetch_my_trades_swap_paginated(
    client: ccxt.bingx, symbol: str, since_ms: int, end_ms: int
) -> list[dict]:
    out: list[dict] = []
    since = int(since_ms)
    for _ in range(80):
        try:
            batch = await client.fetch_my_trades(
                symbol, since, 100, params={"until": int(end_ms)}
            )
        except Exception as e:
            logger.debug("bingx fetch_my_trades %s: %s", symbol, e)
            break
        if not batch:
            break
        out.extend(batch)
        last_ts = batch[-1].get("timestamp")
        if last_ts is None:
            break
        last_ts = int(last_ts)
        if last_ts <= since or len(batch) < 100:
            break
        since = last_ts + 1
        await asyncio.sleep(0.06)
    return out


def _approx_close_key(raw: dict) -> tuple:
    """Дедуп між income та position history (одне закриття — один рядок у БД)."""
    info = raw.get("info") if isinstance(raw.get("info"), dict) else {}
    pnl = float(info.get("realizedPnl") or info.get("realisedProfit") or info.get("realizedProfit") or 0)
    ts = int(raw.get("timestamp") or 0)
    sym = str(raw.get("symbol") or "")
    return (sym, ts // 120000, round(pnl, 4))


async def fetch_futures_trades(exchange: Exchange, since_ms: int = None) -> list:
    """
    Тільки закриті позиції (fetch_position_history) — не ордери/філи/income.
    Один запис у журналі = одне закриття позиції на біржі.
    """
    api_key = decrypt(exchange.encrypted_api_key)
    api_secret = decrypt(exchange.encrypted_api_secret)
    client = _build_client(api_key, api_secret, "swap")
    out: list = []
    seen_keys: set = set()
    try:
        await client.load_markets()

        end_ms = int(time_mod.time() * 1000)
        since_eff = int(since_ms) if since_ms is not None else end_ms - 90 * 86400 * 1000

        markets = client.markets or {}
        symbols_all = sorted(
            s
            for s, m in markets.items()
            if s.endswith("/USDT:USDT") and (m.get("swap") or m.get("linear"))
        )
        if not symbols_all:
            symbols_all = sorted(s for s in markets if s.endswith("/USDT:USDT"))

        heavy = _bingx_heavy_symbols(symbols_all, set(), markets)

        sem = asyncio.Semaphore(12)

        async def _one(sym: str) -> list:
            async with sem:
                try:
                    ph = await client.fetch_position_history(sym, since_eff, 200)
                except Exception as e:
                    logger.debug("bingx fetch_position_history %s: %s", sym, e)
                    return []
                rows = ph if isinstance(ph, list) else ([ph] if ph else [])
                return [_synthetic_trade_from_position_history(x) for x in rows if isinstance(x, dict)]

        parts = await asyncio.gather(*[_one(s) for s in heavy], return_exceptions=True)
        for part in parts:
            if isinstance(part, Exception):
                continue
            for raw in part:
                k = _approx_close_key(raw)
                if k in seen_keys:
                    continue
                seen_keys.add(k)
                out.append(raw)
        if not out:
            logger.debug("bingx: 0 закритих позицій у fetch_position_history")
    except Exception as e:
        logger.warning("bingx fetch_futures_trades: %s", e)
        return []
    finally:
        await client.close()
    return out


async def fetch_open_futures_positions(exchange: Exchange) -> list:
    """BingX позиції через прямий REST — GET /openApi/swap/v2/user/positions"""
    import logging, aiohttp, hmac, hashlib, time as _t
    log = logging.getLogger(__name__)
    ak  = decrypt(exchange.encrypted_api_key)
    ask = decrypt(exchange.encrypted_api_secret)

    BASE  = "https://open-api.bingx.com"
    path  = "/openApi/swap/v2/user/positions"
    ts    = str(int(_t.time() * 1000))
    query = f"timestamp={ts}"
    sig   = hmac.new(ask.encode(), query.encode(), hashlib.sha256).hexdigest()
    query += f"&signature={sig}"

    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=8)) as s:
            async with s.get(
                f"{BASE}{path}?{query}",
                headers={"X-BX-APIKEY": ak, "Content-Type": "application/json"}
            ) as r:
                data = await r.json()
                positions = data.get('data', [])
                if isinstance(positions, dict):
                    positions = positions.get('positions', [])
                log.info(f"[bingx] raw positions: {len(positions) if isinstance(positions, list) else positions}")
                result = []
                for p in (positions if isinstance(positions, list) else []):
                    amt = abs(float(p.get('positionAmt', 0) or p.get('availableAmt', 0) or 0))
                    if amt == 0:
                        continue
                    sym    = p.get('symbol', '')           # BTC-USDT
                    base   = sym.replace('-USDT', '').replace('-', '/')
                    symbol = f"{base}/USDT:USDT"
                    side   = 'long' if float(p.get('positionAmt', 0) or 0) > 0 else 'short'
                    result.append({
                        'symbol':         symbol,
                        'side':           side,
                        'contracts':      amt,
                        'entryPrice':     float(p.get('avgPrice', 0) or p.get('entryPrice', 0) or 0),
                        'markPrice':      float(p.get('markPrice', 0) or 0),
                        'liquidationPrice': float(p.get('liquidationPrice', 0) or 0),
                        'leverage':       int(float(p.get('leverage', 1) or 1)),
                        'unrealizedPnl':  float(p.get('unrealizedProfit', 0) or 0),
                        'realizedPnl':    float(p.get('realizedPnl', 0) or p.get('realisedPnl', 0) or 0),
                        'initialMargin':  float(p.get('initialMargin', 0) or 0),
                        'notional_usdt':  abs(float(p.get('positionAmt', 0) or 0)) * abs(float(p.get('avgPrice', 0) or p.get('entryPrice', 0) or 0)),
                        'info':           p,
                        '_raw_symbol':    symbol,
                    })
                log.info(f"[bingx] open positions: {len(result)}")
                return result
    except Exception as e:
        log.error(f"[bingx] positions error: {e}")
        return []


def normalize_trade(raw: dict, user_id: int, trade_type: str = "spot") -> dict:
    side = raw.get('side', '').lower()
    fee  = float(raw.get('fee', {}).get('cost', 0) or 0)
    info = raw.get('info', {})
    pnl = float(
        info.get("realizedPnl", 0)
        or info.get("realisedProfit", 0)
        or info.get("realizedProfit", 0)
        or 0
    )
    ps = str(info.get("positionSide") or "").upper()
    if trade_type == "futures" and ps in ("LONG", "SHORT"):
        pos_type = ps
    else:
        pos_type = "LONG" if side == "buy" else "SHORT"
    if trade_type == "futures" and "isolated" in info:
        margin_t = "ISOLATED" if info.get("isolated") else "CROSS"
    else:
        margin_t = "SPOT" if trade_type == "spot" else "CROSS"
    return {
        'user_id':       user_id,
        'exchange':      'bingx',
        'trade_id':      f"bx_{raw.get('id') or (raw.get('info') or {}).get('tradeId', '')}_{trade_type}",
        'date':          datetime.fromtimestamp(raw['timestamp'] / 1000) if raw.get('timestamp') else datetime.utcnow(),
        'pair':          raw.get('symbol', 'UNKNOWN'),
        'position_type': pos_type,
        'margin_type':   margin_t,
        'leverage':      int(info.get('leverage', 1) or 1),
        'entry_price':   float(raw.get('price', 0) or 0),
        'exit_price':    float(raw.get('average', 0) or raw.get('price', 0) or 0),
        'amount':        float(raw.get('amount', 0) or 0),
        'profit_loss':   pnl,
        'fees':          fee,
        'total_pnl':     pnl - fee,
        'raw_data':      str(raw)[:2000],
    }


async def get_current_price(symbol_raw: str, api_key: str, api_secret: str) -> float:
    """Свіжа ціна з BingX."""
    client = _build_client(api_key, api_secret, "swap")
    try:
        ticker = await client.fetch_ticker(symbol_raw)
        return float(ticker.get('last', 0) or 0)
    except Exception:
        return 0.0
    finally:
        await client.close()


async def get_real_pnl(symbol_raw: str, api_key: str, api_secret: str) -> float | None:
    """Реальний PnL з BingX через /openApi/swap/v2/trade/fillHistory.
    Формула: sum(realisedPNL + commission) для ВСІХ fills поточної позиції.
    Відповідає "Реалізована П/У" в інтерфейсі BingX.
    """
    import time as _t, hmac as _hmac, hashlib as _hs, aiohttp as _aio, logging
    log = logging.getLogger(__name__)
    BASE = "https://open-api.bingx.com"
    symbol_api = symbol_raw.replace('/', '-').replace(':USDT', '')

    ts       = str(int(_t.time() * 1000))
    since_ms = int((_t.time() - 300) * 1000)
    params   = f"symbol={symbol_api}&timestamp={ts}&startTs={since_ms}&limit=20"
    sig      = _hmac.new(api_secret.encode(), params.encode(), _hs.sha256).hexdigest()
    url      = f"{BASE}/openApi/swap/v2/trade/fillHistory?{params}&signature={sig}"

    try:
        async with _aio.ClientSession(timeout=_aio.ClientTimeout(total=8)) as sess:
            async with sess.get(url, headers={"X-BX-APIKEY": api_key}) as resp:
                data = await resp.json()

        fills = data.get('data', {}).get('fill_history_orders', [])
        log.info(f"[bingx] fillHistory count={len(fills)}")
        if not fills:
            return None

        # Беремо найновіший closing fill (realisedPNL != 0 → це закриваючий)
        close_fills = [f for f in fills if float(f.get('realisedPNL', 0) or 0) != 0]
        if not close_fills:
            return None

        close_fills.sort(key=lambda f: f.get('filledTime', ''), reverse=True)
        latest_close = close_fills[0]
        latest_time  = latest_close.get('filledTime', '')

        # Знаходимо парний opening fill — найближчий BUY до цього SELL (або навпаки)
        close_side = str(latest_close.get('side', '')).upper()
        open_side  = 'BUY' if close_side == 'SELL' else 'SELL'

        # Беремо всі fills що відносяться до цієї позиції (до наступного close fill)
        # Простіше: беремо closing fill + найближчий opening fill
        open_fills = [f for f in fills
                      if str(f.get('side', '')).upper() == open_side
                      and float(f.get('realisedPNL', 0) or 0) == 0
                      and f.get('filledTime', '') <= latest_time]
        
        # PnL = realisedPNL(close) + commission(close) + commission(open)
        pnl = float(latest_close.get('realisedPNL', 0) or 0)
        pnl += float(latest_close.get('commission', 0) or 0)
        
        if open_fills:
            open_fills.sort(key=lambda f: f.get('filledTime', ''), reverse=True)
            pnl += float(open_fills[0].get('commission', 0) or 0)

        log.info(f"[bingx] pnl={pnl:.4f} close={latest_close.get('realisedPNL')} close_comm={latest_close.get('commission')} open_comm={open_fills[0].get('commission') if open_fills else 0}")
        return pnl if pnl != 0 else None

    except Exception as e:
        log.warning(f"[bingx] get_real_pnl error: {e}")
        return None


def normalize_open_position(pos: dict, user_id: int) -> dict:
    side   = str(pos.get('side', 'long')).upper()
    symbol = str(pos.get('symbol', '')).replace(':USDT', '')
    inf    = pos.get('info') or {}
    # BingX: marginType часто "CROSS" / "ISOLATED" або число
    _raw_mt = str(inf.get('marginType') or inf.get('margin_type') or '').upper()
    if 'ISOLAT' in _raw_mt:
        margin_bx = 'ISOLATED'
    elif 'CROSS' in _raw_mt:
        margin_bx = 'CROSS'
    else:
        margin_bx = 'CROSS'
    return {
        'symbol':         symbol,
        'positionType':   1 if side == 'LONG' else 2,
        'leverage':       int(pos.get('leverage', 1) or 1),
        'openAvgPrice':   float(pos.get('entryPrice', 0) or 0),
        'currentPrice':   float(pos.get('markPrice', 0) or 0),
        'unrealised':     float(pos.get('unrealizedPnl', 0) or 0),
        'realised':       float(pos.get('realizedPnl', 0) or pos.get('info', {}).get('realizedPnl', 0) or 0),
        'holdVol':        abs(float(
            pos.get('contracts') or
            pos.get('info', {}).get('positionAmt') or
            pos.get('info', {}).get('size') or 0
        )),
        'liquidatePrice': float(pos.get('liquidationPrice', 0) or 0),
        'im':             float(pos.get('initialMargin', 0) or 0),
        'positionId':     f"bx_{symbol}_{side}",
        '_raw_symbol':    pos.get('symbol', symbol),
        'source':         'bingx',
        'margin_mode':    margin_bx,
        'info':           inf if isinstance(inf, dict) else {},
    }
