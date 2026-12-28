from cryptography.fernet import Fernet

from .config import settings


def _fernet() -> Fernet:
    if not settings().app_encryption_key:
        raise RuntimeError("APP_ENCRYPTION_KEY is not set in .env")
    return Fernet(settings().app_encryption_key.encode())


def encrypt(text: str) -> str:
    return _fernet().encrypt(text.encode()).decode()


def decrypt(text: str) -> str:
    return _fernet().decrypt(text.encode()).decode()
