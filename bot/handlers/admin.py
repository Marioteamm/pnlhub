"""
Адмін-панель (лише ADMIN_TELEGRAM_IDS / ADMIN_ID у .env).
"""
import logging
import os
import re
from datetime import datetime

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes

from bot.handlers.subscription import get_admin_ids
from bot.models.database import SessionLocal
from bot.models.schema import Exchange, RequiredChannel, Trade, User  # noqa: F401
from bot.version import BOT_BUILD
from sqlalchemy import distinct, func

logger = logging.getLogger(__name__)


def _is_admin(uid: int) -> bool:
    return uid in get_admin_ids()


def _strip_command_args(text: str, cmd: str, bot_username: str | None) -> str:
    """Відрізає `/cmd` або `/cmd@BotName` — інакше після replace('/addreq') лишається `@Bot ...` і ламається парсинг."""
    if not text:
        return ""
    t = text.strip()
    if bot_username:
        pat = rf"^/{re.escape(cmd)}(@{re.escape(bot_username)})?\s*"
    else:
        pat = rf"^/{re.escape(cmd)}(@\w+)?\s*"
    m = re.match(pat, t, re.IGNORECASE)
    if m:
        return t[m.end() :].strip()
    return t.replace(f"/{cmd}", "", 1).strip()


ADMIN_TEXT = (
    "🔧 *Адмін-панель*\n\n"
    "• Додати канал: надішли команду в чат:\n"
    "`/addreq <id_каналу> <посилання_запрошення> [назва]`\n"
    "Приклад:\n`/addreq -1001234567890 https://t.me/+xxx Мій канал`\n\n"
    "• Видалити: `/delreq <id_запису_у_списку>`\n"
    "• Список: `/listreq`\n\n"
    "_Бот має бути доданий у канал як адміністратор._"
)


IDEAS_TEXT = (
    "💡 *Що можна додати в адмінку пізніше*\n\n"
    "• розсилка тексту всім користувачам\n"
    "• пауза каналу в /listreq без видалення\n"
    "• експорт списку `telegram_id`\n"
    "• останні рядки з `data/bot.log`\n"
    "• блок користувача по ID\n"
    "• ліміт нових реєстрацій / день\n\n"
    "_Напиши, що з цього пріоритет — можна реалізувати._"
)


def admin_panel_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("📋 Список каналів", callback_data="adm_list_ch"),
                InlineKeyboardButton("📊 Статистика", callback_data="adm_stats"),
            ],
            [InlineKeyboardButton("ℹ️ Команди /addreq", callback_data="adm_help")],
            [InlineKeyboardButton("💡 Що ще додати", callback_data="adm_ideas")],
            [InlineKeyboardButton("◀️ Головне меню", callback_data="go_start")],
        ]
    )


async def admin_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if not _is_admin(uid):
        await update.message.reply_text("⛔ Немає доступу до адмін-панелі.")
        return
    await update.message.reply_text(
        ADMIN_TEXT,
        reply_markup=admin_panel_keyboard(),
        parse_mode="Markdown",
    )


async def listreq_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _is_admin(update.effective_user.id):
        await update.message.reply_text("⛔ Немає доступу.")
        return
    db = SessionLocal()
    try:
        rows = db.query(RequiredChannel).order_by(RequiredChannel.sort_order).all()
        if not rows:
            await update.message.reply_text("Список порожній. `/addreq ...`", parse_mode="Markdown")
            return
        lines = ["*Обов'язкові канали:*"]
        for r in rows:
            st = "✅" if r.is_active else "⏸"
            lines.append(f"{st} `id={r.id}` `{r.channel_id}` — {r.title or '-'}")
        await update.message.reply_text("\n".join(lines), parse_mode="Markdown")
    finally:
        db.close()


async def addreq_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _is_admin(update.effective_user.id):
        await update.message.reply_text("⛔ Немає доступу.")
        return
    bot_username = getattr(context.bot, "username", None) or None
    text = _strip_command_args(update.message.text or "", "addreq", bot_username)
    parts = text.split(maxsplit=2)
    if len(parts) < 2:
        await update.message.reply_text(
            "Формат: `/addreq <channel_id> <https://...> [назва]`",
            parse_mode="Markdown",
        )
        return
    cid, link = parts[0], parts[1]
    title = parts[2] if len(parts) > 2 else "Channel"
    db = SessionLocal()
    try:
        ex = db.query(RequiredChannel).filter_by(channel_id=cid).first()
        if ex:
            ex.invite_link = link
            ex.title = title[:200]
            ex.is_active = True
        else:
            mx = db.query(RequiredChannel).count()
            db.add(
                RequiredChannel(
                    channel_id=cid[:80],
                    title=title[:200],
                    invite_link=link[:500],
                    sort_order=mx,
                    is_active=True,
                )
            )
        db.commit()
        await update.message.reply_text(f"✅ Збережено: `{cid}`", parse_mode="Markdown")
    except Exception as e:
        db.rollback()
        logger.exception("addreq DB error")
        await update.message.reply_text(f"Помилка збереження: {e}")
    finally:
        db.close()


