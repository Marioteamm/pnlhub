"""Smoke-тести без мережі та Telegram API.

Потрібні залежності з requirements.txt. На Windows з кореня проєкту:
  .\\run_tests.bat
  .\\run_tests.ps1
або явно:
  venv\\Scripts\\python.exe -m unittest discover -s tests -p "test_*.py" -v
(системний `python` без venv дасть ModuleNotFoundError для sqlalchemy тощо.)

Додаткові файли: test_main_routing, test_report_util, test_admin_helpers, test_start_helpers,
test_i18n, test_subscription_mock, test_import_all_modules, test_compile_project, test_crypto_roundtrip.
"""
import unittest


class TestImports(unittest.TestCase):
    def test_import_main(self):
        import main

        self.assertTrue(callable(main.main))

    def test_import_handlers(self):
        from bot.handlers import start, subscription, admin, connect, data, clear

        self.assertTrue(callable(start.start_command))
        self.assertTrue(callable(subscription.is_admin_telegram_id))
        self.assertTrue(callable(admin.admin_command))


class TestSubscriptionHelpers(unittest.TestCase):
    def test_is_admin_none(self):
        from bot.handlers.subscription import is_admin_telegram_id

        self.assertFalse(is_admin_telegram_id(None))

    def test_main_keyboard_no_tid(self):
        from bot.handlers.start import main_keyboard

        kb = main_keyboard("en", None)
        self.assertEqual(len(kb.inline_keyboard), 5)


class TestNormalizeCmd(unittest.TestCase):
    def test_normalize_cmd(self):
        import main as m

        self.assertEqual(m._normalize_cmd_text("  /admin  "), "/admin")
        self.assertTrue(m._ADMIN_PLAIN.match(m._normalize_cmd_text("/admin")))


if __name__ == "__main__":
    unittest.main()
