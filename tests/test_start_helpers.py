"""Допоміжні функції start.py (без звернення до БД у тестах)."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from bot.handlers.start import _effective_telegram_id, main_keyboard


class TestEffectiveTelegramId(unittest.TestCase):
    def test_prefers_tg_user_id(self):
        u = SimpleNamespace(telegram_id=111)
        self.assertEqual(_effective_telegram_id(u, 222), 222)

    def test_fallback_user(self):
        u = SimpleNamespace(telegram_id=999)
        self.assertEqual(_effective_telegram_id(u, None), 999)

    def test_invalid_user_id(self):
        u = SimpleNamespace(telegram_id="bad")
        self.assertIsNone(_effective_telegram_id(u, None))


class TestMainKeyboardAdminRow(unittest.TestCase):
    @patch("bot.handlers.start.is_admin_telegram_id", return_value=False)
    def test_no_admin_row(self, _m):
        kb = main_keyboard("en", 12345)
        self.assertEqual(len(kb.inline_keyboard), 5)

    @patch("bot.handlers.start.is_admin_telegram_id", return_value=True)
    def test_admin_row(self, _m):
        kb = main_keyboard("en", 12345)
        self.assertEqual(len(kb.inline_keyboard), 6)
        last = kb.inline_keyboard[-1][0].callback_data
        self.assertEqual(last, "adm_open")


if __name__ == "__main__":
    unittest.main()
