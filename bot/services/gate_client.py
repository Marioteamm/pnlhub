"""
Gate.io API client via ccxt.
"""
import asyncio
import ccxt.async_support as ccxt
from datetime import datetime
from bot.security.crypto import decrypt
from bot.models.schema import Exchange
def _build_client(api_key: str, api_secret: str, market_type: str = "spot"):
    return ccxt.gateio({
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


async def fetch_futures_trades(exchange: Exchange, since_ms: int = None) -> list:
    """
    Історія закритих USDT-M через GET …/position_close (fetch_positions_history),
    а не my_trades по сотнях пар — інакше багато реальних закриттів не потрапляло в БД.

    Плече: position_close **не містить** leverage (модель PositionClose у Gate API).
    Для кожного унікального contract додатково GET …/get_leverage/{contract}.
    """
    api_key = decrypt(exchange.encrypted_api_key)
    api_secret = decrypt(exchange.encrypted_api_secret)
    client = _build_client(api_key, api_secret, "swap")
    pending: list[dict] = []
    try:
        await client.load_markets()
        offset = 0
        page = 500
        while True:
            params = {"offset": offset}
            hist = await client.fetch_positions_history(None, since_ms, page, params)
            if not hist:
                break
            for p in hist:
                info = p.get("info") or {}
                ts = p.get("lastUpdateTimestamp")
                if ts is None and info.get("time") is not None:
                    ts = int(float(info["time"]) * 1000)
                if since_ms and ts is not None and ts < since_ms:
                    continue
                contract = str(info.get("contract") or "")
                tsec = int(info.get("time") or 0)
                side = str(info.get("side") or "").lower()
                oid = f"gate_pc_{contract}_{tsec}_{side}"
                pnl_fee = float(info.get("pnl_fee") or 0)
                pnl_raw = float(info.get("pnl") or info.get("pnl_pnl") or 0)
                sym = p.get("symbol") or ""
                pending.append(
                    {
                        "oid": oid,
                        "p": p,
                        "info": info,
                        "ts": ts,
                        "tsec": tsec,
                        "side": side,
                        "pnl_fee": pnl_fee,
                        "pnl_raw": pnl_raw,
                        "sym": sym,
                        "contract": contract,
                    }
                )
            if len(hist) < page:
                break
            offset += len(hist)
            if offset > 20000:
                break

        contracts = sorted({x["contract"] for x in pending if x.get("contract")})
        lev_map = await _gate_fetch_get_leverage_map(client, contracts)

        out: list = []
        for row in pending:
            info = row["info"]
            p = row["p"]
            contract = row["contract"]
            pnl_raw = row["pnl_raw"]
            merged_info = {**info, "close_pnl": pnl_raw}
            for k in (
                "leverage",
                "cross_leverage_limit",
                "leverage_max",
                "notional",
                "initialMargin",
                "marginMode",
            ):
                v = p.get(k)
                if v is not None and merged_info.get(k) in (None, "", "0", 0):
                    merged_info[k] = v
            merged_info = _gate_merge_leverage_into_info(merged_info, lev_map.get(contract))

            out.append(
                {
                    "id": row["oid"],
                    "timestamp": row["ts"] or (row["tsec"] * 1000),
                    "symbol": row["sym"],
                    "side": "buy" if row["side"] == "long" else "sell",
                    "price": float(info.get("long_price") or info.get("short_price") or 0),
                    "amount": abs(float(info.get("accum_size") or 0)),
                    "fee": {"cost": abs(row["pnl_fee"]), "currency": "USDT"},
                    "average": float(info.get("short_price") or info.get("long_price") or 0),
                    "info": merged_info,
                }
            )
    except Exception:
        return []
    finally:
        await client.close()
    return out


# Поля з GET /futures/{settle}/get_leverage/{contract} (у position_close їх немає — див. Gate API PositionClose).
_GATE_LEV_MERGE_KEYS = frozenset(
    {
        "leverage",
        "cross_leverage_limit",
        "leverage_max",
        "margin",
        "value",
        "entry_price",
        "mark_price",
        "mode",
        "risk_limit",
        "maintenance_rate",
        "initial_margin",
        "isolated_margin",
    }
)


async def _gate_fetch_get_leverage_map(client, contracts: list[str]) -> dict[str, dict]:
    """
    GET /api/v4/futures/usdt/get_leverage/{contract} — поточне плече/крос-ліміт для контракту
    (навіть якщо позиція закрита; інакше position_close не містить leverage).
    """
    if not contracts:
        return {}
    sem = asyncio.Semaphore(10)

    async def _one(c: str) -> tuple[str, dict]:
        async with sem:
            try:
                r = await client.private_futures_get_settle_get_leverage_contract(
                    {"settle": "usdt", "contract": c}
                )
                if isinstance(r, dict) and r:
                    return c, r
            except Exception:
                pass
            return c, {}

    pairs = await asyncio.gather(*[_one(c) for c in contracts])
    return {c: d for c, d in pairs if d}


def _gate_merge_leverage_into_info(info: dict, lev_row: dict | None) -> dict:
    if not lev_row:
        return info
    extra = {k: lev_row[k] for k in _GATE_LEV_MERGE_KEYS if k in lev_row and lev_row[k] is not None}
    if not extra:
        return info
    return {**info, **extra}


def _gate_effective_leverage(pos: dict) -> int:
    """
    У cross mode Gate повертає leverage='0', реальне плече — cross_leverage_limit.
    Див. ccxt gate.parse_position (leverage == '0' -> cross).
    Якщо полів немає в сирому info — оцінка notional/initialMargin (як у parse_position).
    """
    lev = float(pos.get("leverage", 0) or 0)
    if lev > 0:
        return max(1, int(lev))
    cross = float(pos.get("cross_leverage_limit", 0) or 0)
    if cross > 0:
        return max(1, int(cross))
    lmax = float(pos.get("leverage_max", 0) or 0)
    if lmax > 0:
        return max(1, int(lmax))
    try:
        n = abs(float(pos.get("notional", 0) or 0))
        im = abs(
            float(
                pos.get("initialMargin")
                or pos.get("margin")
                or pos.get("collateral")
                or 0
            )
        )
        if n > 1e-8 and im > 1e-8:
            est = int(round(n / im))
            if 1 <= est <= 125:
                return est
    except (TypeError, ValueError, ZeroDivisionError):
        pass
    return 1


def _gate_margin_usdt(pos: dict, leverage: int) -> float:
    """Ізольована маржа з поля margin; для cross часто 0 — тоді value / leverage."""
    m = float(pos.get("margin", 0) or 0)
    if m > 1e-8:
        return m
    im = float(pos.get("initial_margin", 0) or 0)
    if im > 1e-8:
        return im
    value = abs(float(pos.get("value", 0) or 0))
    if value > 0 and leverage > 0:
        return value / leverage
    return 0.0


async def fetch_open_futures_positions(exchange: Exchange) -> list:
    """
    Gate.io futures positions через прямий REST API.
    ccxt fetch_positions() без символу повертає [] — потрібен settle параметр.
    """
    import logging, aiohttp, hmac, hashlib, time as _t
    log = logging.getLogger(__name__)

    api_key    = decrypt(exchange.encrypted_api_key)
    api_secret = decrypt(exchange.encrypted_api_secret)

    BASE = "https://api.gateio.ws"
    # Gate.io підписує: METHOD\nURL_PATH\nQUERY_STRING\nBODY_HASH\nTIMESTAMP
    def _sign_gate(method: str, path: str, query: str = "") -> dict:
        ts       = str(int(_t.time()))
        body_hash = hashlib.sha512(b"").hexdigest()
        msg      = f"{method}\n{path}\n{query}\n{body_hash}\n{ts}"
        sig      = hmac.new(api_secret.encode(), msg.encode(), hashlib.sha512).hexdigest()
        return {
            "KEY":       api_key,
            "Timestamp": ts,
            "SIGN":      sig,
            "Content-Type": "application/json",
        }

    result = []
    for settle in ("usdt",):  # btc settle не використовується
        path  = f"/api/v4/futures/{settle}/positions"
        query = "hold=true"
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=8)) as s:
                async with s.get(
                    f"{BASE}{path}?{query}",
                    headers=_sign_gate("GET", path, query)
                ) as r:
                    data = await r.json()
                    log.info(f"[gate] {settle} positions raw count: {len(data) if isinstance(data, list) else data}")
                    if not isinstance(data, list):
                        continue
                    for pos in data:
                        size = abs(float(pos.get('size', 0) or 0))
                        log.info(f"[gate] pos {pos.get('contract')} size={size}")
                        if size > 0:
                            # Нормалізуємо в ccxt-подібний формат
                            contract = pos.get('contract', '')
                            base     = contract.replace('_USDT', '').replace('_BTC', '')
                            symbol   = f"{base}/USDT:{settle.upper()}" if settle == 'usdt' else f"{base}/BTC:BTC"
                            entry    = float(pos.get('entry_price', 0) or 0)
                            mark     = float(pos.get('mark_price', 0) or entry)
                            liq      = float(pos.get('liq_price', 0) or 0)
                            lev      = _gate_effective_leverage(pos)
                            side     = 'long' if float(pos.get('size', 0)) > 0 else 'short'
                            margin   = _gate_margin_usdt(pos, lev)
                            upnl     = float(pos.get('unrealised_pnl', 0) or 0)
                            rpnl     = float(pos.get('realised_pnl', 0) or 0)
                            result.append({
                                'symbol':         symbol,
                                'side':           side,
                                'contracts':      size,
                                'entryPrice':     entry,
                                'markPrice':      mark,
                                'liquidationPrice': liq,
                                'leverage':       lev,
                                'unrealizedPnl':  upnl,
                                'realizedPnl':    rpnl,
                                'initialMargin':  margin,
                                'notional_usdt':  abs(float(pos.get('value', 0) or 0)),
                                'info':           pos,
                                '_contract':      contract,
                                '_raw_symbol':    symbol,
                            })
        except Exception as e:
            log.error(f"[gate] {settle} positions error: {e}")

    log.info(f"[gate] total open positions: {len(result)}")
    return result


