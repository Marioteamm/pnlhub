"""Шифрування API-ключів (потрібен MASTER_KEY у .env)."""
import unittest

from bot.security.crypto import decrypt, encrypt


class TestCryptoRoundtrip(unittest.TestCase):
    def test_encrypt_decrypt(self):
        s = "secret-api-key-123"
        self.assertEqual(decrypt(encrypt(s)), s)


if __name__ == "__main__":
    unittest.main()
