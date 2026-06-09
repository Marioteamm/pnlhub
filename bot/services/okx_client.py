"""
OKX API client via ccxt + прямий REST для positions / positions-history (точний realized PnL).
"""
from __future__ import annotations

import json
import logging
import time as _time
from datetime import datetime

import aiohttp
import base64
import ccxt.async_support as ccxt

import hashlib
import hmac

from bot.security.crypto import decrypt
from bot.models.schema import Exchange

logger = logging.getLogger(__name__)

OKX_BASE = "https://www.okx.com"


def _build_client(api_key: str, api_secret: str, passphrase: str, market_type: str = "spot") -> ccxt.okx:
    return ccxt.okx({
        "apiKey": api_key,
        "secret": api_secret,
        "password": passphrase,
        "enableRateLimit": True,
        "options": {"defaultType": market_type},
    })


def _okx_sign_headers(method: str, path: str, query: str, api_key: str, api_secret: str, passphrase: str, body: str = "") -> dict:
    """OKX v5: prehash = timestamp + method + path + ?query + body (query без '?')."""
    ts = _time.strftime("%Y-%m-%dT%H:%M:%S.000Z", _time.gmtime())
    q = ("?" + query) if query else ""
    msg = ts + method + path + q + body
    sig = base64.b64encode(hmac.new(api_secret.encode(), msg.encode(), hashlib.sha256).digest()).decode()
    return {
        "OK-ACCESS-KEY": api_key,
        "OK-ACCESS-SIGN": sig,
        "OK-ACCESS-TIMESTAMP": ts,
        "OK-ACCESS-PASSPHRASE": passphrase,
        "Content-Type": "application/json",
    }


async def _okx_signed_get(path: str, query: str, api_key: str, api_secret: str, passphrase: str) -> dict:
    url = OKX_BASE + path + ("?" + query if query else "")
    headers = _okx_sign_headers("GET", path, query, api_key, api_secret, passphrase)
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as s:
        async with s.get(url, headers=headers) as r:
            text = await r.text()
            try:
                return json.loads(text)
            except Exception:
                return {"code": "-1", "msg": text[:300], "data": []}


def symbol_to_okx_inst_id(symbol_raw: str) -> str:
    """
    BTC/USDT:USDT → BTC-USDT-SWAP; BTC-USDT-SWAP → як є.
    """
    if not symbol_raw:
        return ""
    s = symbol_raw.strip().replace(":USDT", "").replace("/", "-")
    if s.endswith("-USDT-SWAP"):
        return s
    if s.endswith("-USDT"):
        return s + "-SWAP"
    if s.endswith("USDT") and "-" not in s:
        # BTCUSDT → BTC-USDT-SWAP
        base = s[:-4]
        return f"{base}-USDT-SWAP"
    return s


def _okx_side_and_contracts(p: dict) -> tuple[str, float]:
    """
    Hedge: posSide long/short. Net (one-way): posSide=net, знак pos → напрямок.
    """
    pos_side = str(p.get("posSide") or "").lower()
    raw = float(p.get("pos", 0) or 0)
    if pos_side == "net":
        side = "long" if raw > 0 else "short"
        contracts = abs(raw)
        return side, contracts
    if pos_side == "long":
        return "long", abs(raw)
    if pos_side == "short":
        return "short", abs(raw)
    # fallback: за знаком pos
    if raw != 0:
        return ("long" if raw > 0 else "short"), abs(raw)
    return "long", 0.0


async def test_connection(api_key: str, api_secret: str, passphrase: str = "") -> dict:
    client = _build_client(api_key, api_secret, passphrase, "spot")
    try:
        balance = await client.fetch_balance()
        return {"ok": True, "balance": balance.get("total", {})}
    except ccxt.AuthenticationError:
        return {"ok": False, "error": "Invalid API key, secret or passphrase"}
    except Exception as e:
        return {"ok": False, "error": str(e)[:200]}
    finally:
        await client.close()


