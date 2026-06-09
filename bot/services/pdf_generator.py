"""
PDF generator — Multi-Exchange Trading Report.
Кольорові мітки бірж, правильний PnL, розділення по біржах.
"""
from pathlib import Path
from datetime import datetime, timedelta
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import (
    SimpleDocTemplate, Table, TableStyle, Paragraph,
    Spacer, HRFlowable
)
from reportlab.lib.enums import TA_CENTER, TA_LEFT

from bot.models.schema import User, Trade
from bot.models.other_pnl_schema import OtherPnl
from bot.services.report_util import position_size_usdt, margin_label

# ── Кольори ───────────────────────────────────────────────────────────────────
CLR_DARK       = colors.HexColor("#1A1F2E")
CLR_BLUE       = colors.HexColor("#2E86AB")
CLR_GREEN      = colors.HexColor("#276221")
CLR_GREEN_BG   = colors.HexColor("#C6EFCE")
CLR_RED        = colors.HexColor("#9C0006")
CLR_RED_BG     = colors.HexColor("#FFC7CE")
CLR_GREY       = colors.HexColor("#F5F7FA")
CLR_WHITE      = colors.white
CLR_HEADER_FG  = colors.HexColor("#E8F4FD")

# Кольори бірж
EXCHANGE_COLORS = {
    'mexc':    colors.HexColor("#7B2FBE"),  # фіолетовий
    'binance': colors.HexColor("#F0B90B"),  # золотий
    'okx':     colors.HexColor("#1A8FE3"),  # синій
    'bingx':   colors.HexColor("#8B4513"),  # коричневий
    'gate':    colors.HexColor("#2ECC71"),  # зелений
}
EXCHANGE_LABELS = {
    'mexc': 'MEXC', 'binance': 'Binance',
    'okx': 'OKX', 'bingx': 'BingX', 'gate': 'Gate.io',
}
EXCHANGE_BG = {
    'mexc':    colors.HexColor("#F0E8FA"),
    'binance': colors.HexColor("#FFF8E7"),
    'okx':     colors.HexColor("#E8F4FD"),
    'bingx':   colors.HexColor("#F5EDE8"),
    'gate':    colors.HexColor("#E8FAF0"),
}


def _ex_color(name: str):
    return EXCHANGE_COLORS.get(name, colors.HexColor("#888888"))

def _ex_bg(name: str):
    return EXCHANGE_BG.get(name, colors.HexColor("#F5F5F5"))

def _ex_label(name: str) -> str:
    return EXCHANGE_LABELS.get(name, name.upper())


def _real_pnl(trade) -> float:
    """Бере правильний PnL — якщо total_pnl є і не нуль, бере його.
    Інакше дивиться profit_loss."""
    pnl = float(trade.total_pnl or 0)
    if pnl != 0:
        return pnl
    return float(trade.profit_loss or 0)


