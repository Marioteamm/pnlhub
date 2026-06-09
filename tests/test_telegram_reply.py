"""Тести уніфікованих Telegram reply helper-ів."""
import unittest
from unittest.mock import MagicMock

from telegram import Update

from bot.telegram_reply import _chat_message


class TestChatMessage(unittest.TestCase):
    def test_prefers_callback_message(self):
        cb_msg = MagicMock()
        update = Update(
            update_id=1,
            callback_query=MagicMock(message=cb_msg, data="go_stats"),
        )
        self.assertIs(_chat_message(update), cb_msg)

    def test_falls_back_to_message(self):
        msg = MagicMock()
        update = Update(update_id=1, message=msg)
        self.assertIs(_chat_message(update), msg)


if __name__ == "__main__":
    unittest.main()
