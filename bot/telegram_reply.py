"""Уніфіковані відповіді для command і callback (update.message може бути None)."""

import io
from typing import BinaryIO

from telegram import Update


def _chat_message(update: Update):
    """Повертає message для reply (command або callback)."""
    if update.callback_query and update.callback_query.message:
        return update.callback_query.message
    return update.message


async def reply_text(update: Update, text: str, **kwargs) -> None:
    kwargs.setdefault("parse_mode", "Markdown")
    msg = _chat_message(update)
    if msg:
        await msg.reply_text(text, **kwargs)


async def reply_text_msg(update: Update, text: str, **kwargs):
    """Як reply_text, але повертає Message."""
    kwargs.setdefault("parse_mode", "Markdown")
    msg = _chat_message(update)
    if msg:
        return await msg.reply_text(text, **kwargs)
    return None


async def reply_photo(update: Update, photo: bytes | BinaryIO, **kwargs) -> None:
    kwargs.setdefault("parse_mode", "Markdown")
    msg = _chat_message(update)
    if not msg:
        return
    if isinstance(photo, bytes):
        photo = io.BytesIO(photo)
    await msg.reply_photo(photo=photo, **kwargs)
