"""
Генератор графіків статистики для Telegram.
Генерує PNG зображення з темною темою.
"""
import io
import math
from datetime import datetime, timedelta
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.gridspec import GridSpec
import matplotlib.patheffects as pe

# ── Кольори (темна тема) ──────────────────────────────────────────────────────
BG_DARK    = "#0D1117"
BG_CARD    = "#161B22"
BG_CARD2   = "#1C2128"
CLR_GREEN  = "#3FB950"
CLR_RED    = "#F85149"
CLR_BLUE   = "#58A6FF"
CLR_YELLOW = "#E3B341"
CLR_PURPLE = "#BC8CFF"
CLR_TEXT   = "#E6EDF3"
CLR_MUTED  = "#8B949E"
CLR_GRID   = "#21262D"

EXCHANGE_COLORS = {
    'mexc':    '#9B59B6',
    'binance': '#F0B90B',
    'okx':     '#1A8FE3',
    'bingx':   '#8B4513',
    'gate':    '#2ECC71',
    'unknown': '#8B949E',
}

EXCHANGE_LABELS = {
    'mexc': 'MEXC', 'binance': 'Binance',
    'okx': 'OKX', 'bingx': 'BingX', 'gate': 'Gate.io',
}


def _setup_ax(ax, title: str = ""):
    ax.set_facecolor(BG_CARD)
    ax.tick_params(colors=CLR_MUTED, labelsize=8)
    ax.spines['bottom'].set_color(CLR_GRID)
    ax.spines['left'].set_color(CLR_GRID)
    ax.spines['top'].set_visible(False)
    ax.spines['right'].set_visible(False)
    ax.grid(True, color=CLR_GRID, linewidth=0.5, alpha=0.7)
    ax.yaxis.label.set_color(CLR_MUTED)
    ax.xaxis.label.set_color(CLR_MUTED)
    if title:
        ax.set_title(title, color=CLR_TEXT, fontsize=10, fontweight='bold', pad=8)


