from telegram import (
    Update,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    ReplyKeyboardRemove,
)
from telegram.ext import ContextTypes

from bot.models.database import SessionLocal
from bot.models.schema import User
from bot.user_helpers import get_or_create_user
from bot.i18n import t
from bot.version import BOT_BUILD
from bot.handlers.subscription import ensure_subscribed_or_block, is_admin_telegram_id

DEV_FOOTER = "\n\n_👨\u200d💻 DEV: @DeepLish_"

# Telegram відхиляє «порожній» текст; \u200b не завжди проходить — Braille blank стабільніший для ReplyKeyboardRemove.
_KB_REMOVE_PLACEHOLDER = "\u2800"

# ── Іконки бірж ───────────────────────────────────────────────────────────────
EXCHANGE_ICONS = {
    "mexc": "🟣", "binance": "🟡", "okx": "🔵", "bingx": "🟤", "gate": "🟢"
}
EXCHANGE_NAMES = {
    "mexc": "MEXC", "binance": "Binance", "okx": "OKX", "bingx": "BingX", "gate": "Gate.io"
}

# ── Банери для кожного розділу ─────────────────────────────────────────────────
BANNERS = {
    "main":      "📊  *TRADING TRACKER*",
    "sync":      "🔄  *SYNC*",
    "positions": "📈  *POSITIONS*",
    "trades":    "📊  *TRADES*",
    "summary":   "📅  *STATISTICS*",
    "download":  "📥  *DOWNLOAD*",
    "settings":  "⚙️  *SETTINGS*",
    "clear":     "🗑  *CLEAR TRADES*",
}


def language_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[
        InlineKeyboardButton("🇺🇦 Українська", callback_data="lang_uk"),
        InlineKeyboardButton("🇬🇧 English",     callback_data="lang_en"),
        InlineKeyboardButton("🇷🇺 Русский",     callback_data="lang_ru"),
    ]])


def _effective_telegram_id(user: User, tg_user_id: int | None = None) -> int | None:
    """Telegram ID для перевірки адміна: завжди int (BigInteger/Decimal/str з БД)."""
    if tg_user_id is not None:
        try:
            return int(tg_user_id)
        except (TypeError, ValueError):
            pass
    if getattr(user, "telegram_id", None) is None:
        return None
    try:
        return int(user.telegram_id)
    except (TypeError, ValueError):
        return None


def main_keyboard(lang: str, telegram_id: int | None = None) -> InlineKeyboardMarkup:
    L = {
        "uk": ["🔄 Синхронізувати", "📈 Позиції", "📊 Угоди", "📅 Статистика",
               "📥 Завантажити", "🏦 Біржі", "🗑 Видалити угоди", "⚙️ Налаштування",
               "💼 Інші PNL"],
        "en": ["🔄 Sync Trades", "📈 Positions", "📊 Trades", "📅 Statistics",
               "📥 Download", "🏦 Exchanges", "🗑 Clear Trades", "⚙️ Settings",
               "💼 Other PNL"],
        "ru": ["🔄 Синхронизировать", "📈 Позиции", "📊 Сделки", "📅 Статистика",
               "📥 Скачать", "🏦 Биржи", "🗑 Удалить сделки", "⚙️ Настройки",
               "💼 Другие PNL"],
    }.get(lang, ["🔄 Sync", "📈 Positions", "📊 Trades", "📅 Stats",
                 "📥 Download", "🏦 Exchanges", "🗑 Clear", "⚙️ Settings",
                 "💼 Other PNL"])

    cb = ["go_sync","go_positions","go_trades","go_summary",
          "go_download","go_exchanges","go_clear","go_settings",
          "go_other_pnl"]

    rows = [
        [InlineKeyboardButton(L[0], callback_data=cb[0]),
         InlineKeyboardButton(L[1], callback_data=cb[1])],
        [InlineKeyboardButton(L[2], callback_data=cb[2]),
         InlineKeyboardButton(L[3], callback_data=cb[3])],
        [InlineKeyboardButton(L[4], callback_data=cb[4]),
         InlineKeyboardButton(L[5], callback_data=cb[5])],
        [InlineKeyboardButton(L[6], callback_data=cb[6]),
         InlineKeyboardButton(L[7], callback_data=cb[7])],
        [InlineKeyboardButton(L[8], callback_data=cb[8])],
    ]
    tid = None
    if telegram_id is not None:
        try:
            tid = int(telegram_id)
        except (TypeError, ValueError):
            tid = None
    if tid is not None and is_admin_telegram_id(tid):
        adm_lbl = {"uk": "🔧 Адмін-панель", "en": "🔧 Admin panel", "ru": "🔧 Админ-панель"}.get(
            lang, "🔧 Admin panel"
        )
        rows.append([InlineKeyboardButton(adm_lbl, callback_data="adm_open")])
    return InlineKeyboardMarkup(rows)


