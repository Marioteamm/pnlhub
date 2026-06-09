import logging
import os
import re
from pathlib import Path

from bot.command_norm import ADMIN_PLAIN as _ADMIN_PLAIN
from bot.command_norm import normalize_cmd_text as _normalize_cmd_text

from dotenv import load_dotenv

# Завантажуємо .env з папки проєкту (не залежить від cwd при запуску)
load_dotenv(Path(__file__).resolve().parent / ".env")

import nest_asyncio
nest_asyncio.apply()

from telegram import Update
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler, MessageHandler, ContextTypes, filters, TypeHandler,
)
from telegram.ext.filters import MessageFilter

from bot.models.database import init_db
from bot.single_instance import acquire_instance_lock
from bot.handlers.start   import start_command, help_command, myid_command, settings_command, button_callback
from bot.handlers.connect import (
    get_connect_handler, disconnect_command,
    exchanges_command, disconnect_exchange_callback
)
from bot.handlers.data import (
    sync_command, sync_period_callback, table_command, download_command,
    summary_command, positions_command, stats_command,
    download_callback, table_filter_callback,
)
from bot.handlers.clear import clear_command, clear_callback
from bot.handlers.other_pnl import (
    other_pnl_menu, opnl_view, opnl_clear_confirm, opnl_clear_do,
    opnl_download, get_other_pnl_handler,
)
from bot.scheduler import setup_scheduler
from bot.handlers.subscription import get_admin_ids, subscription_gate
from bot.handlers import admin as admin_handlers
from bot.version import BOT_BUILD

# Лог і SQLite очікують data/ — створюємо до FileHandler, інакше чистий клон падає при імпорті.
Path(__file__).resolve().parent.joinpath("data").mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=logging.INFO,
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler("data/bot.log", encoding="utf-8"),
    ]
)
# httpx логує повні URL з BOT_TOKEN — прибираємо на рівні WARNING
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

logger = logging.getLogger(__name__)

# CommandHandler у PTB 20+ не ловить /cmd без entity або якщо get_bot() None — ловимо текстом.
# _ADMIN_PLAIN — з bot.command_norm (те саме, що subscription_gate)
# Відомі команди (префікс + аргументи) — якщо дійшло до unknown, не показувати «невідома команда»
_KNOWN_CMD_PREFIX = re.compile(
    r"^/(start|help|myid|settings|exchanges|disconnect|sync|positions|table|download|summary|stats|clear|"
    r"admin|listreq|list|addreq|delreq|connect|cancel)(@[\w_]+)?",
    re.IGNORECASE,
)


class _AdminPlainCommandsFilter(MessageFilter):
    """
    Ловить /admin, /listreq тощо після _normalize_cmd_text.
    Потрібен замість filters.TEXT & filters.Regex: reply-клавіатура часто шле текст без BOT_COMMAND entity,
    а CommandHandler у PTB не спрацьовує без entity; Regex без нормалізації ламається на BOM/пробілах.
    """

    def __init__(self) -> None:
        super().__init__(name="filters.AdminPlainCommands")

    def filter(self, message):  # noqa: ANN001
        if not message.text:
            return False
        raw = _normalize_cmd_text(message.text)
        return bool(_ADMIN_PLAIN.match(raw))


