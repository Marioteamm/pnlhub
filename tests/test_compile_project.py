"""Синтаксис усіх .py у bot/ та корені проєкту."""
import compileall
import pathlib
import unittest


class TestCompileAll(unittest.TestCase):
    def test_bot_and_root_compile(self):
        root = pathlib.Path(__file__).resolve().parents[1]
        ok = compileall.compile_dir(
            root / "bot",
            quiet=1,
            legacy=True,
        )
        self.assertTrue(ok, "compileall failed under bot/")
        ok2 = compileall.compile_file(root / "main.py", quiet=1)
        self.assertTrue(ok2, "main.py compile failed")
        for name in ("debug_mexc_fields.py", "migrate_language_fix.py", "migrate_other_pnl.py",
                     "migrate_notifications.py", "migrate_active_positions.py"):
            p = root / name
            if p.is_file():
                self.assertTrue(compileall.compile_file(p, quiet=1), f"{name} compile failed")


if __name__ == "__main__":
    unittest.main()
