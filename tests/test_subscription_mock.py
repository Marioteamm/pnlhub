"""Перевірка is_admin_telegram_id з підміною get_admin_ids."""
import unittest
from unittest.mock import patch

from bot.handlers import subscription as sub


class TestIsAdminMocked(unittest.TestCase):
    @patch.object(sub, "get_admin_ids", return_value={100, 200})
    def test_in_set(self, _m):
        self.assertTrue(sub.is_admin_telegram_id(100))
        self.assertFalse(sub.is_admin_telegram_id(999))

    @patch.object(sub, "get_admin_ids", return_value=set())
    def test_empty_admins(self, _m):
        self.assertFalse(sub.is_admin_telegram_id(1))


if __name__ == "__main__":
    unittest.main()