async def route_admin_plain_commands(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Текстові адмін-команди (кнопки клавіатури, entity/get_bot зірвались)."""
    msg = update.message
    if not msg or not msg.text:
        return
    raw = _normalize_cmd_text(msg.text)
    m = _ADMIN_PLAIN.match(raw)
    if not m:
        return
    cmd = m.group(1).lower()
    if cmd == "admin":
        await admin_handlers.admin_command(update, context)
    elif cmd in ("listreq", "list"):
        await admin_handlers.listreq_command(update, context)
    elif cmd == "addreq":
        await admin_handlers.addreq_command(update, context)
    elif cmd == "delreq":
        await admin_handlers.delreq_command(update, context)
    elif cmd == "myid":
        await myid_command(update, context)


async def unknown_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Невідома команда — підказка адміну (часто плутають /list з /listreq)."""
    msg = update.message
    if not msg or not msg.text:
        return
    raw = _normalize_cmd_text(msg.text)
    # Якщо це адмін-команда, але сюди дійшло — обробляємо тут (обхід зламаних CommandHandler/Regex)
    if _ADMIN_PLAIN.match(raw):
        await route_admin_plain_commands(update, context)
        return
    if _KNOWN_CMD_PREFIX.match(raw):
        logger.warning("Команда з відомим префіксом потрапила в unknown (перевір хендлери): %r", raw)
        return
    first = raw.split()[0] if raw else ""
    uid = update.effective_user.id if update.effective_user else 0
    logger.info("Unknown command %r uid=%s", first, uid)
    if uid in get_admin_ids():
        await msg.reply_text(
            "❓ *Невідома команда*\n\n"
            "Адмін-команди: `/admin` · `/listreq` · `/addreq` · `/delreq` · `/myid`\n"
            "Приклад: `/addreq -100xxx https://t.me/+invite Назва`\n"
            "Список каналів у БД: `/listreq` (не `/list`).",
            parse_mode="Markdown",
        )
    else:
        await msg.reply_text(
            "❓ Невідома команда. Спробуй `/help` або `/start`.",
            parse_mode="Markdown",
        )


async def _on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Глобальний error handler — деталі лише в лог, не користувачу."""
    logger.exception("Unhandled handler error: %s", context.error)


def main():
    token = os.getenv("BOT_TOKEN")
    if not token:
        raise RuntimeError("❌ BOT_TOKEN not found in .env!")
    if not os.getenv("MASTER_KEY"):
        raise RuntimeError("❌ MASTER_KEY not found in .env!")

    acquire_instance_lock()

    _env_path = Path(__file__).resolve().parent / ".env"
    logger.info(".env loaded from %s (exists=%s)", _env_path.parent, _env_path.is_file())
    admins = get_admin_ids()
    logger.info("Build %s | admins configured: %s", BOT_BUILD, len(admins))
    if (os.getenv("ADMIN_ID") or os.getenv("ADMIN_TELEGRAM_IDS")) and not admins:
        logger.warning(
            "У .env задано ADMIN_ID / ADMIN_TELEGRAM_IDS, але після парсингу список порожній — перевір формат (лише цифри)."
        )

    init_db()
    os.makedirs("data/exports", exist_ok=True)

    app = Application.builder().token(token).build()
    app.add_error_handler(_on_error)

    # Підписка на канали (group -1 виконується першим)
    app.add_handler(TypeHandler(Update, subscription_gate), group=-1)

    # Спочатку /admin /listreq тощо (кнопки клавіатури без entity, BOM у тексті — див. _AdminPlainCommandsFilter)
    app.add_handler(MessageHandler(_AdminPlainCommandsFilter(), route_admin_plain_commands))

    app.add_handler(CommandHandler("start",      start_command))
    app.add_handler(CommandHandler("help",       help_command))
    app.add_handler(CommandHandler("myid",       myid_command))
    app.add_handler(CommandHandler("settings",   settings_command))
    app.add_handler(CommandHandler("exchanges",  exchanges_command))
    # Other PNL має бути перед /connect: інакше незавершений майстер біржі перехоплює текст (сума → «секрет») і показує помилку підключення.
    app.add_handler(get_other_pnl_handler())
    app.add_handler(get_connect_handler())
    app.add_handler(CommandHandler("disconnect", disconnect_command))
    app.add_handler(CommandHandler("sync",       sync_command))
    app.add_handler(CommandHandler("positions",  positions_command))
    app.add_handler(CommandHandler("table",      table_command))
    app.add_handler(CommandHandler("download",   download_command))
    app.add_handler(CommandHandler("summary",    summary_command))
    app.add_handler(CommandHandler("stats",      stats_command))
    app.add_handler(CommandHandler("clear",      clear_command))

    app.add_handler(CommandHandler("admin",      admin_handlers.admin_command))
    app.add_handler(CommandHandler("listreq",    admin_handlers.listreq_command))
    app.add_handler(CommandHandler("list",       admin_handlers.listreq_command))  # короткий алиас
    app.add_handler(CommandHandler("addreq",     admin_handlers.addreq_command))
    app.add_handler(CommandHandler("delreq",     admin_handlers.delreq_command))

    # Адмінські callback до ConversationHandler — менше зайвих check_update
    app.add_handler(CallbackQueryHandler(admin_handlers.admin_callback, pattern="^adm_"))

    app.add_handler(CallbackQueryHandler(disconnect_exchange_callback, pattern="^disconnect_"))
    app.add_handler(CallbackQueryHandler(table_filter_callback,        pattern="^table_"))
    app.add_handler(CallbackQueryHandler(download_callback,            pattern="^dl_"))
    app.add_handler(CallbackQueryHandler(sync_period_callback,         pattern=r"^(sp10|sp20|sp30|syncdo_10|syncdo_20|syncdo_30)$"))
    app.add_handler(CallbackQueryHandler(clear_callback,               pattern="^clear"))
    app.add_handler(CallbackQueryHandler(opnl_clear_confirm,           pattern="^opnl_clear_confirm$"))
    app.add_handler(CallbackQueryHandler(opnl_clear_do,                pattern="^opnl_clear_do$"))
    app.add_handler(CallbackQueryHandler(opnl_view,                    pattern="^opnl_view$"))
    app.add_handler(CallbackQueryHandler(opnl_download,                pattern="^opnl_dl_"))
    app.add_handler(CallbackQueryHandler(button_callback))

    app.add_handler(MessageHandler(filters.COMMAND, unknown_command))

    async def on_startup(app):
        setup_scheduler(app)
        logger.info("🚀 Bot started!")
        logger.warning(
            "Один токен = один запущений процес. Якщо відповіді в Telegram дублюються — зупини інші вікна/сервери з тим самим ботом."
        )

    app.post_init = on_startup
    app.run_polling(allowed_updates=Update.ALL_TYPES, drop_pending_updates=True)


if __name__ == "__main__":
    main()