def generate_stats_chart(trades: list, period_days: int = 30) -> bytes:
    """
    Генерує зображення зі статистикою:
    - Графік PnL по днях
    - Winrate gauge
    - Розподіл по біржах (pie)
    - Топ-5 пар
    Повертає PNG bytes.
    """
    since = datetime.utcnow() - timedelta(days=period_days)
    filtered = [t for t in trades if t.date and t.date >= since]

    # Підготовка даних
    total     = len(filtered)
    wins      = sum(1 for t in filtered if float(t.total_pnl or 0) > 0)
    losses    = sum(1 for t in filtered if float(t.total_pnl or 0) < 0)
    total_pnl = sum(float(t.total_pnl or 0) for t in filtered)
    win_rate  = wins / total * 100 if total > 0 else 0

    # PnL по днях
    day_pnl: dict[str, float] = {}
    for tr in filtered:
        day = tr.date.strftime("%d")
        day_pnl[day] = day_pnl.get(day, 0) + float(tr.total_pnl or 0)

    days_sorted = sorted(day_pnl.keys())
    pnl_values  = [day_pnl[d] for d in days_sorted]
    days_int    = [int(d) for d in days_sorted]

    # Кумулятивний PnL
    cumulative = []
    running = 0
    for v in pnl_values:
        running += v
        cumulative.append(running)

    # По біржах
    ex_pnl: dict[str, float] = {}
    for tr in filtered:
        ex = tr.exchange or 'unknown'
        ex_pnl[ex] = ex_pnl.get(ex, 0) + float(tr.total_pnl or 0)

    # Топ-5 пар
    pair_pnl: dict[str, float] = {}
    for tr in filtered:
        pair_pnl[tr.pair] = pair_pnl.get(tr.pair, 0) + float(tr.total_pnl or 0)
    top_pairs = sorted(pair_pnl.items(), key=lambda x: x[1], reverse=True)[:5]

    # ── Малюємо ───────────────────────────────────────────────────────────────
    fig = plt.figure(figsize=(12, 8), facecolor=BG_DARK)
    fig.patch.set_facecolor(BG_DARK)

    # Заголовок
    month_name = datetime.utcnow().strftime("%B %Y")
    fig.text(0.5, 0.97, f"Trading Statistics — {month_name}",
             ha='center', va='top', color=CLR_TEXT, fontsize=16, fontweight='bold')

    gs = GridSpec(2, 3, figure=fig, hspace=0.45, wspace=0.35,
                  left=0.06, right=0.97, top=0.90, bottom=0.08)

    # ── 1. Графік кумулятивного PnL (широкий) ─────────────────────────────────
    ax1 = fig.add_subplot(gs[0, :2])
    _setup_ax(ax1, "Cumulative PnL")

    if cumulative:
        colors_line = [CLR_GREEN if v >= 0 else CLR_RED for v in cumulative]
        # Заливка під кривою
        ax1.fill_between(days_int, cumulative, 0,
                         where=[v >= 0 for v in cumulative],
                         color=CLR_GREEN, alpha=0.15)
        ax1.fill_between(days_int, cumulative, 0,
                         where=[v < 0 for v in cumulative],
                         color=CLR_RED, alpha=0.15)
        ax1.plot(days_int, cumulative, color=CLR_BLUE, linewidth=2, zorder=3)
        ax1.scatter(days_int, cumulative, c=colors_line, s=40, zorder=4)
        ax1.axhline(0, color=CLR_MUTED, linewidth=0.8, linestyle='--', alpha=0.5)

        # Підпис фінального PnL
        final_color = CLR_GREEN if total_pnl >= 0 else CLR_RED
        ax1.annotate(f"{total_pnl:+.2f}$",
                     xy=(days_int[-1], cumulative[-1]),
                     xytext=(8, 0), textcoords='offset points',
                     color=final_color, fontsize=9, fontweight='bold')
    else:
        ax1.text(0.5, 0.5, 'No data', transform=ax1.transAxes,
                 ha='center', va='center', color=CLR_MUTED)

    ax1.set_xlabel("Day", fontsize=8)
    ax1.set_ylabel("USDT", fontsize=8)

    # ── 2. Winrate gauge (кругова) ────────────────────────────────────────────
    ax2 = fig.add_subplot(gs[0, 2])
    ax2.set_facecolor(BG_CARD)
    ax2.set_aspect('equal')
    ax2.axis('off')
    ax2.set_title("Win Rate", color=CLR_TEXT, fontsize=10, fontweight='bold', pad=8)

    # Фонове кільце
    theta   = [i * math.pi / 180 for i in range(0, 181)]
    r_outer, r_inner = 1.0, 0.65
    xs_out  = [r_outer * math.cos(t) for t in theta]
    ys_out  = [r_outer * math.sin(t) for t in theta]
    xs_in   = [r_inner * math.cos(t) for t in reversed(theta)]
    ys_in   = [r_inner * math.sin(t) for t in reversed(theta)]
    ax2.fill(xs_out + xs_in, ys_out + ys_in, color=BG_CARD2, zorder=1)

    # Заповнене кільце (winrate)
    angle   = win_rate / 100 * 180
    theta_f = [i * math.pi / 180 for i in range(0, int(angle) + 1)]
    if theta_f:
        xs_f = [r_outer * math.cos(t) for t in theta_f]
        ys_f = [r_outer * math.sin(t) for t in theta_f]
        xs_fi = [r_inner * math.cos(t) for t in reversed(theta_f)]
        ys_fi = [r_inner * math.sin(t) for t in reversed(theta_f)]
        clr = CLR_GREEN if win_rate >= 50 else CLR_RED
        ax2.fill(xs_f + xs_fi, ys_f + ys_fi, color=clr, alpha=0.85, zorder=2)

    clr_wr = CLR_GREEN if win_rate >= 50 else CLR_RED
    ax2.text(0, 0.2, f"{win_rate:.1f}%",
             ha='center', va='center', color=clr_wr,
             fontsize=22, fontweight='bold', zorder=5)
    ax2.text(0, -0.1, f"{wins}W / {losses}L",
             ha='center', va='center', color=CLR_MUTED, fontsize=9, zorder=5)
    ax2.text(0, -0.35, f"Total: {total}",
             ha='center', va='center', color=CLR_TEXT, fontsize=9, zorder=5)
    ax2.set_xlim(-1.2, 1.2)
    ax2.set_ylim(-0.5, 1.15)

    # ── 3. PnL по днях (бар-чарт) ────────────────────────────────────────────
    ax3 = fig.add_subplot(gs[1, :2])
    _setup_ax(ax3, "Daily PnL")

    if pnl_values:
        bar_colors = [CLR_GREEN if v >= 0 else CLR_RED for v in pnl_values]
        bars = ax3.bar(days_int, pnl_values, color=bar_colors, alpha=0.8, width=0.7)
        ax3.axhline(0, color=CLR_MUTED, linewidth=0.8, alpha=0.5)
        # Підписи значень на великих барах
        for bar, val in zip(bars, pnl_values):
            if abs(val) > max(abs(v) for v in pnl_values) * 0.1:
                ax3.text(bar.get_x() + bar.get_width() / 2,
                         val + (0.001 if val >= 0 else -0.001),
                         f"{val:+.3f}", ha='center',
                         va='bottom' if val >= 0 else 'top',
                         color=CLR_TEXT, fontsize=7)
    else:
        ax3.text(0.5, 0.5, 'No data', transform=ax3.transAxes,
                 ha='center', va='center', color=CLR_MUTED)

    ax3.set_xlabel("Day", fontsize=8)
    ax3.set_ylabel("USDT", fontsize=8)

    # ── 4. Топ-5 пар або розподіл по біржах ──────────────────────────────────
    ax4 = fig.add_subplot(gs[1, 2])
    ax4.set_facecolor(BG_CARD)
    ax4.axis('off')
    ax4.set_title("Top Pairs", color=CLR_TEXT, fontsize=10, fontweight='bold', pad=8)

    if top_pairs:
        max_abs = max(abs(v) for _, v in top_pairs) or 1
        y_pos = list(range(len(top_pairs)))
        for i, (pair, val) in enumerate(top_pairs):
            clr    = CLR_GREEN if val >= 0 else CLR_RED
            width  = abs(val) / max_abs * 0.8
            # Фон бару
            ax4.barh(i, 0.85, color=BG_CARD2, height=0.6, left=0.05)
            # Бар PnL
            ax4.barh(i, width, color=clr, height=0.6, left=0.05, alpha=0.8)
            # Назва пари
            short = pair.replace('/USDT', '').replace(':USDT', '')
            ax4.text(0.02, i, short, va='center', ha='left',
                     color=CLR_TEXT, fontsize=8, fontweight='bold')
            # Значення
            ax4.text(0.92, i, f"{val:+.3f}$", va='center', ha='right',
                     color=clr, fontsize=8)
        ax4.set_xlim(0, 1)
        ax4.set_ylim(-0.5, len(top_pairs) - 0.5)
        ax4.invert_yaxis()
    else:
        ax4.text(0.5, 0.5, 'No data', transform=ax4.transAxes,
                 ha='center', va='center', color=CLR_MUTED)

    # ── Footer ────────────────────────────────────────────────────────────────
    fig.text(0.5, 0.01,
             f"Generated {datetime.utcnow().strftime('%d.%m.%Y %H:%M')} UTC | MEXC Trading Tracker",
             ha='center', color=CLR_MUTED, fontsize=7)

    # ── Зберігаємо в bytes ────────────────────────────────────────────────────
    buf = io.BytesIO()
    plt.savefig(buf, format='png', dpi=150, bbox_inches='tight',
                facecolor=BG_DARK, edgecolor='none')
    plt.close(fig)
    buf.seek(0)
    return buf.read()
