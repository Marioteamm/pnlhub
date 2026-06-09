"""
Синхронізація ф'ючерсів з усіх підключених бірж (окрема сесія БД на біржу, біржі паралельно).

Спот при /sync не тягнемо.

Джерела для журналу (ордери/філи не підміняють «закриття позиції» там, де API це дозволяє):

- **Binance** — `GET /fapi/v1/userTrades` (закриття з realizedPnl) + income REALIZED_PNL для символів і
  резервного рядка, якщо філи не зібрались; інкрементальний sync з нахльостом ~72 год, щоб не губити вікна.

- **Gate.io** — `fetch_positions_history` (закриття позиції / PnL закриття).

- **MEXC** — `history_positions` (`state == 3`), поле `realised` (закрита позиція).

- **BingX** — `fetch_position_history` по символах (закрита позиція), не allFillOrders/fillHistory.

- **OKX** — `GET /api/v5/account/positions-history` (`instType=SWAP`, закрита позиція), не `fetch_my_trades` по всіх парах.
"""
import asyncio
from datetime import datetime, timedelta
from sqlalchemy.orm import Session

from bot.models.database import SessionLocal
from bot.models.schema import User, Trade, Exchange
from bot.services.position_tracker import track_positions

# Дефолтна глибина, якщо виклик без явного періоду (зворотна сумісність)
SYNC_HISTORY_LOOKBACK_DAYS = 7

# Після інкрементального sync «від last_sync» без нахльосту губляться угоди, якщо один раз
# API повернув порожньо чи зірвався символ — вікно зсувається вперед і пропуск лишається назавжди.
SYNC_INCREMENTAL_OVERLAP = timedelta(hours=72)

# Дозволені періоди з UI (дні)
SYNC_LOOKBACK_CHOICES = (10, 20, 30)


def _sync_since_ms(user: User, *, lookback_days: int | None = None) -> int:
    """
    Початок вибірки угод (мс).

    Якщо передано lookback_days (10/20/30) — повна вікно «зараз мінус N днів»,
    last_sync не змішуємо (користувач явно обрав період).

    Інакше — не глибше SYNC_HISTORY_LOOKBACK_DAYS від «зараз»; якщо є last_sync,
    беремо max(last_sync − SYNC_INCREMENTAL_OVERLAP, floor), щоб кожен sync перекривав
    попередні ~3 доби (дублікати відсіюються по trade_id).
    """
    if lookback_days is not None:
        if lookback_days not in SYNC_LOOKBACK_CHOICES:
            lookback_days = SYNC_LOOKBACK_CHOICES[0]
        since_dt = datetime.utcnow() - timedelta(days=lookback_days)
        return int(since_dt.timestamp() * 1000)

    floor = datetime.utcnow() - timedelta(days=SYNC_HISTORY_LOOKBACK_DAYS)
    if user.last_sync:
        overlap_start = user.last_sync - SYNC_INCREMENTAL_OVERLAP
        since_dt = max(overlap_start, floor)
    else:
        since_dt = floor
    return int(since_dt.timestamp() * 1000)


async def _existing_trade_ids(db: Session, user_id: int, exchange: str) -> set[str]:
    """Унікальні trade_id з БД; yield_per + sleep(0), щоб не блокувати event loop."""
    out: set[str] = set()
    q = db.query(Trade.trade_id).filter(Trade.user_id == user_id, Trade.exchange == exchange)
    n = 0
    for row in q.yield_per(2500):
        n += 1
        if n % 2500 == 0:
            await asyncio.sleep(0)
        tid = row[0]
        if tid:
            out.add(tid)
    return out


async def _yield_every(n: int, i: int) -> None:
    if i > 0 and i % n == 0:
        await asyncio.sleep(0)


async def _sync_mexc(
    db: Session, user: User, exchange, app=None, *, lookback_days: int | None = None
) -> tuple[int, list]:
    """Ф'ючерси: імпорт закритих з history_positions + трекер позицій."""
    from bot.services.mexc_client import fetch_futures_history_trades

    new_count = 0
    errors: list = []
    since_ms = _sync_since_ms(user, lookback_days=lookback_days)
    try:
        hist = await fetch_futures_history_trades(exchange, since_ms)
        have = await _existing_trade_ids(db, user.id, "mexc")
        for i, tr in enumerate(hist):
            await _yield_every(1000, i)
            tid = tr["trade_id"]
            if tid in have:
                continue
            db.add(Trade(**tr))
            have.add(tid)
            new_count += 1
        db.commit()
    except Exception as e:
        errors.append(f"mexc history: {str(e)[:80]}")
    try:
        res = await track_positions(db, user, app, exchange, from_sync=True)
        new_count += res["closed"]
    except Exception as e:
        errors.append(f"mexc futures: {str(e)[:80]}")
    return new_count, errors


async def _sync_binance(db: Session, user: User, exchange, app=None, *, lookback_days: int | None = None) -> tuple[int, list]:
    """Ф'ючерси через income history; трекер позицій. Без споту."""
    from bot.services.binance_client import fetch_futures_closed_trades

    new_count = 0
    errors: list = []
    since_ms = _sync_since_ms(user, lookback_days=lookback_days)

    try:
        trades = await fetch_futures_closed_trades(exchange, since_ms)
        have = await _existing_trade_ids(db, user.id, "binance")
        for i, tr in enumerate(trades):
            await _yield_every(1000, i)
            tid = tr["trade_id"]
            if tid in have:
                continue
            db.add(Trade(**tr))
            have.add(tid)
            new_count += 1
        db.commit()
    except Exception as e:
        errors.append(f"binance futures: {str(e)[:80]}")

    try:
        res = await track_positions(db, user, app, exchange, from_sync=True)
        new_count += res["closed"]
    except Exception as e:
        errors.append(f"binance tracker: {str(e)[:80]}")

    return new_count, errors


