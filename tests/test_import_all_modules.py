"""Імпорт усіх модулів пакета bot — виявлення циклічних імпортів і відсутніх залежностей."""
import importlib
import unittest


BOT_MODULES = [
    "bot.version",
    "bot.command_norm",
    "bot.i18n",
    "bot.models.database",
    "bot.models.schema",
    "bot.models.other_pnl_schema",
    "bot.security.crypto",
    "bot.services.report_util",
    "bot.services.excel_generator",
    "bot.services.pdf_generator",
    "bot.services.chart_generator",
    "bot.services.trade_sync",
    "bot.services.mexc_client",
    "bot.services.binance_client",
    "bot.services.okx_client",
    "bot.services.bingx_client",
    "bot.services.gate_client",
    "bot.services.position_tracker",
    "bot.scheduler",
    "bot.handlers.start",
    "bot.handlers.subscription",
    "bot.handlers.admin",
    "bot.handlers.connect",
    "bot.handlers.data",
    "bot.handlers.clear",
    "bot.handlers.other_pnl",
    "bot.user_helpers",
    "bot.telegram_reply",
    "bot.errors",
    "bot.single_instance",
]


class TestImportBotModules(unittest.TestCase):
    def test_import_each(self):
        for name in BOT_MODULES:
            with self.subTest(module=name):
                importlib.import_module(name)


if __name__ == "__main__":
    unittest.main()
