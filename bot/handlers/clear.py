"""
/clear — видалення угод з БД через Telegram.
"""
from telegram import Update, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.ext import ContextTypes

from bot.models.database import SessionLocal
from bot.models.schema import User, Trade
from bot.i18n import t

EXCHANGE_EMOJI = {
    'mexc': '🟣', 'binance': '🟡', 'okx': '🔵', 'bingx': '🟤', 'gate': '🟢',
}
EXCHANGE_LABEL = {
    'mexc': 'MEXC', 'binance': 'Binance', 'okx': 'OKX', 'bingx': 'BingX', 'gate': 'Gate.io',
}


def _get_user(db, tg_id):
    return db.query(User).filter_by(telegram_id=tg_id).first()


def _clear_menu_keyboard(user: User, lang: str) -> InlineKeyboardMarkup:
    rows = []

    # Кнопка: очистити все
    rows.append([
        InlineKeyboardButton("🗑 Всі угоди", callback_data="clear_confirm_all")
    ])

    # Кнопки по біржах
    connected = {ex.name for ex in user.connected_exchanges}
    for name in connected:
        icon  = EXCHANGE_EMOJI.get(name, '📌')
        label = EXCHANGE_LABEL.get(name, name)
        rows.append([
            InlineKeyboardButton(f"🗑 {icon} {label}", callback_data=f"clear_confirm_ex_{name}")
        ])

    # Кнопки по часу
    rows.append([
        InlineKeyboardButton("🗓 Старіші 30 днів",  callback_data="clear_confirm_days_30"),
        InlineKeyboardButton("🗓 Старіші 90 днів",  callback_data="clear_confirm_days_90"),
    ])

    rows.append([
        InlineKeyboardButton("❌ Скасувати", callback_data="clear_cancel"),
        InlineKeyboardButton("◀️ Головна",  callback_data="go_start"),
    ])

    return InlineKeyboardMarkup(rows)


def _confirm_keyboard(action: str, lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[
        InlineKeyboardButton("✅ Так, видалити", callback_data=f"clear_do_{action}"),
        InlineKeyboardButton("❌ Ні",            callback_data="clear_cancel"),
    ]])


def _clear_menu_text(total: int, lang: str) -> str:
    return {
        "uk": f"🗑 *Видалення угод*\n\nВсього угод у БД: *{total}*\n\nОберіть що видалити:",
        "en": f"🗑 *Clear Trades*\n\nTotal trades in DB: *{total}*\n\nChoose what to delete:",
        "ru": f"🗑 *Удаление сделок*\n\nВсего сделок в БД: *{total}*\n\nВыберите что удалить:",
    }.get(lang, f"🗑 *Clear Trades* — Total: *{total}*")


