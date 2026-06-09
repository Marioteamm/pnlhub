"""Допоміжні функції admin.py."""
import unittest

from bot.handlers.admin import _strip_command_args


class TestStripCommandArgs(unittest.TestCase):
    def test_with_bot_username(self):
        self.assertEqual(
            _strip_command_args("/addreq -100 https://t.me/x", "addreq", "MyBot"),
            "-100 https://t.me/x",
        )

    def test_without_botname(self):
        self.assertEqual(
            _strip_command_args("/delreq 5", "delreq", None),
            "5",
        )

    def test_at_bot_suffix(self):
        self.assertEqual(
            _strip_command_args("/addreq@SomeBot -100 link", "addreq", "SomeBot"),
            "-100 link",
        )


if __name__ == "__main__":
    unittest.main()
