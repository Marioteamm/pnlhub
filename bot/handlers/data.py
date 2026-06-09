import asyncio
import contextlib
import logging
import re
import time as time_module

from telegram import Update, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.ext import ContextTypes

logger = logging.getLogger(__name__)

SYNC_WAIT_SEC = 600.0
POSITIONS_WAIT_SEC = 90.0

from bot.models.database import SessionLocal
from bot.models.schema import User
from bot.services.trade_sync import sync_user_trades, get_user_trades, get_weekly_stats
from bot.services.position_tracker import get_active_positions_text
from bot.services.excel_generator import generate_excel
from bot.models.other_pnl_schema import OtherPnl
from bot.services.pdf_generator import generate_pdf
from bot.i18n import t
from bot.telegram_reply import reply_text, reply_text_msg, reply_photo
from bot.errors import log_handler_error, friendly_message

EXCHANGE_EMOJI = {
    'mexc': '🟣', 'binance': '🟡', 'okx': '🔵', 'bingx': '🟤', 'gate': '🟢',
}
DEV_FOOTER = "\n\n_👨\u200d💻 DEV: @DeepLish_"

EXCHANGE_LABEL = {
    'mexc': 'MEXC', 'binance': 'Binance', 'okx': 'OKX', 'bingx': 'BingX', 'gate': 'Gate.io',
}

def ex_badge(name: str) -> str:
    return f"{EXCHANGE_EMOJI.get(name,'📌')} {EXCHANGE_LABEL.get(name, name)}"

def ex_icon(name: str) -> str:
    return EXCHANGE_EMOJI.get(name, '📌')


def _get_user(db, telegram_id: int) -> User | None:
    return db.query(User).filter_by(telegram_id=telegram_id).first()


async def _sync_heartbeat(msg, lang: str, period_days: int | None = None) -> None:
    """Показує скільки секунд іде синхронізація — щоб не здавалось «зависло»."""
    t0 = time_module.monotonic()
    while True:
        await asyncio.sleep(12)
        elapsed = int(time_module.monotonic() - t0)
        try:
            head = (
                t("sync_started_with_period", lang, days=period_days)
                if period_days is not None
                else t("sync_started", lang)
            )
            await msg.edit_text(
                head + f"\n_⏳ {elapsed}s_",
                parse_mode="Markdown",
            )
        except Exception:
            pass


# Короткі callback_data (sp10/sp20/sp30) — однозначно, без replace()/int() помилок
_SYNC_CB_TO_DAYS = {"sp10": 10, "sp20": 20, "sp30": 30}


def _sync_period_keyboard(lang: str) -> InlineKeyboardMarkup:
    d10 = {"uk": "10 днів", "en": "10 days", "ru": "10 дн."}.get(lang, "10 days")
    d20 = {"uk": "20 днів", "en": "20 days", "ru": "20 дн."}.get(lang, "20 days")
    d30 = {"uk": "30 днів", "en": "30 days", "ru": "30 дн."}.get(lang, "30 days")
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton(f"📅 {d10}", callback_data="sp10")],
            [InlineKeyboardButton(f"📅 {d20}", callback_data="sp20")],
            [InlineKeyboardButton(f"📅 {d30}", callback_data="sp30")],
        ]
    )


async def _execute_sync(
    db,
    user: User,
    lang: str,
    lookback_days: int,
    msg,
    telegram_id_log: int,
) -> None:
    """Запускає синхронізацію після вибору періоду; редагує `msg`."""
    hb = asyncio.create_task(_sync_heartbeat(msg, lang, lookback_days))
    try:
        result = await asyncio.wait_for(
            sync_user_trades(db, user, lookback_days=lookback_days),
            timeout=SYNC_WAIT_SEC,
        )
    except asyncio.TimeoutError:
        logger.warning("sync timeout uid=%s after %ss", telegram_id_log, SYNC_WAIT_SEC)
        await msg.edit_text(t("sync_timeout", lang) + DEV_FOOTER, parse_mode="Markdown")
        return
    except Exception as e:
        log_handler_error(logger, f"sync uid={telegram_id_log}", e)
        await msg.edit_text(t("sync_failed", lang) + DEV_FOOTER, parse_mode="Markdown")
        return
    finally:
        hb.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await hb

    by_ex_lines = ""
    if result.get("by_exchange"):
        lines = []
        for name, count in result["by_exchange"].items():
            lines.append(f"  {ex_badge(name)}: *+{count}*")
        if lines:
            by_ex_lines = "\n" + t("sync_by_exchange", lang) + "\n".join(lines)

    errors_text = ""
    if result["errors"]:
        errors_text = "\n\n⚠️ " + "\n".join(f"• {e}" for e in result["errors"])

    try:
        active_text = await asyncio.wait_for(
            get_active_positions_text(user, lang),
            timeout=POSITIONS_WAIT_SEC,
        )
    except asyncio.TimeoutError:
        logger.warning("get_active_positions_text timeout uid=%s", telegram_id_log)
        active_text = t("sync_positions_skipped", lang)

    await msg.edit_text(
        t(
            "sync_done",
            lang,
            new=result["new"],
            total=result["total"],
            days=lookback_days,
        )
        + by_ex_lines
        + errors_text
        + "\n\n━━━━━━━━━━━━━━━\n"
        + active_text
        + DEV_FOOTER,
        parse_mode="Markdown",
    )


