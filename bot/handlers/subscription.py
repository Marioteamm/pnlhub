"""
Обов'язкова підписка на канали. Бот має бути адміністратором каналу (або мати доступ до getChatMember).
"""
import logging
import os
from pathlib import Path

from dotenv import load_dotenv

# Підстраховка, якщо модуль імпортують без main.py
load_dotenv(Path(__file__).resolve().parents[2] / ".env")

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ChatMemberStatus
from telegram.ext import ApplicationHandlerStop, ContextTypes

from bot.command_norm import ADMIN_PLAIN, normalize_cmd_text
from bot.models.database import SessionLocal
from bot.models.schema import RequiredChannel, User

logger = logging.getLogger(__name__)

# Кеш після першого читання .env + data/admin_ids.txt
_admin_ids_frozen: frozenset[int] | None = None


def _project_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _admin_ids_from_file() -> set[int]:
    """Резерв до .env: один numeric Telegram ID на рядок у data/admin_ids.txt (можна # коментар)."""
    path = _project_root() / "data" / "admin_ids.txt"
    if not path.is_file():
        return set()
    out: set[int] = set()
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        logger.warning("Не вдалося прочитати admin_ids.txt: %s", e)
        return set()
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if line.isdigit():
            out.add(int(line))
    return out


def get_admin_ids() -> set[int]:
    """
    ID адмінів з .env. Читаємо і ADMIN_ID, і ADMIN_TELEGRAM_IDS — якщо раніше було
    `ADMIN_TELEGRAM_IDS=` (порожній/пробіли), вираз A or B повністю губив ADMIN_ID.
    Додатково: data/admin_ids.txt (якщо .env не підхопився на сервері).
    """
    global _admin_ids_frozen
    if _admin_ids_frozen is not None:
        return set(_admin_ids_frozen)

    env_path = _project_root() / ".env"
    load_dotenv(env_path, override=True)
    out: set[int] = set()
    for key in ("ADMIN_TELEGRAM_IDS", "ADMIN_ID"):
        raw = os.getenv(key)
        if raw is None:
            continue
        raw = raw.replace("\r", "").replace("\n", " ").strip().lstrip("\ufeff")
        if not raw:
            continue
        for x in raw.replace(";", ",").split(","):
            x = x.strip().strip('"').strip("'")
            if x.isdigit():
                out.add(int(x))
    out |= _admin_ids_from_file()
    _admin_ids_frozen = frozenset(out)
    if not out:
        logger.warning(
            "Список адмінів порожній: перевір ADMIN_ID у .env або додай data/admin_ids.txt "
            "(один ID на рядок). /myid покаже твій Telegram ID."
        )
    return set(_admin_ids_frozen)


def is_admin_telegram_id(telegram_id: int | None) -> bool:
    """Перевірка адміна для клавіатури (int + той самий парсинг, що get_admin_ids)."""
    if telegram_id is None:
        return False
    try:
        tid = int(telegram_id)
    except (TypeError, ValueError):
        return False
    return tid in get_admin_ids()


async def _member_ok(bot, channel_id: str, user_id: int) -> bool:
    cid = channel_id.strip()
    try:
        m = await bot.get_chat_member(chat_id=cid, user_id=user_id)
        return m.status in (
            ChatMemberStatus.OWNER,
            ChatMemberStatus.ADMINISTRATOR,
            ChatMemberStatus.MEMBER,
            ChatMemberStatus.RESTRICTED,
        )
    except Exception as e:
        logger.warning(f"get_chat_member {cid}: {e}")
        return False


async def user_passes_subscription(bot, user_id: int) -> bool:
    db = SessionLocal()
    try:
        rows = (
            db.query(RequiredChannel)
            .filter_by(is_active=True)
            .order_by(RequiredChannel.sort_order)
            .all()
        )
        if not rows:
            return True
        for ch in rows:
            if not await _member_ok(bot, ch.channel_id, user_id):
                return False
        return True
    finally:
        db.close()


def _keyboard(channels: list) -> InlineKeyboardMarkup:
    rows = []
    for ch in channels:
        link = ch.invite_link or f"https://t.me/{ch.channel_id.lstrip('@')}"
        label = (ch.title or ch.channel_id)[:40]
        rows.append([InlineKeyboardButton(f"📢 {label}", url=link)])
    rows.append([InlineKeyboardButton("✅ Перевірити підписку", callback_data="sub_verify")])
    return InlineKeyboardMarkup(rows)


