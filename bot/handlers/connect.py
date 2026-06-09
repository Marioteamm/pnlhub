from telegram import Update, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.ext import (
    ContextTypes, ConversationHandler, CommandHandler,
    MessageHandler, CallbackQueryHandler, filters
)
from datetime import datetime

from bot.models.database import SessionLocal
from bot.models.schema import User, Exchange
from bot.user_helpers import get_or_create_user
from bot.security.crypto import encrypt
from bot.i18n import TEXTS, t
from bot.conversation_reset import drop_all_conversation_states_for_update

ASK_KEY, ASK_SECRET, ASK_PASSPHRASE = range(3)

EXCHANGES = {
    'mexc':    {'label': 'MEXC',    'emoji': '🟣', 'needs_passphrase': False},
    'binance': {'label': 'Binance', 'emoji': '🟡', 'needs_passphrase': False},
    'okx':     {'label': 'OKX',     'emoji': '🔵', 'needs_passphrase': True},
    'bingx':   {'label': 'BingX',   'emoji': '🟤', 'needs_passphrase': False},
    'gate':    {'label': 'Gate.io', 'emoji': '🟢', 'needs_passphrase': False},
}


def ex_label(name: str) -> str:
    info = EXCHANGES.get(name, {})
    return f"{info.get('emoji','')}{info.get('label', name)}"


def manage_exchanges_keyboard(user: User, lang: str) -> InlineKeyboardMarkup:
    rows = []
    connected = {ex.name for ex in user.connected_exchanges}
    for name, info in EXCHANGES.items():
        label = f"{info['emoji']} {info['label']}"
        if name in connected:
            rows.append([
                InlineKeyboardButton(f"✅ {info['label']}", callback_data=f"exinfo_{name}"),
                InlineKeyboardButton("🗑 Disconnect",        callback_data=f"disconnect_{name}"),
            ])
        else:
            rows.append([
                InlineKeyboardButton(f"➕ {label}", callback_data=f"connect_{name}"),
            ])
    rows.append([InlineKeyboardButton(t("btn_back", lang), callback_data="go_start")])
    return InlineKeyboardMarkup(rows)