def generate_pdf(user: User, trades: list, other_pnl: list = None) -> str:
    path = Path(f"data/exports/user_{user.telegram_id}.pdf")
    path.parent.mkdir(parents=True, exist_ok=True)

    doc = SimpleDocTemplate(
        str(path),
        pagesize=landscape(A4),
        rightMargin=10*mm, leftMargin=10*mm,
        topMargin=15*mm, bottomMargin=15*mm,
    )

    styles = getSampleStyleSheet()
    story  = []

    title_style = ParagraphStyle(
        'Title', parent=styles['Title'],
        fontSize=18, textColor=CLR_DARK,
        spaceAfter=4, alignment=TA_CENTER
    )
    sub_style = ParagraphStyle(
        'Sub', parent=styles['Normal'],
        fontSize=10, textColor=colors.grey,
        spaceAfter=2, alignment=TA_CENTER
    )
    section_style = ParagraphStyle(
        'Section', parent=styles['Heading2'],
        fontSize=12, textColor=CLR_DARK, spaceAfter=4
    )

    # ── Назви підключених бірж ────────────────────────────────────────────────
    exchanges_in_report = sorted(set(t.exchange or 'mexc' for t in trades))
    ex_names = " + ".join(_ex_label(e) for e in exchanges_in_report)

    # ── Title ──────────────────────────────────────────────────────────────────
    story.append(Paragraph(f"Trading Report — {ex_names}", title_style))
    story.append(Paragraph(
        f"User: @{user.username or user.telegram_id} | "
        f"Generated: {datetime.utcnow().strftime('%d.%m.%Y %H:%M')} UTC",
        sub_style
    ))
    story.append(HRFlowable(width="100%", thickness=2, color=CLR_BLUE, spaceAfter=8))

    # ── Summary stats ──────────────────────────────────────────────────────────
    week_start   = datetime.utcnow() - timedelta(days=7)
    weekly       = [t for t in trades if t.date and t.date >= week_start]
    total_pnl    = sum(_real_pnl(t) for t in trades)
    weekly_pnl   = sum(_real_pnl(t) for t in weekly)
    wins         = sum(1 for t in trades if _real_pnl(t) > 0)
    losses       = sum(1 for t in trades if _real_pnl(t) < 0)
    win_rate     = wins / len(trades) * 100 if trades else 0
    other_total  = sum(float(r.amount) for r in other_pnl) if other_pnl else 0
    combined_pnl = total_pnl + other_total

    if other_pnl:
        sum_headers = ["Total Trades", "Wins", "Losses", "Win Rate", "Futures PNL", "Other PNL", "COMBINED PNL"]
        sum_vals    = [
            str(len(trades)), str(wins), str(losses),
            f"{win_rate:.1f}%",
            f"{total_pnl:+.4f} USDT",
            f"{other_total:+.4f} USDT",
            f"{combined_pnl:+.4f} USDT",
        ]
        col_w = [35*mm]*7
    else:
        sum_headers = ["Total Trades", "Wins", "Losses", "Win Rate", "Total PnL", "Weekly PnL"]
        sum_vals    = [
            str(len(trades)), str(wins), str(losses),
            f"{win_rate:.1f}%",
            f"{total_pnl:+.4f} USDT",
            f"{weekly_pnl:+.4f} USDT",
        ]
        col_w = [40*mm]*6

    summary_data  = [sum_headers, sum_vals]
    summary_table = Table(summary_data, colWidths=col_w)
    pnl_col_idx   = 6 if other_pnl else 4
    weekly_col    = 5 if other_pnl else 5

    style_cmds_sum = [
        ('BACKGROUND',  (0,0), (-1,0), CLR_DARK),
        ('TEXTCOLOR',   (0,0), (-1,0), CLR_HEADER_FG),
        ('FONTNAME',    (0,0), (-1,-1), 'Helvetica'),
        ('FONTNAME',    (0,0), (-1,0),  'Helvetica-Bold'),
        ('FONTSIZE',    (0,0), (-1,-1), 9),
        ('ALIGN',       (0,0), (-1,-1), 'CENTER'),
        ('VALIGN',      (0,0), (-1,-1), 'MIDDLE'),
        ('ROWHEIGHT',   (0,0), (-1,-1), 8*mm),
        ('GRID',        (0,0), (-1,-1), 0.5, colors.lightgrey),
        # Futures/Total PNL
        ('BACKGROUND', (4,1),(4,1), CLR_GREEN_BG if total_pnl >= 0 else CLR_RED_BG),
        ('TEXTCOLOR',  (4,1),(4,1), CLR_GREEN    if total_pnl >= 0 else CLR_RED),
        ('FONTNAME',   (4,1),(4,1), 'Helvetica-Bold'),
    ]
    if other_pnl:
        # Other PNL col
        style_cmds_sum += [
            ('BACKGROUND', (5,1),(5,1), CLR_GREEN_BG if other_total >= 0 else CLR_RED_BG),
            ('TEXTCOLOR',  (5,1),(5,1), CLR_GREEN    if other_total >= 0 else CLR_RED),
            ('FONTNAME',   (5,1),(5,1), 'Helvetica-Bold'),
            # Combined PNL col
            ('BACKGROUND', (6,1),(6,1), CLR_GREEN_BG if combined_pnl >= 0 else CLR_RED_BG),
            ('TEXTCOLOR',  (6,1),(6,1), CLR_GREEN    if combined_pnl >= 0 else CLR_RED),
            ('FONTNAME',   (6,1),(6,1), 'Helvetica-Bold'),
        ]
    else:
        style_cmds_sum += [
            ('BACKGROUND', (5,1),(5,1), CLR_GREEN_BG if weekly_pnl >= 0 else CLR_RED_BG),
            ('TEXTCOLOR',  (5,1),(5,1), CLR_GREEN    if weekly_pnl >= 0 else CLR_RED),
            ('FONTNAME',   (5,1),(5,1), 'Helvetica-Bold'),
        ]
    summary_table.setStyle(TableStyle(style_cmds_sum))
    story.append(summary_table)
    story.append(Spacer(1, 4*mm))

    # ── По біржах: мінісумаризація ─────────────────────────────────────────────
    if len(exchanges_in_report) > 1:
        story.append(Paragraph("Breakdown by Exchange", section_style))
        ex_summary = []
        ex_header  = ["Exchange", "Trades", "Wins", "Losses", "Win Rate", "Total PnL"]
        ex_summary.append(ex_header)
        for ex_name in exchanges_in_report:
            ex_trades = [t for t in trades if (t.exchange or 'mexc') == ex_name]
            ep        = sum(_real_pnl(t) for t in ex_trades)
            ew        = sum(1 for t in ex_trades if _real_pnl(t) > 0)
            el        = sum(1 for t in ex_trades if _real_pnl(t) < 0)
            ewr       = ew / len(ex_trades) * 100 if ex_trades else 0
            ex_summary.append([
                _ex_label(ex_name),
                str(len(ex_trades)), str(ew), str(el),
                f"{ewr:.1f}%",
                f"{ep:+.4f} USDT",
            ])
        ex_table = Table(ex_summary, colWidths=[35*mm, 25*mm, 20*mm, 20*mm, 25*mm, 35*mm])
        ex_style = [
            ('BACKGROUND',  (0,0), (-1,0), CLR_DARK),
            ('TEXTCOLOR',   (0,0), (-1,0), CLR_HEADER_FG),
            ('FONTNAME',    (0,0), (-1,-1), 'Helvetica'),
            ('FONTNAME',    (0,0), (-1,0),  'Helvetica-Bold'),
            ('FONTSIZE',    (0,0), (-1,-1), 9),
            ('ALIGN',       (0,0), (-1,-1), 'CENTER'),
            ('VALIGN',      (0,0), (-1,-1), 'MIDDLE'),
            ('ROWHEIGHT',   (0,0), (-1,-1), 7*mm),
            ('GRID',        (0,0), (-1,-1), 0.5, colors.lightgrey),
        ]
        for i, ex_name in enumerate(exchanges_in_report, 1):
            ex_trades = [t for t in trades if (t.exchange or 'mexc') == ex_name]
            ep = sum(_real_pnl(t) for t in ex_trades)
            ex_style += [
                ('BACKGROUND', (0,i), (0,i), _ex_bg(ex_name)),
                ('TEXTCOLOR',  (0,i), (0,i), _ex_color(ex_name)),
                ('FONTNAME',   (0,i), (0,i), 'Helvetica-Bold'),
                ('BACKGROUND', (5,i), (5,i), CLR_GREEN_BG if ep >= 0 else CLR_RED_BG),
                ('TEXTCOLOR',  (5,i), (5,i), CLR_GREEN if ep >= 0 else CLR_RED),
                ('FONTNAME',   (5,i), (5,i), 'Helvetica-Bold'),
            ]
        ex_table.setStyle(TableStyle(ex_style))
        story.append(ex_table)
        story.append(Spacer(1, 4*mm))

    # ── Trades table ───────────────────────────────────────────────────────────
    story.append(Paragraph(f"All Trades ({len(trades)})", section_style))

    headers    = ["Exchange", "Date", "Pair", "Type", "Margin",
                  "Lev.", "Entry", "Exit", "Pos USDT", "Total PnL"]
    col_widths = [25*mm, 28*mm, 22*mm, 15*mm, 18*mm,
                  12*mm, 25*mm, 25*mm, 18*mm, 25*mm]

    table_data = [headers]
    for trade in trades:
        pnl      = _real_pnl(trade)
        date_str = trade.date.strftime("%d.%m.%y %H:%M") if trade.date else "-"
        ex_name  = trade.exchange or 'mexc'
        row = [
            _ex_label(ex_name),
            date_str,
            str(trade.pair or "-"),
            str(trade.position_type or "-"),
            margin_label(trade),
            f"{trade.leverage or 1}x",
            f"{float(trade.entry_price or 0):.4f}",
            f"{float(trade.exit_price or 0):.4f}",
            f"{position_size_usdt(trade):.2f}",
            f"{pnl:+.4f}",
        ]
        table_data.append(row)

    trades_table = Table(table_data, colWidths=col_widths, repeatRows=1)

    style_cmds = [
        ('BACKGROUND',    (0,0), (-1,0), CLR_DARK),
        ('TEXTCOLOR',     (0,0), (-1,0), CLR_HEADER_FG),
        ('FONTNAME',      (0,0), (-1,-1), 'Helvetica'),
        ('FONTNAME',      (0,0), (-1,0),  'Helvetica-Bold'),
        ('FONTSIZE',      (0,0), (-1,-1), 7),
        ('ALIGN',         (0,0), (-1,-1), 'CENTER'),
        ('VALIGN',        (0,0), (-1,-1), 'MIDDLE'),
        ('ROWHEIGHT',     (0,0), (-1,-1), 6.5*mm),
        ('GRID',          (0,0), (-1,-1), 0.3, colors.lightgrey),
        ('TOPPADDING',    (0,0), (-1,-1), 2),
        ('BOTTOMPADDING', (0,0), (-1,-1), 2),
    ]

    for i, trade in enumerate(trades, 1):
        pnl     = _real_pnl(trade)
        ex_name = trade.exchange or 'mexc'
        bg      = CLR_GREY if i % 2 == 0 else CLR_WHITE

        # Колонка Exchange — колір біржі
        style_cmds += [
            ('BACKGROUND', (0,i), (0,i), _ex_bg(ex_name)),
            ('TEXTCOLOR',  (0,i), (0,i), _ex_color(ex_name)),
            ('FONTNAME',   (0,i), (0,i), 'Helvetica-Bold'),
        ]

        # Фон рядку
        style_cmds.append(('BACKGROUND', (1,i), (-2,i), bg))

        # Колір PnL
        if pnl > 0:
            style_cmds += [
                ('BACKGROUND', (-1,i), (-1,i), CLR_GREEN_BG),
                ('TEXTCOLOR',  (-1,i), (-1,i), CLR_GREEN),
                ('FONTNAME',   (-1,i), (-1,i), 'Helvetica-Bold'),
            ]
        elif pnl < 0:
            style_cmds += [
                ('BACKGROUND', (-1,i), (-1,i), CLR_RED_BG),
                ('TEXTCOLOR',  (-1,i), (-1,i), CLR_RED),
                ('FONTNAME',   (-1,i), (-1,i), 'Helvetica-Bold'),
            ]
        else:
            style_cmds.append(('BACKGROUND', (-1,i), (-1,i), bg))

        # Колір LONG/SHORT
        pos_type = str(trade.position_type or '')
        if pos_type == 'LONG':
            style_cmds += [
                ('TEXTCOLOR', (3,i), (3,i), CLR_GREEN),
                ('FONTNAME',  (3,i), (3,i), 'Helvetica-Bold'),
            ]
        elif pos_type == 'SHORT':
            style_cmds += [
                ('TEXTCOLOR', (3,i), (3,i), CLR_RED),
                ('FONTNAME',  (3,i), (3,i), 'Helvetica-Bold'),
            ]

    trades_table.setStyle(TableStyle(style_cmds))
    story.append(trades_table)

    # ── Other PNL section ─────────────────────────────────────────────────────
    if other_pnl:
        story.append(Spacer(1, 4*mm))
        story.append(Paragraph(f"Other PNL ({len(other_pnl)} records)", section_style))

        opnl_headers = ["Date", "Amount (USDT)", "Source", "Note"]
        opnl_data    = [opnl_headers]
        for rec in other_pnl:
            amt      = float(rec.amount)
            date_str = rec.created_at.strftime("%d.%m.%y %H:%M") if rec.created_at else "-"
            opnl_data.append([
                date_str,
                f"{amt:+.4f}",
                str(rec.source or "-"),
                str(rec.note or ""),
            ])
        # Total row
        opnl_data.append(["TOTAL", f"{other_total:+.4f}", "", ""])

        opnl_table = Table(opnl_data, colWidths=[28*mm, 30*mm, 50*mm, 60*mm], repeatRows=1)
        opnl_style = [
            ('BACKGROUND',  (0,0), (-1,0), CLR_DARK),
            ('TEXTCOLOR',   (0,0), (-1,0), CLR_HEADER_FG),
            ('FONTNAME',    (0,0), (-1,-1), 'Helvetica'),
            ('FONTNAME',    (0,0), (-1,0),  'Helvetica-Bold'),
            ('FONTSIZE',    (0,0), (-1,-1), 8),
            ('ALIGN',       (0,0), (-1,-1), 'CENTER'),
            ('ALIGN',       (2,1), (3,-1),  'LEFT'),
            ('VALIGN',      (0,0), (-1,-1), 'MIDDLE'),
            ('ROWHEIGHT',   (0,0), (-1,-1), 7*mm),
            ('GRID',        (0,0), (-1,-1), 0.3, colors.lightgrey),
            # Total row
            ('BACKGROUND',  (0,-1), (-1,-1), CLR_DARK),
            ('TEXTCOLOR',   (0,-1), (-1,-1), CLR_HEADER_FG),
            ('FONTNAME',    (0,-1), (-1,-1), 'Helvetica-Bold'),
        ]
        for i, rec in enumerate(other_pnl, 1):
            amt = float(rec.amount)
            bg  = CLR_GREY if i % 2 == 0 else CLR_WHITE
            opnl_style.append(('BACKGROUND', (0,i),(0,i), bg))
            if amt > 0:
                opnl_style += [
                    ('BACKGROUND', (1,i),(1,i), CLR_GREEN_BG),
                    ('TEXTCOLOR',  (1,i),(1,i), CLR_GREEN),
                    ('FONTNAME',   (1,i),(1,i), 'Helvetica-Bold'),
                ]
            elif amt < 0:
                opnl_style += [
                    ('BACKGROUND', (1,i),(1,i), CLR_RED_BG),
                    ('TEXTCOLOR',  (1,i),(1,i), CLR_RED),
                    ('FONTNAME',   (1,i),(1,i), 'Helvetica-Bold'),
                ]
        opnl_table.setStyle(TableStyle(opnl_style))
        story.append(opnl_table)

    # ── Footer ─────────────────────────────────────────────────────────────────
    story.append(Spacer(1, 6*mm))
    story.append(HRFlowable(width="100%", thickness=1, color=colors.lightgrey))
    footer_style = ParagraphStyle(
        'Footer', parent=styles['Normal'],
        fontSize=8, textColor=colors.grey, alignment=TA_CENTER
    )
    story.append(Paragraph(
        f"Multi-Exchange Trading Tracker | {datetime.utcnow().strftime('%d.%m.%Y %H:%M')} UTC",
        footer_style
    ))

    doc.build(story)
    return str(path)