def settings_keyboard(lang: str, notif_on: bool = True) -> InlineKeyboardMarkup:
    notif_icon = "🔔 ON" if notif_on else "🔕 OFF"
    notif_lbl = {
        "uk": f"Сповіщення: {notif_icon}",
        "en": f"Notifications: {notif_icon}",
        "ru": f"Уведомления: {notif_icon}",
    }.get(lang, f"Notifications: {notif_icon}")

    lang_lbl  = {"uk": "🌍 Мова",       "en": "🌍 Language",  "ru": "🌍 Язык"}.get(lang, "🌍 Language")
    supp_lbl  = {"uk": "🆘 Підтримка",  "en": "🆘 Support",   "ru": "🆘 Поддержка"}.get(lang, "🆘 Support")
    back_lbl  = {"uk": "◀️ Назад",      "en": "◀️ Back",      "ru": "◀️ Назад"}.get(lang, "◀️ Back")

    return InlineKeyboardMarkup([
        [InlineKeyboardButton(notif_lbl,  callback_data="toggle_notifications")],
        [InlineKeyboardButton(lang_lbl,   callback_data="go_language"),
         InlineKeyboardButton(supp_lbl,   callback_data="go_support")],
        [InlineKeyboardButton(back_lbl,   callback_data="go_start")],
    ])


def _build_main_text(user: User, tg_user_id: int | None = None) -> str:
    lang      = user.lang
    exchanges = user.connected_exchanges
    ICONS     = {"mexc":"🟣 MEXC","binance":"🟡 Binance","okx":"🔵 OKX","bingx":"🟤 BingX","gate":"🟢 Gate"}

    if exchanges:
        ex_str = "  ".join(ICONS.get(ex.name, ex.name.upper()) for ex in exchanges)
    else:
        ex_str = {"uk":"не підключено ❌","en":"not connected ❌","ru":"не подключено ❌"}.get(lang,"none ❌")

    notif = "🔔" if getattr(user, 'notifications_enabled', True) else "🔕"
    name  = user.first_name or user.username or "Trader"

    dev_line = "👨‍💻 DEV: @DeepLish"
    lines = {
        "uk": (
            f"{BANNERS['main']}\n\n"
            f"👤 *{name}*\n"
            f"📡 Біржі: {ex_str}\n"
            f"━━━━━━━━━━━━━━━━━━\n"
            f"{notif} Сповіщення про угоди\n\n"
            f"_{dev_line}_"
        ),
        "en": (
            f"{BANNERS['main']}\n\n"
            f"👤 *{name}*\n"
            f"📡 Exchanges: {ex_str}\n"
            f"━━━━━━━━━━━━━━━━━━\n"
            f"{notif} Trade notifications\n\n"
            f"_{dev_line}_"
        ),
        "ru": (
            f"{BANNERS['main']}\n\n"
            f"👤 *{name}*\n"
            f"📡 Биржи: {ex_str}\n"
            f"━━━━━━━━━━━━━━━━━━\n"
            f"{notif} Уведомления о сделках\n\n"
            f"_{dev_line}_"
        ),
    }
    base = lines.get(lang, lines["en"])
    tid = _effective_telegram_id(user, tg_user_id)
    if tid is not None and is_admin_telegram_id(tid):
        base += f"\n\n_🔹 build: {BOT_BUILD}_"
        base += "\n_🔧 Адмін-панель — останній рядок кнопок_"
    return base


