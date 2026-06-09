"""OKX helpers без мережі."""
import unittest

from bot.services.okx_client import _okx_side_and_contracts, symbol_to_okx_inst_id


class TestOkxInstId(unittest.TestCase):
    def test_ccxt_symbol(self):
        self.assertEqual(symbol_to_okx_inst_id("BTC/USDT:USDT"), "BTC-USDT-SWAP")

    def test_already_inst(self):
        self.assertEqual(symbol_to_okx_inst_id("ETH-USDT-SWAP"), "ETH-USDT-SWAP")


class TestOkxSide(unittest.TestCase):
    def test_hedge_long(self):
        s, c = _okx_side_and_contracts({"posSide": "long", "pos": "5"})
        self.assertEqual(s, "long")
        self.assertAlmostEqual(c, 5.0)

    def test_net_long(self):
        s, c = _okx_side_and_contracts({"posSide": "net", "pos": "3"})
        self.assertEqual(s, "long")
        self.assertAlmostEqual(c, 3.0)

    def test_net_short(self):
        s, c = _okx_side_and_contracts({"posSide": "net", "pos": "-2"})
        self.assertEqual(s, "short")
        self.assertAlmostEqual(c, 2.0)


if __name__ == "__main__":
    unittest.main()