def normalize_trade(raw: dict, user_id: int, trade_type: str = "spot") -> dict:
    side = raw.get('side', '').lower()
    fee  = float(raw.get('fee', {}).get('cost', 0) or 0)
    info = raw.get('info', {})
    pnl = float(
        info.get("close_pnl", 0)
        or info.get("pnl", 0)
        or info.get("pnl_pnl", 0)
        or 0
    )
    return {
        'user_id':       user_id,
        'exchange':      'gate',
        'trade_id':      f"gate_{raw.get('id', '')}_{trade_type}",
        'date':          datetime.fromtimestamp(raw['timestamp'] / 1000) if raw.get('timestamp') else datetime.utcnow(),
        'pair':          raw.get('symbol', 'UNKNOWN'),
        'position_type': 'LONG' if side == 'buy' else 'SHORT',
        'margin_type':   'SPOT' if trade_type == 'spot' else str(info.get('marginType', 'cross')).upper(),
        'leverage':      (
            _gate_effective_leverage(info)
            if trade_type != 'spot'
            else max(1, int(float(info.get('leverage', 1) or 1)))
        ),
        'entry_price':   float(raw.get('price', 0) or 0),
        'exit_price':    float(raw.get('average', 0) or raw.get('price', 0) or 0),
        'amount':        float(raw.get('amount', 0) or 0),
        'profit_loss':   pnl,
        'fees':          fee,
        'total_pnl':     pnl - fee,
        'raw_data':      str(raw)[:2000],
    }