async def _send_start(
    reply_fn,
    user: User,
    tg_user_id: int | None = None,
    *,
    bot=None,
    chat_id: int | None = None,
):
    tid = _effective_telegram_id(user, tg_user_id)
    await reply_fn(
        _build_main_text(user, tg_user_id),
        parse_mode="Markdown",
        reply_markup=main_keyboard(user.lang, tid),
    )
    # Reply-клавіатура знизу не використовуємо (ні для юзерів, ні для адмінів) — лише inline.
    # Завжди знімаємо стару (з попередніх збірок / BotFather / іншого клієнта).
    rm = ReplyKeyboardRemove()
    if bot is not None and chat_id is not None:
        try:
            await bot.send_message(
                chat_id=chat_id,
                text=_KB_REMOVE_PLACEHOLDER,
                reply_markup=rm,
                disable_notification=True,
            )
        except Exception:
            await reply_fn(_KB_REMOVE_PLACEHOLDER, reply_markup=rm)
    else:
        await reply_fn(_KB_REMOVE_PLACEHOLDER, reply_markup=rm)


async def start_command(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    tg_user = update.effective_user
    db = SessionLocal()
    try:
        user = get_or_create_user(db, tg_user, default_language=None)
        if not user.language:
            await update.message.reply_text(
                "👋 *Welcome to Trading Tracker!*\n\n"
                "🌍 Please choose your language:\n"
                "Оберіть мову / Choose language / Выберите язык:",
                parse_mode="Markdown",
                reply_markup=language_keyboard()
            )
            return
        await _send_start(
            update.message.reply_text,
            user,
            tg_user.id,
            bot=ctx.bot,
            chat_id=update.effective_chat.id,
        )
    finally:
        db.close()


async def help_command(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    db = SessionLocal()
    try:
        uid = update.effective_user.id
        user = db.query(User).filter_by(telegram_id=uid).first()
        if user:
            await _send_start(
                update.message.reply_text,
                user,
                uid,
                bot=ctx.bot,
                chat_id=update.effective_chat.id,
            )
        else:
            await update.message.reply_text("Use /start to begin.")
    finally:
        db.close()


async def myid_command(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """Показує numeric Telegram ID — має збігатися з ADMIN_ID у .env на машині, де запущений бот."""
    uid = update.effective_user.id
    await update.message.reply_text(
        f"🆔 Ваш Telegram ID: `{uid}`\n\n"
        "Додай у `.env` рядок `ADMIN_ID=" + str(uid) + "` на **тому комп’ютері/сервері**, "
        "де реально запущений бот (не лише в копії на ПК), і **перезапусти** бота.",
        parse_mode="Markdown",
    )


async def settings_command(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    db = SessionLocal()
    try:
        user = db.query(User).filter_by(telegram_id=update.effective_user.id).first()
        lang   = user.lang if user else "en"
        notif  = getattr(user, 'notifications_enabled', True)
        await update.message.reply_text(
            f"{BANNERS['settings']}\n" +
            {"uk":"Оберіть що хочете змінити:","en":"Choose what to change:","ru":"Выберите что изменить:"}.get(lang,""),
            parse_mode="Markdown",
            reply_markup=settings_keyboard(lang, notif)
        )
    finally:
        db.close()


async def button_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data    = query.data
    tg_user = update.effective_user

    db = SessionLocal()
    try:
        user = get_or_create_user(db, tg_user, default_language=None)
        lang  = user.lang
        notif = getattr(user, 'notifications_enabled', True)

        # ── Мова ──────────────────────────────────────────────────────────────
        if data.startswith("lang_"):
            new_lang      = data.split("_")[1]
            user.language = new_lang
            db.commit()
            lang = new_lang
            if not await ensure_subscribed_or_block(update, ctx, skip_query_answer=True):
                return
            await query.message.edit_text(
                t("language_set", lang), parse_mode="Markdown"
            )
            await _send_start(
                query.message.reply_text,
                user,
                tg_user.id,
                bot=ctx.bot,
                chat_id=update.effective_chat.id,
            )

        elif data == "go_language":
            await query.message.edit_text(
            "🌍 *Оберіть мову / Choose language / Выберите язык:*",
            parse_mode="Markdown", reply_markup=language_keyboard()
        )

        # ── Головна ───────────────────────────────────────────────────────────
        elif data == "go_start":
            tid = _effective_telegram_id(user, tg_user.id)
            await query.message.edit_text(
                _build_main_text(user, tg_user.id),
                parse_mode="Markdown",
                reply_markup=main_keyboard(lang, tid),
            )
            await ctx.bot.send_message(
                chat_id=update.effective_chat.id,
                text=_KB_REMOVE_PLACEHOLDER,
                reply_markup=ReplyKeyboardRemove(),
                disable_notification=True,
            )

        # ── Налаштування ──────────────────────────────────────────────────────
        elif data == "go_settings":
            lbl = {"uk":"Оберіть що хочете змінити:","en":"Choose what to change:","ru":"Выберите що изменить:"}.get(lang,"")
            await query.message.edit_text(
                f"{BANNERS['settings']}\n{lbl}\n\n_👨‍💻 DEV: @DeepLish_",
                parse_mode="Markdown",
                reply_markup=settings_keyboard(lang, notif)
            )

        # ── Toggle сповіщень ──────────────────────────────────────────────────
        elif data == "toggle_notifications":
            new_val = not notif
            user.notifications_enabled = new_val
            db.commit()
            state = {"uk": "увімкнено 🔔" if new_val else "вимкнено 🔕",
                     "en": "enabled 🔔"   if new_val else "disabled 🔕",
                     "ru": "включены 🔔"  if new_val else "выключены 🔕"}.get(lang,"")
            notif_word = {"uk":"Сповіщення","en":"Notifications","ru":"Уведомления"}.get(lang,"Notifications")
            await query.answer(f"{notif_word} {state}", show_alert=False)
            lbl = {"uk":"Оберіть що хочете змінити:","en":"Choose what to change:","ru":"Выберите что изменить:"}.get(lang,"")
            await query.message.edit_text(
                f"{BANNERS['settings']}\n{lbl}\n\n_👨‍💻 DEV: @DeepLish_",
                parse_mode="Markdown",
                reply_markup=settings_keyboard(lang, new_val)
            )

        # ── Підтримка ─────────────────────────────────────────────────────
        elif data == "go_support":
            support_text = {
                "uk": (
                    "🆘 *Підтримка*\n\n"
                    "Якщо у вас виникли питання,\n"
                    "знайшли баг або потрібна допомога — пишіть:\n\n"
                    "👤 @RealN1ger\n\n"
                    "_Ми відповімо якнайшвидше!_"
                ),
                "en": (
                    "🆘 *Support*\n\n"
                    "If you have any questions,\n"
                    "found a bug or need help — contact us:\n\n"
                    "👤 @RealN1ger\n\n"
                    "_We will reply as soon as possible!_"
                ),
                "ru": (
                    "🆘 *Поддержка*\n\n"
                    "Если у вас есть вопросы,\n"
                    "нашли баг или нужна помощь — пишите:\n\n"
                    "👤 @RealN1ger\n\n"
                    "_Мы ответим как можно быстрее!_"
                ),
            }.get(lang, "🆘 *Support*\n\nContact: 👤 @RealN1ger")
            back_lbl = {"uk": "◀️ Назад", "en": "◀️ Back", "ru": "◀️ Назад"}.get(lang, "◀️ Back")
            await query.message.edit_text(
                support_text + DEV_FOOTER,
                parse_mode="Markdown",
                reply_markup=InlineKeyboardMarkup([[
                    InlineKeyboardButton(back_lbl, callback_data="go_settings")
                ]])
            )

        # ── Біржі        # ── Біржі ─────────────────────────────────────────────────────────────
        elif data == "go_exchanges":
            from bot.handlers.connect import exchanges_command
            await exchanges_command(update, ctx)

        # ── Дії ───────────────────────────────────────────────────────────────
        elif data == "go_trades":
            from bot.handlers.data import table_command
            await table_command(update, ctx)

        elif data == "go_download":
            from bot.handlers.data import download_command
            await download_command(update, ctx)

        elif data == "go_summary":
            from bot.handlers.data import summary_command
            await summary_command(update, ctx)

        elif data == "go_sync":
            from bot.handlers.data import sync_command
            await sync_command(update, ctx)

        elif data == "go_positions":
            from bot.handlers.data import positions_command
            await positions_command(update, ctx)

        elif data == "go_other_pnl":
            from bot.handlers.other_pnl import other_pnl_menu
            await other_pnl_menu(update, ctx)

        elif data == "go_clear":
            from bot.handlers.clear import clear_callback as _cc
            await _cc(update, ctx, show_menu=True)

        # ── Очищення файлів ───────────────────────────────────────────────────
        elif data == "clear_files_confirm":
            from pathlib import Path
            exports = Path("data/exports")
            tg_id   = tg_user.id
            found   = [f.name for f in [exports/f"user_{tg_id}.xlsx", exports/f"user_{tg_id}.pdf"] if f.exists()]
            if found:
                text = {
                    "uk": "⚠️ *Видалити файли звітів?*\n\n📄 " + "\n📄 ".join(found) + "\n\nЦю дію не можна скасувати!",
                    "en": "⚠️ *Delete report files?*\n\n📄 " + "\n📄 ".join(found) + "\n\nThis cannot be undone!",
                    "ru": "⚠️ *Удалить файлы отчётов?*\n\n📄 " + "\n📄 ".join(found) + "\n\nЭто нельзя отменить!",
                }.get(lang, "⚠️ Delete?")
                await query.message.edit_text(text, parse_mode="Markdown",
                    reply_markup=InlineKeyboardMarkup([[
                        InlineKeyboardButton("✅ Так", callback_data="clear_files_do"),
                        InlineKeyboardButton("❌ Ні",  callback_data="go_settings"),
                    ]]))
            else:
                text = {"uk":"📭 Файлів не знайдено.","en":"📭 No files found.","ru":"📭 Файлы не найдены."}.get(lang,"📭")
                await query.message.edit_text(text, parse_mode="Markdown",
                    reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("◀️ Назад", callback_data="go_settings")]]))

        elif data == "clear_files_do":
            from pathlib import Path
            exports = Path("data/exports")
            tg_id   = tg_user.id
            deleted = []
            for ext in ("xlsx", "pdf"):
                f = exports / f"user_{tg_id}.{ext}"
                if f.exists():
                    f.unlink()
                    deleted.append(f.name)
            text = {"uk":"✅ *Файли видалено*","en":"✅ *Files deleted*","ru":"✅ *Файлы удалены*"}.get(lang,"✅")
            if deleted:
                text += "\n\n🗑 " + "\n🗑 ".join(deleted)
            await query.message.edit_text(text, parse_mode="Markdown",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("◀️ Назад", callback_data="go_settings")]]))

    finally:
        db.close()