async def fetch_spot_trades(exchange: Exchange, since_ms: int = None) -> list:
    api_key = decrypt(exchange.encrypted_api_key)
    api_secret = decrypt(exchange.encrypted_api_secret)
    passphrase = decrypt(exchange.encrypted_passphrase) if exchange.encrypted_passphrase else ""
    client = _build_client(api_key, api_secret, passphrase, "spot")
    all_trades = []
    try:
        markets = await client.load_markets()
        usdt_pairs = [s for s in markets if s.endswith("/USDT") and ":" not in s][:50]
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


def _okx_inst_id_to_unified_symbol(inst_id: str, client: ccxt.okx) -> str:
    """BTC-USDT-SWAP → BTC/USDT:USDT."""
    if not inst_id:
        return "UNKNOWN/USDT:USDT"
    try:
        for sym, m in (getattr(client, "markets", None) or {}).items():
            if m.get("id") == inst_id:
                return sym
    except Exception:
        pass
    if inst_id.endswith("-USDT-SWAP"):
        base = inst_id[: -len("-USDT-SWAP")]
        return f"{base}/USDT:USDT"
    return inst_id


def _okx_position_history_row_to_raw(row: dict, client: ccxt.okx) -> dict:
    """Один рядок GET /api/v5/account/positions-history — закрита позиція, не ордер."""
    inst_id = str(row.get("instId") or "")
    sym = _okx_inst_id_to_unified_symbol(inst_id, client)
    ut = int(row.get("uTime") or 0)
    pos_id = str(row.get("posId") or "")
    rp = float(row.get("realizedPnl") or row.get("pnl") or 0)
    fee = float(row.get("fee") or 0)
    open_px = float(row.get("openAvgPx") or 0)
    close_px = float(row.get("closeAvgPx") or 0)
    amt = abs(float(row.get("closeTotalPos") or row.get("openMaxPos") or 0))
    ps = str(row.get("posSide") or "").lower()
    if ps in ("long", "short"):
        pt = "LONG" if ps == "long" else "SHORT"
    else:
        dr = str(row.get("direction") or "").lower()
        pt = "LONG" if dr == "long" else "SHORT"
    side = "buy" if pt == "LONG" else "sell"
    inf = dict(row)
    inf["pnl"] = rp
    inf["realizedPnl"] = rp
    inf["positionSide"] = pt
    return {
        "id": f"okx_ph_{pos_id}_{ut}",
        "timestamp": ut,
        "symbol": sym,
        "side": side,
        "price": open_px,
        "average": close_px,
        "amount": amt,
        "fee": {"cost": abs(fee), "currency": "USDT"},
        "info": inf,
    }


async def fetch_futures_trades(exchange: Exchange, since_ms: int = None) -> list:
    """
    Закриті USDT-M позиції через GET /api/v5/account/positions-history.
    Не fetch_my_trades — це окремі філи/ордери, не рівень позиції.
    """
    import asyncio

    api_key = decrypt(exchange.encrypted_api_key)
    api_secret = decrypt(exchange.encrypted_api_secret)
    passphrase = decrypt(exchange.encrypted_passphrase) if exchange.encrypted_passphrase else ""
    client = _build_client(api_key, api_secret, passphrase, "swap")
    out: list = []
    since_eff = int(since_ms) if since_ms is not None else int((_time.time() - 90 * 86400) * 1000)
    try:
        await client.load_markets()
        after = None
        for _ in range(200):
            q = "instType=SWAP&limit=100"
            if after is not None:
                q += f"&after={after}"
            data = await _okx_signed_get("/api/v5/account/positions-history", q, api_key, api_secret, passphrase)
            if str(data.get("code")) != "0":
                logger.warning("[okx] positions-history code=%s msg=%s", data.get("code"), data.get("msg"))
                break
            rows = data.get("data") or []
            if not rows:
                break
            times = [int(r.get("uTime") or 0) for r in rows]
            min_ut = min(times) if times else 0
            for r in rows:
                if not isinstance(r, dict):
                    continue
                ut = int(r.get("uTime") or 0)
                if ut >= since_eff:
                    out.append(_okx_position_history_row_to_raw(r, client))
            if len(rows) < 100:
                break
            if min_ut < since_eff:
                break
            after = min_ut - 1
            await asyncio.sleep(0.12)
    except Exception as e:
        logger.warning("[okx] fetch_futures_trades: %s", e)
        return []
    finally:
        await client.close()
    return out