async def ensure_subscribed_or_block(
    update: Update, context: ContextTypes.DEFAULT_TYPE, *, skip_query_answer: bool = False
) -> bool:
    """
    True — можна показувати головне меню.
    False — показано екран підписки (дальші дії не потрібні).
    skip_query_answer — якщо callback уже відповіли (наприклад у button_callback).
    """
    uid = update.effective_user.id if update.effective_user else None
    if uid is None or uid in get_admin_ids():
        return True
    db = SessionLocal()
    try:
        rows = (
            db.query(RequiredChannel)
            .filter_by(is_active=True)
            .order_by(RequiredChannel.sort_order)
            .all()
        )
        if not rows:
            return True
        if await user_passes_subscription(context.bot, uid):
            return True
        await _send_block(update, rows, skip_query_answer=skip_query_answer)
        return False
    finally:
        db.close()


async def _send_block(update: Update, channels: list, *, skip_query_answer: bool = False):
    text = (
        "🔒 *Доступ до бота обмежено*\n\n"
        "Щоб користуватися ботом, підпишись на канал(и) нижче. "
        "Після підписки натисни *«Перевірити підписку»*.\n\n"
        "Якщо вже підписаний — натисни кнопку ще раз."
    )
    kb = _keyboard(channels)
    if update.callback_query:
        q = update.callback_query
        if not skip_query_answer:
            await q.answer()
        try:
            await q.edit_message_text(text, reply_markup=kb, parse_mode="Markdown")
        except Exception:
            await q.message.reply_text(text, reply_markup=kb, parse_mode="Markdown")
    elif update.message:
        await update.message.reply_text(text, reply_markup=kb, parse_mode="Markdown")


async def subscription_gate(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """group=-1: адмін — завжди; /start — пропускаємо; sub_verify — перевірка; інакше перевірка каналів."""
    uid = update.effective_user.id if update.effective_user else None
    if uid is None:
        return

    if uid in get_admin_ids():
        return

    msg = update.message
    if msg and msg.text:
        raw = normalize_cmd_text(msg.text)
        if ADMIN_PLAIN.match(raw):
            return

    cq = update.callback_query
    # Кнопки адмінки (adm_*) інакше блокуються перевіркою каналів до admin_callback — здається «кнопка мертва»
    if cq and cq.data and cq.data.startswith("adm_"):
        return

    if cq and cq.data and cq.data.startswith("lang_"):
        return

    if cq and cq.data == "sub_verify":
        db = SessionLocal()
        try:
            rows = (
                db.query(RequiredChannel)
                .filter_by(is_active=True)
                .order_by(RequiredChannel.sort_order)
                .all()
            )
        finally:
            db.close()
        if not rows:
            await cq.answer("✅ Канали не налаштовані", show_alert=False)
            raise ApplicationHandlerStop()

        ok = True
        for ch in rows:
            if not await _member_ok(context.bot, ch.channel_id, uid):
                ok = False
                break
        if ok:
            await cq.answer("✅ Підписка підтверджена! Можеш користуватися ботом.", show_alert=True)
            try:
                await cq.edit_message_text(
                    "✅ *Доступ надано.* Використай /start або /help.",
                    parse_mode="Markdown",
                )
            except Exception:
                pass
        else:
            await cq.answer("❌ Ще не всі канали. Підпишись і спробуй знову.", show_alert=True)
        raise ApplicationHandlerStop()

    if msg and msg.text:
        raw = normalize_cmd_text(msg.text)
        first = raw.split()[0].lower() if raw else ""
        base_cmd = first.split("@", 1)[0] if first.startswith("/") else ""
        if base_cmd == "/myid":
            return
        # Команди адмінки (дубль безпеки; ранній вихід уже з ADMIN_PLAIN.match)
        if base_cmd in ("/admin", "/listreq", "/list", "/addreq", "/delreq"):
            return
        # /start і /help без обмежень лише поки не обрана мова (новий користувач)
        if base_cmd in ("/start", "/help"):
            dbu = SessionLocal()
            try:
                u = dbu.query(User).filter_by(telegram_id=uid).first()
                if not u or not u.language:
                    return
            finally:
                dbu.close()

    db = SessionLocal()
    try:
        rows = (
            db.query(RequiredChannel)
            .filter_by(is_active=True)
            .order_by(RequiredChannel.sort_order)
            .all()
        )
        if not rows:
            return
    finally:
        db.close()

    if await user_passes_subscription(context.bot, uid):
        return

    await _send_block(update, rows)
    raise ApplicationHandlerStop()