async def clear_command(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    db = SessionLocal()
    try:
        user = _get_user(db, update.effective_user.id)
        if not user:
            await update.message.reply_text("❌ Ти не зареєстрований. Використай /start")
            return
        lang  = user.lang
        total = db.query(Trade).filter_by(user_id=user.id).count()
        await update.message.reply_text(
            _clear_menu_text(total, lang), parse_mode="Markdown",
            reply_markup=_clear_menu_keyboard(user, lang)
        )
    finally:
        db.close()


async def clear_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE, show_menu: bool = False):
    query = update.callback_query
    if query:
        await query.answer()
    data  = query.data if query else "clear_menu"
    db    = SessionLocal()

    try:
        user = _get_user(db, update.effective_user.id)
        if not user:
            return
        lang = user.lang

        # Показати меню (виклик з кнопки головного меню)
        if show_menu or data == "clear_menu":
            total = db.query(Trade).filter_by(user_id=user.id).count()
            kb    = _clear_menu_keyboard(user, lang)
            if query:
                await query.message.edit_text(
                    _clear_menu_text(total, lang), parse_mode="Markdown", reply_markup=kb
                )
            return

        # Скасувати / назад
        if data == "clear_cancel":
            total = db.query(Trade).filter_by(user_id=user.id).count()
            await query.message.edit_text(
                _clear_menu_text(total, lang), parse_mode="Markdown",
                reply_markup=_clear_menu_keyboard(user, lang)
            )
            return

        # ── Підтвердження ─────────────────────────────────────────────────────
        if data == "clear_confirm_all":
            count = db.query(Trade).filter_by(user_id=user.id).count()
            text  = {
                "uk": f"⚠️ *Видалити ВСІ {count} угод?*\n\nЦю дію не можна скасувати!",
                "en": f"⚠️ *Delete ALL {count} trades?*\n\nThis cannot be undone!",
                "ru": f"⚠️ *Удалить ВСЕ {count} сделок?*\n\nЭто нельзя отменить!",
            }.get(lang, f"⚠️ Delete ALL {count} trades?")
            await query.message.edit_text(
                text, parse_mode="Markdown",
                reply_markup=_confirm_keyboard("all", lang)
            )
            return

        if data.startswith("clear_confirm_ex_"):
            ex_name = data.replace("clear_confirm_ex_", "")
            icon    = EXCHANGE_EMOJI.get(ex_name, '📌')
            label   = EXCHANGE_LABEL.get(ex_name, ex_name)
            count   = db.query(Trade).filter_by(user_id=user.id, exchange=ex_name).count()
            text = {
                "uk": f"⚠️ *Видалити {count} угод з {icon} {label}?*\n\nЦю дію не можна скасувати!",
                "en": f"⚠️ *Delete {count} trades from {icon} {label}?*\n\nThis cannot be undone!",
                "ru": f"⚠️ *Удалить {count} сделок с {icon} {label}?*\n\nЭто нельзя отменить!",
            }.get(lang, f"⚠️ Delete {count} trades from {label}?")
            await query.message.edit_text(
                text, parse_mode="Markdown",
                reply_markup=_confirm_keyboard(f"ex_{ex_name}", lang)
            )
            return

        if data.startswith("clear_confirm_days_"):
            days  = int(data.replace("clear_confirm_days_", ""))
            from datetime import datetime, timedelta
            cutoff = datetime.utcnow() - timedelta(days=days)
            count  = db.query(Trade).filter(
                Trade.user_id == user.id, Trade.date < cutoff
            ).count()
            text = {
                "uk": f"⚠️ *Видалити {count} угод старіших {days} днів?*\n\nЦю дію не можна скасувати!",
                "en": f"⚠️ *Delete {count} trades older than {days} days?*\n\nThis cannot be undone!",
                "ru": f"⚠️ *Удалить {count} сделок старше {days} дней?*\n\nЭто нельзя отменить!",
            }.get(lang, f"⚠️ Delete {count} trades older than {days} days?")
            await query.message.edit_text(
                text, parse_mode="Markdown",
                reply_markup=_confirm_keyboard(f"days_{days}", lang)
            )
            return

        # ── Виконання видалення ───────────────────────────────────────────────
        if data.startswith("clear_do_"):
            action = data.replace("clear_do_", "")

            if action == "all":
                deleted = db.query(Trade).filter_by(user_id=user.id).delete()
                db.commit()
                text = {
                    "uk": f"✅ *Видалено {deleted} угод.*\n\nБД очищена.",
                    "en": f"✅ *Deleted {deleted} trades.*\n\nDB cleared.",
                    "ru": f"✅ *Удалено {deleted} сделок.*\n\nБД очищена.",
                }.get(lang, f"✅ Deleted {deleted} trades.")

            elif action.startswith("ex_"):
                ex_name = action.replace("ex_", "")
                deleted = db.query(Trade).filter_by(user_id=user.id, exchange=ex_name).delete()
                db.commit()
                icon  = EXCHANGE_EMOJI.get(ex_name, '📌')
                label = EXCHANGE_LABEL.get(ex_name, ex_name)
                text = {
                    "uk": f"✅ *Видалено {deleted} угод з {icon} {label}.*",
                    "en": f"✅ *Deleted {deleted} trades from {icon} {label}.*",
                    "ru": f"✅ *Удалено {deleted} сделок с {icon} {label}.*",
                }.get(lang, f"✅ Deleted {deleted} trades from {label}.")

            elif action.startswith("days_"):
                days = int(action.replace("days_", ""))
                from datetime import datetime, timedelta
                cutoff  = datetime.utcnow() - timedelta(days=days)
                deleted = db.query(Trade).filter(
                    Trade.user_id == user.id, Trade.date < cutoff
                ).delete()
                db.commit()
                text = {
                    "uk": f"✅ *Видалено {deleted} угод старіших {days} днів.*",
                    "en": f"✅ *Deleted {deleted} trades older than {days} days.*",
                    "ru": f"✅ *Удалено {deleted} сделок старше {days} дней.*",
                }.get(lang, f"✅ Deleted {deleted} trades older than {days} days.")
            else:
                text = "❌ Unknown action"

            # Показуємо залишок
            remaining = db.query(Trade).filter_by(user_id=user.id).count()
            text += {
                "uk": f"\n\n📊 Залишилось угод: *{remaining}*",
                "en": f"\n\n📊 Remaining trades: *{remaining}*",
                "ru": f"\n\n📊 Осталось сделок: *{remaining}*",
            }.get(lang, f"\n\n📊 Remaining: *{remaining}*")

            await query.message.edit_text(
                text, parse_mode="Markdown",
                reply_markup=InlineKeyboardMarkup([[
                    InlineKeyboardButton("🗑 Ще видалити",  callback_data="clear_menu"),
                    InlineKeyboardButton("◀️ Головна",     callback_data="go_start"),
                ]])
            )

    finally:
        db.close()
