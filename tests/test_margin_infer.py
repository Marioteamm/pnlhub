"""infer_margin_type_from_snapshot — без API."""
import unittest

from bot.services.mexc_client import infer_margin_type_from_snapshot


class TestInferMargin(unittest.TestCase):
    def test_mexc_open_type(self):
        self.assertEqual(infer_margin_type_from_snapshot({"openType": 1}), "ISOLATED")
        self.assertEqual(infer_margin_type_from_snapshot({"openType": 2}), "CROSS")

    def test_mexc_missing_defaults_cross(self):
        self.assertEqual(infer_margin_type_from_snapshot({}), "CROSS")

    def test_gate_margin_mode(self):
        self.assertEqual(
            infer_margin_type_from_snapshot({"margin_mode": "CROSS", "openType": 1}),
            "CROSS",
        )

    def test_okx_info(self):
        self.assertEqual(
            infer_margin_type_from_snapshot({"info": {"mgnMode": "cross"}}),
            "CROSS",
        )
        self.assertEqual(
            infer_margin_type_from_snapshot({"info": {"mgnMode": "isolated"}}),
            "ISOLATED",
        )

    def test_binance_margin_type(self):
        self.assertEqual(
            infer_margin_type_from_snapshot({"marginType": "cross"}),
            "CROSS",
        )


if __name__ == "__main__":
    unittest.main()