# ── /sync ─────────────────────────────────────────────────────────────────────
async def sync_command(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Показує вибір періоду; сама синхронізація — після натискання кнопки."""
    tg_user = update.effective_user
    db = SessionLocal()
    try:
        user = _get_user(db, tg_user.id)
        lang = user.lang if user else "en"
        if not user or not user.is_connected:
            await reply_text(update, t("not_connected", lang))
            return

        await reply_text(
            update,
            t("sync_pick_prompt", lang),
            reply_markup=_sync_period_keyboard(lang),
        )
    finally:
        db.close()


async def sync_period_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not query or not query.data:
        return
    raw = (query.data or "").strip()
    # Старі кнопки в чаті могли мати syncdo_* — підтримуємо для зворотної сумісності
    if raw.startswith("syncdo_"):
        m = re.match(r"^syncdo_(10|20|30)$", raw)
        days = int(m.group(1)) if m else None
    else:
        days = _SYNC_CB_TO_DAYS.get(raw)
    if days not in (10, 20, 30):
        logger.warning("sync_period_callback ignored unknown data=%r", raw)
        await query.answer()
        return

    tg_user = update.effective_user
    db = SessionLocal()
    try:
        user = _get_user(db, tg_user.id)
        lang = user.lang if user else "en"
        if not user or not user.is_connected:
            await query.answer(text=t("not_connected", lang)[:64], show_alert=True)
            return

        ack = t("sync_period_ack", lang, days=days)[:64]
        await query.answer(text=ack)
        try:
            await query.edit_message_text(
                t("sync_started_with_period", lang, days=days) + DEV_FOOTER,
                parse_mode="Markdown",
            )
        except Exception:
            pass

        msg = query.message
        try:
            await _execute_sync(db, user, lang, days, msg, tg_user.id)
        except Exception as e:
            log_handler_error(logger, f"sync_period_callback uid={getattr(tg_user, 'id', None)}", e)
            try:
                await msg.edit_text(t("sync_failed", lang) + DEV_FOOTER, parse_mode="Markdown")
            except Exception:
                pass
    finally:
        db.close()


# ── /positions ────────────────────────────────────────────────────────────────
async def positions_command(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    tg_user = update.effective_user
    db = SessionLocal()
    try:
        user = _get_user(db, tg_user.id)
        lang = user.lang if user else "en"
        if not user or not user.is_connected:
            await reply_text(update, t("not_connected", lang))
            return
        msg  = await reply_text_msg(update, "🔄...")
        text = await get_active_positions_text(user, lang)
        await msg.edit_text(text + DEV_FOOTER, parse_mode="Markdown")
    finally:
        db.close()


# ── /table ─────────────────────────────────────────────────────────────────────
def _table_exchange_keyboard(connected_exchanges: list) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton("📊 Всі біржі", callback_data="table_all")]]
    row = []
    for ex in connected_exchanges:
        badge = f"{EXCHANGE_EMOJI.get(ex.name,'📌')} {EXCHANGE_LABEL.get(ex.name, ex.name)}"
        row.append(InlineKeyboardButton(badge, callback_data=f"table_{ex.name}"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    return InlineKeyboardMarkup(rows)


async def table_command(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    tg_user = update.effective_user
    db = SessionLocal()
    try:
        user = _get_user(db, tg_user.id)
        lang = user.lang if user else "en"
        if not user or not user.is_connected:
            await reply_text(update, t("not_connected", lang))
            return

        connected = user.connected_exchanges
        if len(connected) > 1:
            msg_obj = update.message or update.callback_query.message
            choose_text = {
                "uk": "📊 *Оберіть біржу для таблиці:*",
                "en": "📊 *Choose exchange for table:*",
                "ru": "📊 *Выберите биржу для таблицы:*",
            }.get(lang, "📊 *Choose exchange:*")
            await msg_obj.reply_text(
                choose_text, parse_mode="Markdown",
                reply_markup=_table_exchange_keyboard(connected)
            )
        else:
            await _show_trades_table(update, db, user, lang, exchange=None)
    finally:
        db.close()


async def table_filter_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    exchange_filter = query.data.replace("table_", "")
    if exchange_filter == "all":
        exchange_filter = None

    db = SessionLocal()
    try:
        user = _get_user(db, update.effective_user.id)
        lang = user.lang if user else "en"
        await _show_trades_table(update, db, user, lang, exchange=exchange_filter)
    finally:
        db.close()


async def _show_trades_table(update, db, user, lang: str, exchange: str = None):
    trades = get_user_trades(db, user.id, limit=10, exchange=exchange)
    if not trades:
        await reply_text(update, t("no_trades", lang))
        return

    # Заголовок з назвою біржі
    if exchange:
        title = f"📊 *{ex_badge(exchange)} — Last 10 trades:*\n"
    else:
        title = "📊 *All exchanges — Last 10 trades:*\n"

    lines = [title]
    for i, tr in enumerate(trades, 1):
        pnl       = float(tr.total_pnl or 0)
        pnl_emoji = "✅" if pnl > 0 else "❌" if pnl < 0 else "➖"
        badge     = ex_icon(tr.exchange)   # іконка біржі
        date_str  = tr.date.strftime("%d.%m %H:%M") if tr.date else "—"
        lines.append(
            f"{i}. {pnl_emoji} {badge} *{tr.pair}* | {tr.position_type or '—'} | {date_str}\n"
            f"   {tr.leverage}x | `{pnl:+.4f}` USDT\n"
        )
    lines.append(t("table_footer", lang))
    lines.append(DEV_FOOTER)
    await reply_text(update, "\n".join(lines))


# ── /download ──────────────────────────────────────────────────────────────────
def _download_keyboard(connected_exchanges: list) -> InlineKeyboardMarkup:
    """Кнопки: вибір біржі потім формат."""
    rows = []
    # Рядок: All + формат
    rows.append([
        InlineKeyboardButton("📊 Всі — Excel", callback_data="dl_all_excel"),
        InlineKeyboardButton("📄 Всі — PDF",   callback_data="dl_all_pdf"),
    ])
    # Рядки для кожної підключеної біржі
    for ex in connected_exchanges:
        icon  = EXCHANGE_EMOJI.get(ex.name, '📌')
        label = EXCHANGE_LABEL.get(ex.name, ex.name)
        rows.append([
            InlineKeyboardButton(f"📊 {icon}{label} Excel", callback_data=f"dl_{ex.name}_excel"),
            InlineKeyboardButton(f"📄 {icon}{label} PDF",   callback_data=f"dl_{ex.name}_pdf"),
        ])
    return InlineKeyboardMarkup(rows)


async def download_command(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    tg_user = update.effective_user
    db = SessionLocal()
    try:
        user   = _get_user(db, tg_user.id)
        lang   = user.lang if user else "en"
        if not user or not user.is_connected:
            await reply_text(update, t("not_connected", lang))
            return

        trades = get_user_trades(db, user.id)
        if not trades:
            await reply_text(update, t("no_trades_download", lang))
            return

        connected = user.connected_exchanges
        msg_obj = update.message or update.callback_query.message
        await msg_obj.reply_text(
            t("download_choose", lang, count=len(trades)),
            parse_mode="Markdown",
            reply_markup=_download_keyboard(connected)
        )
    finally:
        db.close()


async def download_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Обробляє dl_{exchange}_{format} callbacks."""
    query = update.callback_query
    await query.answer()

    # Парсимо: dl_all_excel / dl_mexc_excel / dl_binance_pdf ...
    parts        = query.data.split("_")   # ['dl', 'all'/'mexc', 'excel'/'pdf']
    fmt          = parts[-1]               # excel або pdf
    exchange_key = "_".join(parts[1:-1])   # all / mexc / binance / ...
    exchange_filter = None if exchange_key == "all" else exchange_key

    db = SessionLocal()
    try:
        user   = _get_user(db, update.effective_user.id)
        lang   = user.lang if user else "en"
        trades = get_user_trades(db, user.id, exchange=exchange_filter)

        # Отримуємо Other PNL тільки для "all"
        o_pnl = db.query(OtherPnl).filter_by(user_id=user.id).order_by(OtherPnl.created_at.desc()).all() \
                if not exchange_filter else []

        # Блокуємо тільки якщо НЕМАЄ ні угод, ні other_pnl
        if not trades and not o_pnl:
            await query.message.reply_text(t("no_trades_download", lang))
            return

        ex_title = f"{ex_badge(exchange_filter)} " if exchange_filter else "All exchanges "
        count    = len(trades)

        if fmt == "excel":
            msg = await query.message.reply_text(
                f"⏳ Generating Excel — {ex_title}({count} trades)..."
            )
            file_path = generate_excel(user, trades, other_pnl=o_pnl)
            fname     = f"trades_{exchange_key}_{update.effective_user.id}.xlsx"
            caption   = t("excel_caption", lang, count=count)
            with open(file_path, 'rb') as f:
                await query.message.reply_document(
                    document=f, filename=fname,
                    caption=f"📊 *{ex_title}*\n{caption}", parse_mode="Markdown"
                )
        else:
            msg = await query.message.reply_text(
                f"⏳ Generating PDF — {ex_title}({count} trades)..."
            )
            file_path = generate_pdf(user, trades, other_pnl=o_pnl)
            fname     = f"trades_{exchange_key}_{update.effective_user.id}.pdf"
            caption   = t("pdf_caption", lang, count=count)
            with open(file_path, 'rb') as f:
                await query.message.reply_document(
                    document=f, filename=fname,
                    caption=f"📄 *{ex_title}*\n{caption}", parse_mode="Markdown"
                )

        await msg.delete()

    except Exception as e:
        log_handler_error(logger, "download_callback", e)
        await query.message.reply_text(friendly_message(lang, "error_download"))
    finally:
        db.close()


# ── /summary ──────────────────────────────────────────────────────────────────
async def summary_command(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    tg_user = update.effective_user
    db = SessionLocal()
    try:
        user  = _get_user(db, tg_user.id)
        lang  = user.lang if user else "en"
        if not user or not user.is_connected:
            await reply_text(update, t("not_connected", lang))
            return

        stats = get_weekly_stats(db, user.id)
        if stats['total_trades'] == 0:
            await reply_text(update, t("no_weekly_trades", lang))
            return

        pnl   = stats['total_pnl']
        emoji = "🟢" if pnl > 0 else "🔴" if pnl < 0 else "⚪"
        best  = stats['best_trade']
        worst = stats['worst_trade']

        await reply_text(update,
            t("summary_text", lang,
              emoji=emoji, pnl=pnl,
              total=stats['total_trades'],
              wins=stats['winning_trades'],
              losses=stats['losing_trades'],
              win_rate=stats['win_rate'],
              best_pair=f"{ex_icon(best.exchange)} {best.pair}" if best else "—",
              best_pnl=float(best.total_pnl) if best else 0,
              worst_pair=f"{ex_icon(worst.exchange)} {worst.pair}" if worst else "—",
              worst_pnl=float(worst.total_pnl) if worst else 0)
            + DEV_FOOTER
        )
    finally:
        db.close()


# ── /stats ────────────────────────────────────────────────────────────────────
async def stats_command(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    tg_user = update.effective_user
    db = SessionLocal()
    try:
        user = _get_user(db, tg_user.id)
        lang = user.lang if user else "en"
        if not user or not user.is_connected:
            await reply_text(update, t("not_connected", lang))
            return

        trades = get_user_trades(db, user.id)
        if not trades:
            await reply_text(update, t("no_trades", lang))
            return

        msg = await reply_text_msg(update, "📊 Generating chart...")

        from bot.services.chart_generator import generate_stats_chart
        img_bytes = generate_stats_chart(trades, period_days=30)

        stats = get_weekly_stats(db, user.id)
        pnl   = stats['total_pnl']
        emoji = "🟢" if pnl > 0 else "🔴" if pnl < 0 else "⚪"

        # Розбивка по біржах
        from bot.models.schema import Trade
        from sqlalchemy import func
        ex_counts = db.query(Trade.exchange, func.count(Trade.id)).filter(
            Trade.user_id == user.id
        ).group_by(Trade.exchange).all()
        ex_lines = " | ".join(
            f"{EXCHANGE_EMOJI.get(ex,'📌')}{EXCHANGE_LABEL.get(ex,ex)}: {cnt}"
            for ex, cnt in ex_counts
        )

        caption = (
            f"📊 *Trading Stats — Last 30 days*\n\n"
            f"{emoji} PnL: `{pnl:+.4f}` USDT\n"
            f"🎯 Win rate: `{stats['win_rate']:.1f}%`\n"
            f"📈 Trades: {stats['total_trades']} "
            f"(✅{stats['winning_trades']} / ❌{stats['losing_trades']})\n\n"
            f"📡 {ex_lines}"
        )

        await reply_photo(update, img_bytes, caption=caption)
        if msg:
            await msg.delete()

    except Exception as e:
        log_handler_error(logger, "stats_command", e)
        await reply_text(update, friendly_message(lang, "error_stats"))
    finally:
        db.close()