async def get_current_price(symbol_raw: str, api_key: str, api_secret: str) -> float:
    """Свіжа ціна з Gate.io."""
    client = _build_client(api_key, api_secret, "future")
    try:
        ticker = await client.fetch_ticker(symbol_raw)
        return float(ticker.get('last', 0) or 0)
    except Exception:
        return 0.0
    finally:
        await client.close()


async def get_real_pnl(contract: str, api_key: str, api_secret: str) -> float | None:
    """
    Чистий реалізований PnL закриття, як у додатку Gate: PnL = pnl_pnl + fee + funding.
    Джерело: GET /futures/usdt/position_close — поле `pnl` (повний net).
    """
    import logging, aiohttp, hashlib, hmac, time as _t
    log = logging.getLogger(__name__)

    BASE   = "https://api.gateio.ws"
    settle = "usdt"

    if '/' in contract:
        contract = contract.replace('/USDT:USDT', '_USDT').replace('/USDT', '_USDT').replace('/', '_')
    contract = contract.replace(':USDT', '').replace(':BTC', '').strip()

    def _sign(method, p, q=""):
        ts        = str(int(_t.time()))
        body_hash = hashlib.sha512(b"").hexdigest()
        msg       = f"{method}\n{p}\n{q}\n{body_hash}\n{ts}"
        sig       = hmac.new(api_secret.encode(), msg.encode(), hashlib.sha512).hexdigest()
        return {"KEY": api_key, "Timestamp": ts, "SIGN": sig, "Content-Type": "application/json"}

    since_ts = int(_t.time()) - 900

    path_pc = f"/api/v4/futures/{settle}/position_close"
    query_pc = f"contract={contract}&limit=30"
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as s:
            async with s.get(f"{BASE}{path_pc}?{query_pc}", headers=_sign("GET", path_pc, query_pc)) as r:
                rows = await r.json()
        if isinstance(rows, list) and rows:
            for row in sorted(rows, key=lambda x: int(x.get("time", 0) or 0), reverse=True):
                t = int(row.get("time", 0) or 0)
                if t < since_ts:
                    continue
                raw = row.get("pnl")
                if raw is None or raw == "":
                    continue
                net = float(raw)
                log.info(f"[gate] position_close net_pnl={net} contract={contract} time={t}")
                return net
    except Exception as e:
        log.warning(f"[gate] position_close error: {e}")

    # Fallback: my_trades — інколи є поле pnl (net) або close_pnl + fee
    path2 = f"/api/v4/futures/{settle}/my_trades"
    query2 = f"contract={contract}&limit=20"
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as s:
            async with s.get(f"{BASE}{path2}?{query2}", headers=_sign("GET", path2, query2)) as r:
                trades = await r.json()
        if not isinstance(trades, list) or not trades:
            return None
        for tr in sorted(trades, key=lambda x: int(x.get("create_time", 0) or 0), reverse=True):
            ct = int(tr.get("create_time", 0) or 0)
            if ct < since_ts:
                break
            net_pnl = tr.get("pnl")
            if net_pnl is not None and str(net_pnl) != "":
                v = float(net_pnl)
                log.info(f"[gate] my_trades pnl(net)={v}")
                return v
            close_pnl = float(tr.get("close_pnl", 0) or 0)
            if close_pnl != 0:
                fee = float(tr.get("fee", 0) or 0)
                v = close_pnl + fee
                log.info(f"[gate] my_trades close_pnl+fee={v}")
                return v
    except Exception as e:
        log.warning(f"[gate] get_real_pnl my_trades error: {e}")

    return None