async def fetch_open_futures_positions(exchange: Exchange) -> list:
    """GET /api/v5/account/positions?instType=SWAP"""
    ak = decrypt(exchange.encrypted_api_key)
    ask = decrypt(exchange.encrypted_api_secret)
    pp = decrypt(exchange.encrypted_passphrase) if exchange.encrypted_passphrase else ""

    path = "/api/v5/account/positions"
    query = "instType=SWAP"

    try:
        data = await _okx_signed_get(path, query, ak, ask, pp)
        if str(data.get("code")) != "0":
            logger.warning("[okx] positions API code=%s msg=%s", data.get("code"), data.get("msg"))
            return []
        positions = data.get("data") or []
        logger.info("[okx] raw positions: %s", len(positions))
        result = []
        for p in positions:
            if abs(float(p.get("pos", 0) or 0)) < 1e-12:
                continue
            pos_side, contracts = _okx_side_and_contracts(p)

            inst = str(p.get("instId", ""))
            base = inst.replace("-USDT-SWAP", "").replace("-", "/")
            symbol = f"{base}/USDT:USDT"
            lev_raw = p.get("lever", 1) or 1
            try:
                leverage = int(float(str(lev_raw)))
            except (TypeError, ValueError):
                leverage = 1

            result.append({
                "symbol": symbol,
                "side": pos_side,
                "contracts": contracts,
                "entryPrice": float(p.get("avgPx", 0) or 0),
                "markPrice": float(p.get("markPx", 0) or 0),
                "liquidationPrice": float(p.get("liqPx", 0) or 0),
                "leverage": leverage,
                "unrealizedPnl": float(p.get("upl", 0) or 0),
                "initialMargin": float(p.get("imr", 0) or 0),
                "notional_usdt": abs(float(p.get("notionalUsd", 0) or 0)),
                "info": p,
                "_raw_symbol": symbol,
                "instId": inst,
            })
        logger.info("[okx] open positions: %s", len(result))
        return result
    except Exception as e:
        logger.error("[okx] positions error: %s", e)
        return []


def normalize_trade(raw: dict, user_id: int, trade_type: str = "spot") -> dict:
    side = raw.get("side", "").lower()
    fee = float(raw.get("fee", {}).get("cost", 0) or 0)
    info = raw.get("info", {}) or {}
    pnl = float(info.get("pnl", 0) or info.get("fillPnl", 0) or 0)
    mgn = str(info.get("mgnMode", "cross") or "cross").lower()
    margin_row = "ISOLATED" if mgn == "isolated" else "CROSS"
    return {
        "user_id": user_id,
        "exchange": "okx",
        "trade_id": f"okx_{raw.get('id', '')}_{trade_type}",
        "date": datetime.fromtimestamp(raw["timestamp"] / 1000) if raw.get("timestamp") else datetime.utcnow(),
        "pair": raw.get("symbol", "UNKNOWN"),
        "position_type": "LONG" if side == "buy" else "SHORT",
        "margin_type": "SPOT" if trade_type == "spot" else margin_row,
        "leverage": int(float(info.get("lever", 1) or 1)),
        "entry_price": float(raw.get("price", 0) or 0),
        "exit_price": float(raw.get("average", 0) or raw.get("price", 0) or 0),
        "amount": float(raw.get("amount", 0) or 0),
        "profit_loss": pnl,
        "fees": fee,
        "total_pnl": pnl - fee,
        "raw_data": str(raw)[:2000],
    }


async def get_current_price(symbol_raw: str, api_key: str, api_secret: str, passphrase: str) -> float:
    client = _build_client(api_key, api_secret, passphrase, "swap")
    try:
        ticker = await client.fetch_ticker(symbol_raw)
        return float(ticker.get("last", 0) or 0)
    except Exception:
        return 0.0
    finally:
        await client.close()


def _parse_fill_pnl(info: dict) -> float:
    """OKX fill: pnl / fillPnl — реалізований PnL по філлу."""
    for k in ("pnl", "fillPnl"):
        v = info.get(k)
        if v is not None and str(v).strip() != "":
            try:
                return float(v)
            except (TypeError, ValueError):
                pass
    return 0.0


