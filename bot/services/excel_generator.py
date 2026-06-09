from datetime import datetime, timedelta
from pathlib import Path
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

from bot.models.schema import User, Trade
from bot.models.other_pnl_schema import OtherPnl
from bot.services.report_util import position_size_usdt, margin_label

# ── Кольори ───────────────────────────────────────────────────────────────────
CLR_HEADER_BG = "1A1F2E"
CLR_HEADER_FG = "E8F4FD"
CLR_PROFIT_BG = "C6EFCE"
CLR_PROFIT_FG = "276221"
CLR_LOSS_BG   = "FFC7CE"
CLR_LOSS_FG   = "9C0006"
CLR_ROW_ALT   = "F2F7FF"
CLR_ACCENT    = "2E86AB"

# Кольори бірж
EXCHANGE_BG = {
    'mexc':    "F0E8FA",
    'binance': "FFF8E7",
    'okx':     "E8F4FD",
    'bingx':   "F5EDE8",
    'gate':    "E8FAF0",
}
EXCHANGE_FG = {
    'mexc':    "7B2FBE",
    'binance': "B8860B",
    'okx':     "1A6BAE",
    'bingx':   "6B3410",
    'gate':    "1E8449",
}
EXCHANGE_LABELS = {
    'mexc': 'MEXC', 'binance': 'Binance',
    'okx': 'OKX', 'bingx': 'BingX', 'gate': 'Gate.io',
}

HEADERS = [
    ("Exchange",        16),
    ("Date",            20),
    ("Pair",            15),
    ("Type",            11),
    ("Margin",          13),
    ("Leverage",        10),
    ("Entry",           16),
    ("Exit",            16),
    ("Position (USDT)", 15),
    ("Total PnL",       16),
]

thin = Side(style='thin', color="CCCCCC")
BORDER = Border(left=thin, right=thin, top=thin, bottom=thin)


def _real_pnl(trade) -> float:
    pnl = float(trade.total_pnl or 0)
    if pnl != 0:
        return pnl
    return float(trade.profit_loss or 0)


def _header_cell(ws, row, col, value):
    cell = ws.cell(row=row, column=col, value=value)
    cell.font      = Font(name="Calibri", bold=True, color=CLR_HEADER_FG, size=10)
    cell.fill      = PatternFill("solid", fgColor=CLR_HEADER_BG)
    cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    cell.border    = BORDER
    return cell


def _data_cell(ws, row, col, value, bold=False, fg=None, bg=None, align="center"):
    cell = ws.cell(row=row, column=col, value=value)
    cell.font      = Font(name="Calibri", bold=bold,
                          color=(fg or "000000"), size=9)
    if bg:
        cell.fill  = PatternFill("solid", fgColor=bg)
    cell.alignment = Alignment(horizontal=align, vertical="center")
    cell.border    = BORDER
    return cell


