"""Authenticated encryption for runtime-configured external API keys.

Keys are encrypted at rest before storage outside `settings` and never echoed in plaintext.
"""

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken


class SecretBox:
    def __init__(self, material: str):
        digest = hashlib.sha256(("homeai-ai-cred-v1:" + material).encode("utf-8")).digest()
        self._fernet = Fernet(base64.urlsafe_b64encode(digest))

    def encrypt(self, plaintext: str) -> str:
        return self._fernet.encrypt(plaintext.encode("utf-8")).decode("ascii")

    def decrypt(self, ciphertext: str) -> str | None:
        try:
            return self._fernet.decrypt(ciphertext.encode("ascii")).decode("utf-8")
        except (InvalidToken, ValueError, TypeError):
            return None


def mask_secret(value: str | None) -> str | None:
    if not value:
        return None
    if len(value) >= 10:
        return value[:4] + "••••" + value[-4:]
    if len(value) >= 5:
        return value[:2] + "••••" + value[-2:]
    return "••••"
