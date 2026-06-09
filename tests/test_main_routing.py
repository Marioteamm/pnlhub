"""Маршрутизація команд і нормалізація тексту (main.py) — без Telegram."""
import unittest


class TestNormalizeCmd(unittest.TestCase):
    def test_empty(self):
        import main as m

        self.assertEqual(m._normalize_cmd_text(""), "")
        self.assertEqual(m._normalize_cmd_text(None), "")

    def test_strip_bom_zwsp(self):
        import main as m

        self.assertEqual(m._normalize_cmd_text("\ufeff  /start "), "/start")
        self.assertEqual(m._normalize_cmd_text("\u200b/admin\u200b"), "/admin")

    def test_fullwidth_slash(self):
        import main as m

        self.assertEqual(m._normalize_cmd_text("／start"), "/start")


class TestAdminPlainRegex(unittest.TestCase):
    def test_matches(self):
        import main as m

        r = m._ADMIN_PLAIN
        for text in (
            "/admin",
            "/ADMIN",
            "/admin@BotName",
            "/listreq",
            "/list ",
            "/listreq@x",
            "/addreq -100",
            "/delreq 1",
            "/myid",
        ):
            with self.subTest(text=text):
                self.assertIsNotNone(r.match(m._normalize_cmd_text(text)), text)

    def test_no_match(self):
        import main as m

        r = m._ADMIN_PLAIN
        for text in ("/start", "/help", "/listx", "admin", ""):
            with self.subTest(text=text):
                self.assertIsNone(r.match(m._normalize_cmd_text(text)), text)


class TestKnownCmdPrefix(unittest.TestCase):
    def test_known(self):
        import main as m

        r = m._KNOWN_CMD_PREFIX
        for text in ("/start", "/sync", "/connect@Bot", "/listreq", "/cancel"):
            with self.subTest(text=text):
                self.assertIsNotNone(r.match(m._normalize_cmd_text(text)), text)


class TestAdminPlainCommandsFilter(unittest.TestCase):
    def test_matches_after_normalize(self):
        import main as m

        flt = m._AdminPlainCommandsFilter()

        class Msg:
            pass

        for text in ("\ufeff  /admin  ", "/listreq", "/myid"):
            msg = Msg()
            msg.text = text
            with self.subTest(text=text):
                self.assertTrue(flt.filter(msg), text)

    def test_no_match_garbage(self):
        import main as m

        flt = m._AdminPlainCommandsFilter()

        class Msg:
            text = "/start"

        self.assertFalse(flt.filter(Msg()))


if __name__ == "__main__":
    unittest.main()