def generate_excel(user: User, trades: list, other_pnl: list = None) -> str:
    path = Path(f"data/exports/user_{user.telegram_id}.xlsx")
    path.parent.mkdir(parents=True, exist_ok=True)

    wb = openpyxl.Workbook()

    # ── Лист 1: Всі угоди ─────────────────────────────────────────────────────
    ws = wb.active
    ws.title = "All Trades"
    ws.freeze_panes = "A2"

    exchanges_in_report = sorted(set(t.exchange or 'mexc' for t in trades))
    ex_names = " + ".join(EXCHANGE_LABELS.get(e, e) for e in exchanges_in_report)

    # Заголовок
    ws.merge_cells("A1:J1")
    title_cell = ws["A1"]
    title_cell.value     = f"Trading Report — {ex_names}"
    title_cell.font      = Font(name="Calibri", bold=True, size=14, color=CLR_HEADER_FG)
    title_cell.fill      = PatternFill("solid", fgColor=CLR_HEADER_BG)
    title_cell.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 24

    # Хедери
    for col, (name, width) in enumerate(HEADERS, 1):
        _header_cell(ws, 2, col, name)
        ws.column_dimensions[get_column_letter(col)].width = width
    ws.row_dimensions[2].height = 18

    # Дані
    for r, trade in enumerate(trades, 3):
        pnl     = _real_pnl(trade)
        ex_name = trade.exchange or 'mexc'
        bg      = CLR_ROW_ALT if r % 2 == 0 else "FFFFFF"
        ex_bg   = EXCHANGE_BG.get(ex_name, "F5F5F5")
        ex_fg   = EXCHANGE_FG.get(ex_name, "333333")
        ex_lbl  = EXCHANGE_LABELS.get(ex_name, ex_name.upper())

        date_str = trade.date.strftime("%d.%m.%Y %H:%M") if trade.date else "-"
        ptype    = str(trade.position_type or "-")

        # Exchange
        _data_cell(ws, r, 1,  ex_lbl, bold=True, fg=ex_fg, bg=ex_bg)
        # Date
        _data_cell(ws, r, 2,  date_str, bg=bg, align="center")
        # Pair
        _data_cell(ws, r, 3,  str(trade.pair or "-"), bold=True, bg=bg)
        # Type (LONG/SHORT)
        type_fg = CLR_PROFIT_FG if ptype == "LONG" else (CLR_LOSS_FG if ptype == "SHORT" else "333333")
        type_bg = CLR_PROFIT_BG if ptype == "LONG" else (CLR_LOSS_BG if ptype == "SHORT" else bg)
        _data_cell(ws, r, 4,  ptype, bold=True, fg=type_fg, bg=type_bg)
        # Margin (CROSS / ISOLATED / SPOT)
        _data_cell(ws, r, 5,  margin_label(trade), bg=bg)
        # Leverage
        _data_cell(ws, r, 6,  f"{trade.leverage or 1}x", bg=bg)
        # Entry
        _data_cell(ws, r, 7,  round(float(trade.entry_price or 0), 5), bg=bg)
        # Exit
        _data_cell(ws, r, 8,  round(float(trade.exit_price or 0), 5), bg=bg)
        # Position USDT
        _data_cell(ws, r, 9,  round(position_size_usdt(trade), 2), bg=bg)
        # Total PnL
        pnl_bg = CLR_PROFIT_BG if pnl > 0 else (CLR_LOSS_BG if pnl < 0 else bg)
        pnl_fg = CLR_PROFIT_FG if pnl > 0 else (CLR_LOSS_FG if pnl < 0 else "333333")
        _data_cell(ws, r, 10, round(pnl, 4), bold=True, fg=pnl_fg, bg=pnl_bg)

        ws.row_dimensions[r].height = 16

    # ── Лист 2: Summary по біржах ──────────────────────────────────────────────
    ws2 = wb.create_sheet("Summary")
    ws2.column_dimensions["A"].width = 16
    for col_letter, w in zip("BCDEFG", [12, 10, 10, 12, 16, 16]):
        ws2.column_dimensions[col_letter].width = w

    ws2.merge_cells("A1:G1")
    c = ws2["A1"]
    c.value     = "Exchange Summary"
    c.font      = Font(name="Calibri", bold=True, size=13, color=CLR_HEADER_FG)
    c.fill      = PatternFill("solid", fgColor=CLR_HEADER_BG)
    c.alignment = Alignment(horizontal="center", vertical="center")
    ws2.row_dimensions[1].height = 22

    hdrs = ["Exchange", "Trades", "Wins", "Losses", "Win Rate", "Total PnL", "Weekly PnL"]
    for c_idx, h in enumerate(hdrs, 1):
        _header_cell(ws2, 2, c_idx, h)
    ws2.row_dimensions[2].height = 16

    week_start = datetime.utcnow() - timedelta(days=7)
    for r_idx, ex_name in enumerate(exchanges_in_report, 3):
        ex_trades  = [t for t in trades if (t.exchange or 'mexc') == ex_name]
        ex_weekly  = [t for t in ex_trades if t.date and t.date >= week_start]
        ep         = sum(_real_pnl(t) for t in ex_trades)
        ewp        = sum(_real_pnl(t) for t in ex_weekly)
        ew         = sum(1 for t in ex_trades if _real_pnl(t) > 0)
        el         = sum(1 for t in ex_trades if _real_pnl(t) < 0)
        ewr        = ew / len(ex_trades) * 100 if ex_trades else 0
        ex_bg_clr  = EXCHANGE_BG.get(ex_name, "F5F5F5")
        ex_fg_clr  = EXCHANGE_FG.get(ex_name, "333333")
        ex_lbl     = EXCHANGE_LABELS.get(ex_name, ex_name.upper())

        _data_cell(ws2, r_idx, 1, ex_lbl, bold=True, fg=ex_fg_clr, bg=ex_bg_clr)
        _data_cell(ws2, r_idx, 2, len(ex_trades))
        _data_cell(ws2, r_idx, 3, ew)
        _data_cell(ws2, r_idx, 4, el)
        _data_cell(ws2, r_idx, 5, f"{ewr:.1f}%")
        pnl_bg = CLR_PROFIT_BG if ep > 0 else (CLR_LOSS_BG if ep < 0 else "FFFFFF")
        pnl_fg = CLR_PROFIT_FG if ep > 0 else (CLR_LOSS_FG if ep < 0 else "333333")
        _data_cell(ws2, r_idx, 6, round(ep, 4), bold=True, fg=pnl_fg, bg=pnl_bg)
        wpnl_bg = CLR_PROFIT_BG if ewp > 0 else (CLR_LOSS_BG if ewp < 0 else "FFFFFF")
        wpnl_fg = CLR_PROFIT_FG if ewp > 0 else (CLR_LOSS_FG if ewp < 0 else "333333")
        _data_cell(ws2, r_idx, 7, round(ewp, 4), bold=True, fg=wpnl_fg, bg=wpnl_bg)
        ws2.row_dimensions[r_idx].height = 16

    # ── Лист 3: Weekly Summary ─────────────────────────────────────────────────
    ws3 = wb.create_sheet("Weekly")
    ws3.merge_cells("A1:F1")
    c = ws3["A1"]
    c.value     = "Weekly Summary (Last 7 days)"
    c.font      = Font(name="Calibri", bold=True, size=13, color=CLR_HEADER_FG)
    c.fill      = PatternFill("solid", fgColor=CLR_HEADER_BG)
    c.alignment = Alignment(horizontal="center", vertical="center")
    ws3.row_dimensions[1].height = 22

    weekly_trades = [t for t in trades if t.date and t.date >= week_start]
    total_pnl     = sum(_real_pnl(t) for t in trades)
    weekly_pnl_v  = sum(_real_pnl(t) for t in weekly_trades)
    wins          = sum(1 for t in trades if _real_pnl(t) > 0)
    losses        = sum(1 for t in trades if _real_pnl(t) < 0)
    win_rate      = wins / len(trades) * 100 if trades else 0

    ws3.column_dimensions["A"].width = 22
    ws3.column_dimensions["B"].width = 16
    stats_rows = [
        ("Total Trades",   len(trades)),
        ("Wins",           wins),
        ("Losses",         losses),
        ("Win Rate",       f"{win_rate:.1f}%"),
        ("Total PnL",      f"{total_pnl:+.4f} USDT"),
        ("Weekly PnL",     f"{weekly_pnl_v:+.4f} USDT"),
        ("Weekly Trades",  len(weekly_trades)),
    ]
    for r_idx, (label, val) in enumerate(stats_rows, 2):
        cell_l = ws3.cell(row=r_idx, column=1, value=label)
        cell_l.font      = Font(name="Calibri", bold=True, size=10)
        cell_l.alignment = Alignment(horizontal="left", vertical="center")
        cell_l.border    = BORDER
        cell_v = ws3.cell(row=r_idx, column=2, value=val)
        cell_v.font      = Font(name="Calibri", size=10)
        cell_v.alignment = Alignment(horizontal="center", vertical="center")
        cell_v.border    = BORDER
        ws3.row_dimensions[r_idx].height = 16

    # Мета
    ws3.cell(row=len(stats_rows)+3, column=1,
             value=f"Generated: {datetime.utcnow().strftime('%d.%m.%Y %H:%M')} UTC")\
        .font = Font(name="Calibri", italic=True, color="888888", size=8)

    # ── Лист 4: Other PNL ─────────────────────────────────────────────────────
    if other_pnl:
        ws4 = wb.create_sheet("Other PNL")
        ws4.column_dimensions["A"].width = 22
        ws4.column_dimensions["B"].width = 16
        ws4.column_dimensions["C"].width = 30
        ws4.column_dimensions["D"].width = 20

        ws4.merge_cells("A1:D1")
        c = ws4["A1"]
        c.value     = "Other PNL Records"
        c.font      = Font(name="Calibri", bold=True, size=13, color=CLR_HEADER_FG)
        c.fill      = PatternFill("solid", fgColor=CLR_HEADER_BG)
        c.alignment = Alignment(horizontal="center", vertical="center")
        ws4.row_dimensions[1].height = 22

        for col, (name, width) in enumerate([("Date",16),("Amount (USDT)",16),("Source",28),("Note",28)], 1):
            _header_cell(ws4, 2, col, name)
        ws4.row_dimensions[2].height = 16

        total_other = 0.0
        for r_idx, rec in enumerate(other_pnl, 3):
            amt = float(rec.amount)
            total_other += amt
            bg     = CLR_ROW_ALT if r_idx % 2 == 0 else "FFFFFF"
            pnl_bg = CLR_PROFIT_BG if amt > 0 else (CLR_LOSS_BG if amt < 0 else bg)
            pnl_fg = CLR_PROFIT_FG if amt > 0 else (CLR_LOSS_FG if amt < 0 else "333333")
            date_str = rec.created_at.strftime("%d.%m.%Y %H:%M") if rec.created_at else "-"
            _data_cell(ws4, r_idx, 1, date_str, bg=bg)
            _data_cell(ws4, r_idx, 2, round(amt, 4), bold=True, fg=pnl_fg, bg=pnl_bg)
            _data_cell(ws4, r_idx, 3, str(rec.source or "-"), bg=bg, align="left")
            _data_cell(ws4, r_idx, 4, str(rec.note or ""), bg=bg, align="left")
            ws4.row_dimensions[r_idx].height = 16

        # Підсумок
        total_row = len(other_pnl) + 4
        total_bg = CLR_PROFIT_BG if total_other > 0 else (CLR_LOSS_BG if total_other < 0 else "FFFFFF")
        total_fg = CLR_PROFIT_FG if total_other > 0 else (CLR_LOSS_FG if total_other < 0 else "333333")
        _data_cell(ws4, total_row, 1, "TOTAL", bold=True, bg=CLR_HEADER_BG, fg=CLR_HEADER_FG)
        _data_cell(ws4, total_row, 2, round(total_other, 4), bold=True, fg=total_fg, bg=total_bg)
        _data_cell(ws4, total_row, 3, "", bg="FFFFFF")
        _data_cell(ws4, total_row, 4, "", bg="FFFFFF")

    # ── Якщо є other_pnl — оновлюємо Weekly зведенням ─────────────────────────
    if other_pnl:
        total_other_all = sum(float(r.amount) for r in other_pnl)
        combined_pnl    = total_pnl + total_other_all
        # Дописуємо рядки в Weekly лист
        next_row = len(stats_rows) + 4
        for label, val in [
            ("Other PNL Records", len(other_pnl)),
            ("Other PNL Total",   f"{total_other_all:+.4f} USDT"),
            ("COMBINED PNL",      f"{combined_pnl:+.4f} USDT"),
        ]:
            cell_l = ws3.cell(row=next_row, column=1, value=label)
            cell_l.font      = Font(name="Calibri", bold=(label=="COMBINED PNL"), size=10)
            cell_l.alignment = Alignment(horizontal="left", vertical="center")
            cell_l.border    = BORDER
            cell_v = ws3.cell(row=next_row, column=2, value=val)
            pnl_num = None
            try:
                pnl_num = float(val.replace(" USDT", "").replace("+", ""))
            except (TypeError, ValueError):
                pnl_num = None
            if pnl_num is not None and label != "Other PNL Records":
                cell_v.fill = PatternFill("solid", fgColor=(CLR_PROFIT_BG if pnl_num >= 0 else CLR_LOSS_BG))
                cell_v.font = Font(name="Calibri", bold=(label=="COMBINED PNL"), size=10,
                                   color=(CLR_PROFIT_FG if pnl_num >= 0 else CLR_LOSS_FG))
            else:
                cell_v.font = Font(name="Calibri", bold=(label=="COMBINED PNL"), size=10)
            cell_v.alignment = Alignment(horizontal="center", vertical="center")
            cell_v.border    = BORDER
            ws3.row_dimensions[next_row].height = 16
            next_row += 1

    wb.save(str(path))
    return str(path)