def normalize_open_position(pos: dict, user_id: int) -> dict:
    side     = str(pos.get('side', 'long')).upper()
    symbol   = str(pos.get('symbol', '')).replace(':USDT', '').replace(':BTC', '')
    info     = pos.get('info', {}) or {}
    if not isinstance(info, dict):
        info = {}
    hold_vol = abs(float(
        info.get('size') or pos.get('contracts') or 0
    ))
    lev = int(pos.get('leverage', 1) or 1)
    if lev <= 1:
        lev = _gate_effective_leverage(info)
    im = float(pos.get('initialMargin', 0) or info.get('margin', 0) or 0)
    if im < 1e-8:
        im = _gate_margin_usdt(info, lev)
    nu = abs(float(pos.get('notional_usdt', 0) or info.get('value', 0) or 0))
    lv_s = str(info.get("leverage", "1")).strip()
    mt = "CROSS" if lv_s in ("0", "0.0", "") else "ISOLATED"
    return {
        'symbol':         symbol,
        'positionType':   1 if side == 'LONG' else 2,
        'leverage':       lev,
        'openAvgPrice':   float(pos.get('entryPrice', 0) or info.get('entry_price', 0) or 0),
        'currentPrice':   float(pos.get('markPrice', 0) or info.get('mark_price', 0) or 0),
        'unrealised':     float(pos.get('unrealizedPnl', 0) or info.get('unrealised_pnl', 0) or 0),
        'realised':       float(pos.get('realizedPnl', 0) or info.get('realised_pnl', 0) or 0),
        'holdVol':        hold_vol,
        'liquidatePrice': float(pos.get('liquidationPrice', 0) or info.get('liq_price', 0) or 0),
        'im':             im,
        'notional_usdt':  nu,
        'margin_mode':    mt,
        'positionId':     f"gate_{symbol}_{side}",
        '_raw_symbol':    pos.get('_raw_symbol', pos.get('symbol', symbol)),
        '_contract':      info.get('contract', pos.get('_contract', symbol)),
        'source':         'gate',
        'info':           info,
    }


def enrich_gate_closed_trade(normalized: dict, pos_data: dict) -> None:
    """Плече, маржа cross/isolated, розмір у USDT для Gate."""
    import json as _json

    info = pos_data.get('info') or {}
    if not isinstance(info, dict):
        info = {}
    lev = int(pos_data.get('leverage', 1) or normalized.get('leverage', 1) or 1)
    if lev <= 1:
        lev = _gate_effective_leverage(info)
    normalized['leverage'] = lev
    lv_s = str(info.get("leverage", "1")).strip()
    normalized['margin_type'] = 'CROSS' if lv_s in ("0", "0.0", "") else 'ISOLATED'
    nu = float(pos_data.get('notional_usdt', 0) or abs(float(info.get('value', 0) or 0)))
    if nu > 0:
        normalized['amount'] = nu
    try:
        rd = _json.loads(normalized.get('raw_data') or '{}')
    except Exception:
        rd = {}
    if not isinstance(rd, dict):
        rd = {}
    rd['size_usdt'] = nu
    rd['margin_mode'] = normalized.get('margin_type')
    normalized['raw_data'] = _json.dumps(rd, default=str)
