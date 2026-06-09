"""bot.services.report_util — чиста логіка без API."""
import unittest
from types import SimpleNamespace

from bot.services.report_util import margin_label, position_size_usdt


def _trade(**kw):
    defaults = dict(raw_data=None, entry_price=10.0, amount=2.0, margin_type="CROSS")
    defaults.update(kw)
    return SimpleNamespace(**defaults)


class TestPositionSizeUsdt(unittest.TestCase):
    def test_size_usdt_from_raw_json(self):
        t = _trade(raw_data='{"size_usdt": 42.5}')
        self.assertAlmostEqual(position_size_usdt(t), 42.5)

    def test_size_usdt_from_raw_dict(self):
        t = _trade(raw_data={"size_usdt": 7.0})
        self.assertAlmostEqual(position_size_usdt(t), 7.0)

    def test_futures_entry_times_amount(self):
        t = _trade(raw_data="{}", entry_price=5.0, amount=4.0, margin_type="ISOLATED")
        self.assertAlmostEqual(position_size_usdt(t), 20.0)

    def test_spot_quote_volume(self):
        t = _trade(raw_data=None, entry_price=3.0, amount=10.0, margin_type="SPOT")
        self.assertAlmostEqual(position_size_usdt(t), 30.0)

    def test_zero_when_missing_prices(self):
        t = _trade(entry_price=0, amount=1)
        self.assertEqual(position_size_usdt(t), 0.0)


class TestMarginLabel(unittest.TestCase):
    def test_labels(self):
        self.assertEqual(margin_label(_trade(margin_type="cross")), "CROSS")
        self.assertEqual(margin_label(_trade(margin_type="SPOT")), "SPOT")
        self.assertEqual(margin_label(_trade(margin_type="")), "-")


if __name__ == "__main__":
    unittest.main()
