import os
from cryptography.fernet import Fernet
from dotenv import load_dotenv

load_dotenv()

_master_key = os.getenv("MASTER_KEY")
if not _master_key:
    raise RuntimeError("MASTER_KEY не знайдено у .env файлі!")

fernet = Fernet(_master_key.encode())


def encrypt(plaintext: str) -> str:
    """Шифрує рядок (API ключ) перед збереженням у БД."""
    return fernet.encrypt(plaintext.encode()).decode()


def decrypt(ciphertext: str) -> str:
    """Розшифровує рядок з БД."""
    return fernet.decrypt(ciphertext.encode()).decode()
