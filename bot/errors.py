"""Дружні повідомлення про помилки для користувачів (без внутрішніх деталей)."""

import logging

from bot.i18n import t

logger = logging.getLogger(__name__)


def friendly_message(lang: str, key: str = "error_generic") -> str:
    return t(key, lang)


def log_handler_error(logger_obj: logging.Logger, context: str, exc: BaseException) -> None:
    logger_obj.exception("%s failed: %s", context, exc)