async def delreq_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _is_admin(update.effective_user.id):
        await update.message.reply_text("⛔ Немає доступу.")
        return
    bot_username = getattr(context.bot, "username", None) or None
    rest = _strip_command_args(update.message.text or "", "delreq", bot_username)
    parts = rest.split()
    if len(parts) < 1 or not parts[0].isdigit():
        await update.message.reply_text("Формат: `/delreq <id>` (id з /listreq)")
        return
    rid = int(parts[0])
    db = SessionLocal()
    try:
        r = db.query(RequiredChannel).filter_by(id=rid).first()
        if not r:
            await update.message.reply_text("Не знайдено.")
            return
        db.delete(r)
        db.commit()
        await update.message.reply_text("🗑 Видалено.")
    finally:
        db.close()


async def _reply_cq(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str, **kwargs):
    """Відповідь на callback: reply або нове повідомлення в чат, якщо старе недоступне."""
    q = update.callback_query
    if not q:
        return None
    try:
        if q.message:
            return await q.message.reply_text(text, **kwargs)
    except Exception as e:
        logger.debug("reply_cq: %s", e)
    cid = update.effective_chat.id if update.effective_chat else q.from_user.id
    return await context.bot.send_message(chat_id=cid, text=text, **kwargs)


async def admin_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    if not q:
        return
    if not _is_admin(q.from_user.id):
        await q.answer("⛔ Немає доступу", show_alert=True)
        return
    data = q.data or ""
    if data == "adm_open":
        await q.answer()
        try:
            await q.edit_message_text(
                ADMIN_TEXT,
                reply_markup=admin_panel_keyboard(),
                parse_mode="Markdown",
            )
        except Exception:
            await _reply_cq(update, context, ADMIN_TEXT, reply_markup=admin_panel_keyboard(), parse_mode="Markdown")
        return

    await q.answer()
    db = SessionLocal()
    try:
        if data == "adm_list_ch":
            rows = db.query(RequiredChannel).order_by(RequiredChannel.sort_order).all()
            if not rows:
                await _reply_cq(update, context, "Порожньо. `/addreq ...`", parse_mode="Markdown")
                return
            lines = ["*Канали:*"]
            for r in rows:
                st = "✅" if r.is_active else "⏸"
                lines.append(f"{st} `id={r.id}` `{r.channel_id}` — {r.title or '-'}")
            await _reply_cq(update, context, "\n".join(lines), parse_mode="Markdown")

        elif data == "adm_stats":
            n_users = db.query(User).count()
            n_trades = db.query(Trade).count()
            n_ex = db.query(Exchange).filter_by(is_active=True).count()
            n_req = db.query(RequiredChannel).filter_by(is_active=True).count()
            n_with_api = (
                db.query(func.count(distinct(Exchange.user_id)))
                .filter(Exchange.is_active == True)
                .scalar()
                or 0
            )
            await _reply_cq(
                update,
                context,
                "📊 *Статистика бота*\n\n"
                f"👤 Користувачів у БД: *{n_users}*\n"
                f"🔌 З API (хоча б одна біржа): *{n_with_api}*\n"
                f"🏦 Активних підключень бірж (рядків): *{n_ex}*\n"
                f"📜 Угод у БД: *{n_trades}*\n"
                f"📢 Обов’язкових каналів (active): *{n_req}*\n"
                f"🔹 Збірка: `{BOT_BUILD}`",
                parse_mode="Markdown",
            )

        elif data == "adm_ideas":
            await _reply_cq(update, context, IDEAS_TEXT, parse_mode="Markdown")

        elif data == "adm_help":
            await _reply_cq(
                update,
                context,
                "`/addreq -100xxx https://t.me/+invite Назва`\n`/listreq` `/delreq id`",
                parse_mode="Markdown",
            )
    finally:
        db.close()
