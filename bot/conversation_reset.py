"""Скидання стану ConversationHandler (PTB) — щоб два майстри не блокували один одного."""
from telegram import Update
from telegram.ext import ConversationHandler


def drop_all_conversation_states_for_update(application, update: Update) -> None:
    """Видаляє ключ розмови для цього чату/користувача у всіх ConversationHandler."""
    for group in application.handlers.values():
        for h in group:
            if not isinstance(h, ConversationHandler):
                continue
            try:
                key = h._get_key(update)  # noqa: SLF001 — єдиний спосіб скинути без дубля коду
            except RuntimeError:
                continue
            h._conversations.pop(key, None)  # noqa: SLF001