async def get_real_pnl(symbol_raw: str, api_key: str, api_secret: str, passphrase: str) -> float | None:
    """
    Реалізований PnL закритої позиції:
    1) GET /api/v5/account/positions-history — realizedPnl (офіційна сума з fee + funding + …).
    2) Якщо порожньо — сума fillPnl/pnl по останніх філах з fetch_my_trades (без подвійного fee).
    """
    inst_id = symbol_to_okx_inst_id(symbol_raw)
    if not inst_id:
        return None

    path = "/api/v5/account/positions-history"
    query = f"instType=SWAP&instId={inst_id}&limit=20"
    data = await _okx_signed_get(path, query, api_key, api_secret, passphrase)
    if str(data.get("code")) == "0":
        rows = data.get("data") or []
        if rows:
            def _ut(r):
                try:
                    return int(r.get("uTime") or r.get("cTime") or 0)
                except Exception:
                    return 0

            rows_sorted = sorted(rows, key=_ut, reverse=True)
            latest = rows_sorted[0]
            for key in ("realizedPnl", "pnl"):
                rp = latest.get(key)
                if rp is not None and str(rp).strip() != "":
                    try:
                        v = float(rp)
                        logger.info("[okx] positions-history %s=%s instId=%s", key, v, inst_id)
                        return v
                    except (TypeError, ValueError):
                        continue

    # Fallback: філи за останні ~5 хв
    client = _build_client(api_key, api_secret, passphrase, "swap")
    since_ms = int((_time.time() - 300) * 1000)
    try:
        trades = await client.fetch_my_trades(symbol=symbol_raw, since=since_ms, limit=50)
        if not trades:
            return None
        total = 0.0
        for tr in trades:
            info = tr.get("info") or {}
            pnl = _parse_fill_pnl(info)
            if abs(pnl) < 1e-12:
                continue
            total += pnl
        if abs(total) < 1e-12:
            return None
        logger.info("[okx] get_real_pnl fallback fill sum=%s", total)
        return total
    except Exception as e:
        logger.warning("[okx] get_real_pnl fallback error: %s", e)
        return None
    finally:
        await client.close()


def normalize_open_position(pos: dict, user_id: int) -> dict:
    side = str(pos.get("side", "long")).upper()
    symbol = str(pos.get("symbol", "")).replace(":USDT", "")
    inf = pos.get("info") or {}
    mgn = str(inf.get("mgnMode", "") or "cross").lower()
    margin_ok = "ISOLATED" if mgn == "isolated" else "CROSS"
    inst_id = str(pos.get("instId") or inf.get("instId") or symbol_to_okx_inst_id(pos.get("_raw_symbol", symbol)))
    sym_plain = str(pos.get("symbol", "")).replace(":USDT", "")

    lev = pos.get("leverage", 1) or 1
    try:
        lev_i = int(float(lev))
    except (TypeError, ValueError):
        lev_i = 1

    hold = abs(float(
        pos.get("contracts")
        or inf.get("pos")
        or pos.get("contractSize")
        or 0
    ))
    if hold < 1e-12:
        try:
            hold = abs(float(inf.get("pos", 0) or 0))
        except (TypeError, ValueError):
            hold = 0.0

    return {
        "symbol": symbol,
        "positionType": 1 if side == "LONG" else 2,
        "leverage": lev_i,
        "openAvgPrice": float(pos.get("entryPrice", 0) or 0),
        "currentPrice": float(pos.get("markPrice", 0) or 0),
        "unrealised": float(pos.get("unrealizedPnl", 0) or 0),
        "realised": float(pos.get("realizedPnl", 0) or inf.get("realizedPnl", 0) or 0),
        "holdVol": hold,
        "liquidatePrice": float(pos.get("liquidationPrice", 0) or 0),
        "im": float(pos.get("initialMargin", 0) or 0),
        "positionId": f"okx_{sym_plain}_{side}",
        "_raw_symbol": pos.get("symbol", symbol),
        "instId": inst_id,
        "source": "okx",
        "margin_mode": margin_ok,
        "info": inf if isinstance(inf, dict) else {},
    }
