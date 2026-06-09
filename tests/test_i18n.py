"""Переклади bot.i18n."""
import unittest

from bot.i18n import t


class TestI18n(unittest.TestCase):
    def test_btn_back(self):
        self.assertIn("Back", t("btn_back", "en"))

    def test_format_kwargs(self):
        s = t(
            "connect_ask_key_exchange",
            "en",
            exchange="MEXC",
            security="[sec]",
            guide="[guide]",
        )
        self.assertIn("MEXC", s)

    def test_missing_format_arg_logs_and_keeps_placeholder(self):
        with self.assertLogs("bot.i18n", level="WARNING"):
            s = t("connect_ask_key_exchange", "en", exchange="MEXC")
        self.assertIn("{security}", s)
        self.assertIn("{guide}", s)

    def test_missing_key_default(self):
        self.assertEqual(t("nonexistent_key_xyz", "en", default="x"), "x")

    def test_fallback_lang(self):
        self.assertTrue(len(t("btn_back", "xx")) > 0)


if __name__ == "__main__":
    unittest.main()
