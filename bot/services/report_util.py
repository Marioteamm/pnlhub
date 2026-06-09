"""Спільні поля для Excel/PDF: розмір позиції в USDT."""
import json


def position_size_usdt(trade) -> float:
    """
    Для ф'ючерсів: пріоритет size_usdt у raw_data (Gate), інакше entry * amount.
    Для споту: quote volume = price * qty.
    """
    try:
        raw = trade.raw_data
        if raw:
            d = json.loads(raw) if isinstance(raw, str) else raw
            if isinstance(d, dict):
                su = d.get('size_usdt')
                if su is not None:
                    return abs(float(su))
    except Exception:
        pass
    e = float(trade.entry_price or 0)
    a = float(trade.amount or 0)
    if not e or not a:
        return 0.0
    mt = str(trade.margin_type or '').upper()
    if mt == 'SPOT':
        return abs(e * a)
    return abs(e * a)


def margin_label(trade) -> str:
    m = str(trade.margin_type or '-').upper()
    if m in ('CROSS', 'ISOLATED'):
        return m
    if m == 'SPOT':
        return 'SPOT'
    return m or '-'