async def _sync_generic(db: Session, user: User, exchange, app=None, *, lookback_days: int | None = None) -> tuple[int, list]:
    """OKX / BingX / Gate — лише ф'ючерси через ccxt."""
    name = exchange.name
    if name == "okx":
        from bot.services.okx_client import fetch_futures_trades, normalize_trade
    elif name == "bingx":
        from bot.services.bingx_client import fetch_futures_trades, normalize_trade
    elif name == "gate":
        from bot.services.gate_client import fetch_futures_trades, normalize_trade
    else:
        return 0, [f"Unknown exchange: {name}"]

    new_count = 0
    errors: list = []
    since_ms = _sync_since_ms(user, lookback_days=lookback_days)

    try:
        trades = await fetch_futures_trades(exchange, since_ms)
        have = await _existing_trade_ids(db, user.id, name)
        for i, raw in enumerate(trades):
            await _yield_every(1000, i)
            if not raw.get("id"):
                info = raw.get("info") if isinstance(raw.get("info"), dict) else {}
                alt = info.get("tradeId") or info.get("id")
                if alt:
                    raw = {**raw, "id": str(alt)}
                else:
                    continue
            normalized = normalize_trade(raw, user.id, "futures")
            tid = normalized["trade_id"]
            if tid in have:
                continue
            db.add(Trade(**normalized))
            have.add(tid)
            new_count += 1
        db.commit()
    except Exception as e:
        errors.append(f"{name} futures: {str(e)[:80]}")

    try:
        res = await track_positions(db, user, app, exchange, from_sync=True)
        new_count += res["closed"]
    except Exception as e:
        errors.append(f"{name} tracker: {str(e)[:80]}")

    return new_count, errors


async def _sync_one_exchange(
    user_id: int, exchange_name: str, app, *, lookback_days: int | None = None
) -> tuple[str, int, list]:
    """Окрема сесія БД — біржі паралельно не блокують одна одну."""
    db = SessionLocal()
    try:
        user = db.query(User).filter_by(id=user_id).first()
        if not user:
            return exchange_name, 0, ["user not found"]
        ex_row = db.query(Exchange).filter_by(user_id=user_id, name=exchange_name).first()
        if not ex_row:
            return exchange_name, 0, [f"{exchange_name}: not found"]

        if exchange_name == "mexc":
            n, errs = await _sync_mexc(db, user, ex_row, app, lookback_days=lookback_days)
        elif exchange_name == "binance":
            n, errs = await _sync_binance(db, user, ex_row, app, lookback_days=lookback_days)
        else:
            n, errs = await _sync_generic(db, user, ex_row, app, lookback_days=lookback_days)
        return exchange_name, n, errs
    except Exception as e:
        return exchange_name, 0, [f"{exchange_name}: {str(e)[:80]}"]
    finally:
        db.close()


async def sync_user_trades(db: Session, user: User, app=None, *, lookback_days: int | None = None) -> dict:
    if not user.is_connected:
        return {"new": 0, "total": 0, "errors": [], "by_exchange": {}}

    names = [ex.name for ex in user.connected_exchanges]
    if not names:
        return {"new": 0, "total": 0, "errors": [], "by_exchange": {}}

    results = await asyncio.gather(
        *[_sync_one_exchange(user.id, n, app, lookback_days=lookback_days) for n in names],
        return_exceptions=True,
    )

    new_count = 0
    all_errors: list = []
    by_exchange: dict = {}

    for r in results:
        if isinstance(r, Exception):
            all_errors.append(str(r)[:80])
            continue
        name, n, errs = r
        by_exchange[name] = n
        new_count += n
        all_errors += errs

    u = db.query(User).filter_by(id=user.id).first()
    if u:
        u.last_sync = datetime.utcnow()
        db.commit()

    total = db.query(Trade).filter_by(user_id=user.id).count()
    return {"new": new_count, "total": total, "errors": all_errors, "by_exchange": by_exchange}


def get_user_trades(db: Session, user_id: int, limit: int = None, exchange: str = None) -> list:
    query = db.query(Trade).filter_by(user_id=user_id)
    if exchange:
        query = query.filter_by(exchange=exchange)
    query = query.order_by(Trade.date.desc())
    if limit:
        query = query.limit(limit)
    return query.all()


def get_weekly_stats(db: Session, user_id: int) -> dict:
    week_start = datetime.utcnow() - timedelta(days=7)
    trades = (
        db.query(Trade)
        .filter(Trade.user_id == user_id, Trade.date >= week_start)
        .all()
    )
    if not trades:
        return {
            "total_trades": 0,
            "total_pnl": 0.0,
            "winning_trades": 0,
            "losing_trades": 0,
            "win_rate": 0.0,
            "best_trade": None,
            "worst_trade": None,
        }

    total_pnl = sum(float(t.total_pnl or 0) for t in trades)
    winning = [t for t in trades if float(t.total_pnl or 0) > 0]
    losing = [t for t in trades if float(t.total_pnl or 0) < 0]

    return {
        "total_trades": len(trades),
        "total_pnl": total_pnl,
        "winning_trades": len(winning),
        "losing_trades": len(losing),
        "win_rate": len(winning) / len(trades) * 100 if trades else 0,
        "best_trade": max(trades, key=lambda t: float(t.total_pnl or 0)),
        "worst_trade": min(trades, key=lambda t: float(t.total_pnl or 0)),
    }