async def exchanges_command(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    msg_obj = update.message or (update.callback_query and update.callback_query.message)
    db = SessionLocal()
    try:
        user = get_or_create_user(db, update.effective_user, default_language="en")
        lang = user.lang
        connected = user.connected_exchanges

        if connected:
            lines = [t("exchanges_header", lang)]
            for ex in connected:
                info = EXCHANGES.get(ex.name, {})
                lines.append(f"✅ {info.get('emoji','')} *{info.get('label', ex.name)}*")
            lines.append(f"\n{t('exchanges_manage', lang)}")
            text = "\n".join(lines)
        else:
            text = t("no_exchanges", lang)

        if msg_obj:
            await msg_obj.reply_text(
                text, parse_mode="Markdown",
                reply_markup=manage_exchanges_keyboard(user, lang)
            )
    finally:
        db.close()


async def connect_command(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    drop_all_conversation_states_for_update(ctx.application, update)
    db = SessionLocal()
    try:
        user = get_or_create_user(db, update.effective_user, default_language="en")
        lang = user.lang
        await update.message.reply_text(
            t("choose_exchange", lang), parse_mode="Markdown",
            reply_markup=manage_exchanges_keyboard(user, lang)
        )
    finally:
        db.close()


async def start_connect_exchange(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    drop_all_conversation_states_for_update(ctx.application, update)
    exchange_name = query.data.replace("connect_", "")

    db = SessionLocal()
    try:
        user = get_or_create_user(db, update.effective_user, default_language="en")
        lang = user.lang
        ctx.user_data['connecting_exchange'] = exchange_name
        for _k in ("opnl_amount", "opnl_source"):
            ctx.user_data.pop(_k, None)
        info = EXCHANGES.get(exchange_name, {})
        label = f"{info.get('emoji','')} {info.get('label', exchange_name)}"
        guide_key = f"connect_guide_{exchange_name}"
        guide_text = t(guide_key, lang) if guide_key in TEXTS else ""
        await query.message.reply_text(
            t(
                "connect_ask_key_exchange",
                lang,
                exchange=label,
                security=t("connect_security_block", lang),
                guide=guide_text,
            ),
            parse_mode="Markdown",
            disable_web_page_preview=True,
        )
    finally:
        db.close()
    return ASK_KEY


async def received_key(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    ctx.user_data['api_key'] = update.message.text.strip()
    await update.message.delete()
    db = SessionLocal()
    try:
        user = get_or_create_user(db, update.effective_user, default_language="en")
        await update.message.reply_text(t("connect_ask_secret", user.lang), parse_mode="Markdown")
    finally:
        db.close()
    return ASK_SECRET


async def received_secret(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    ctx.user_data['api_secret'] = update.message.text.strip()
    await update.message.delete()
    exchange_name = ctx.user_data.get('connecting_exchange')
    needs_pp = EXCHANGES.get(exchange_name or '', {}).get('needs_passphrase', False)
    db = SessionLocal()
    try:
        user = get_or_create_user(db, update.effective_user, default_language="en")
        if needs_pp:
            await update.message.reply_text(t("connect_ask_passphrase", user.lang), parse_mode="Markdown")
            return ASK_PASSPHRASE
        else:
            return await _finalize_connect(update, ctx, passphrase="")
    finally:
        db.close()


async def received_passphrase(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    ctx.user_data['passphrase'] = update.message.text.strip()
    await update.message.delete()
    return await _finalize_connect(update, ctx)


async def _finalize_connect(update: Update, ctx: ContextTypes.DEFAULT_TYPE, passphrase: str = None):
    api_key       = ctx.user_data.get('api_key', '')
    api_secret    = ctx.user_data.get('api_secret', '')
    if passphrase is None:
        passphrase = ctx.user_data.get('passphrase', '')
    exchange_name = ctx.user_data.get('connecting_exchange')

    db = SessionLocal()
    try:
        user     = get_or_create_user(db, update.effective_user, default_language="en")
        lang     = user.lang
        if not exchange_name or exchange_name not in EXCHANGES:
            await update.message.reply_text(t("connect_exchange_lost", lang))
            return ConversationHandler.END
        info     = EXCHANGES.get(exchange_name, {})
        label    = f"{info.get('emoji','')} {info.get('label', exchange_name)}"

        msg = await update.message.reply_text(
            t("connect_checking_exchange", lang, exchange=label),
            parse_mode="Markdown",
        )

        if exchange_name == 'mexc':
            from bot.services.mexc_client import test_connection
            result = await test_connection(api_key, api_secret)
        elif exchange_name == 'binance':
            from bot.services.binance_client import test_connection
            result = await test_connection(api_key, api_secret)
        elif exchange_name == 'okx':
            from bot.services.okx_client import test_connection
            result = await test_connection(api_key, api_secret, passphrase)
        elif exchange_name == 'bingx':
            from bot.services.bingx_client import test_connection
            result = await test_connection(api_key, api_secret)
        elif exchange_name == 'gate':
            from bot.services.gate_client import test_connection
            result = await test_connection(api_key, api_secret)
        else:
            result = {'ok': False, 'error': 'Unknown exchange'}

        if result['ok']:
            ex = db.query(Exchange).filter_by(user_id=user.id, name=exchange_name).first()
            if not ex:
                ex = Exchange(user_id=user.id, name=exchange_name)
                db.add(ex)
            ex.encrypted_api_key    = encrypt(api_key)
            ex.encrypted_api_secret = encrypt(api_secret)
            ex.encrypted_passphrase = encrypt(passphrase) if passphrase else None
            ex.connected_at         = datetime.utcnow()
            ex.is_active            = True
            db.commit()
            from telegram import InlineKeyboardMarkup, InlineKeyboardButton
            back_lbl = {"uk": "◀️ Головна", "en": "◀️ Home", "ru": "◀️ Главная"}.get(lang, "◀️ Back")
            sync_lbl = {"uk": "🔄 Синхронізувати", "en": "🔄 Sync Now", "ru": "🔄 Синхронизировать"}.get(lang, "🔄 Sync")
            await msg.edit_text(
                t("connect_success_exchange", lang, exchange=label),
                parse_mode="Markdown",
                reply_markup=InlineKeyboardMarkup([[
                    InlineKeyboardButton(sync_lbl, callback_data="go_sync"),
                    InlineKeyboardButton(back_lbl, callback_data="go_start"),
                ]])
            )
        else:
            await msg.edit_text(
                t("connect_error", lang, error=result.get('error', 'Unknown error')),
                parse_mode="Markdown"
            )
    finally:
        db.close()
        ctx.user_data.clear()
    return ConversationHandler.END


async def disconnect_exchange_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    exchange_name = query.data.replace("disconnect_", "")
    db = SessionLocal()
    try:
        user = get_or_create_user(db, update.effective_user, default_language="en")
        lang = user.lang
        ex   = db.query(Exchange).filter_by(user_id=user.id, name=exchange_name).first()
        if ex:
            ex.is_active            = False
            ex.encrypted_api_key    = None
            ex.encrypted_api_secret = None
            ex.encrypted_passphrase = None
            db.commit()
        info = EXCHANGES.get(exchange_name, {})
        label = f"{info.get('emoji','')} {info.get('label', exchange_name)}"
        await query.message.reply_text(
            t("disconnect_exchange_success", lang, exchange=label), parse_mode="Markdown"
        )
        await query.message.reply_text(
            t("exchanges_manage", lang), parse_mode="Markdown",
            reply_markup=manage_exchanges_keyboard(user, lang)
        )
    finally:
        db.close()


async def cancel(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    db = SessionLocal()
    try:
        user = db.query(User).filter_by(telegram_id=update.effective_user.id).first()
        lang = user.lang if user else "en"
        await update.message.reply_text(t("connect_cancelled", lang))
    finally:
        db.close()
        ctx.user_data.clear()
    return ConversationHandler.END


async def disconnect_command(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await exchanges_command(update, ctx)


def get_connect_handler() -> ConversationHandler:
    pattern = "^connect_(" + "|".join(EXCHANGES.keys()) + ")$"
    return ConversationHandler(
        entry_points=[
            CommandHandler("connect", connect_command),
            CallbackQueryHandler(start_connect_exchange, pattern=pattern),
        ],
        states={
            ASK_KEY:        [MessageHandler(filters.TEXT & ~filters.COMMAND, received_key)],
            ASK_SECRET:     [MessageHandler(filters.TEXT & ~filters.COMMAND, received_secret)],
            ASK_PASSPHRASE: [MessageHandler(filters.TEXT & ~filters.COMMAND, received_passphrase)],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
        per_message=False,
    )
