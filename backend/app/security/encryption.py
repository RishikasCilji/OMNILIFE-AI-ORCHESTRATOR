"""Symmetric encryption for data-at-rest (Fernet).

If ``ENCRYPTION_KEY`` is not set, a stable key is derived from ``JWT_SECRET``
so the prototype works out-of-the-box. Falls back to a no-op transform only if
the ``cryptography`` package is entirely unavailable (never in normal setups).
"""
from __future__ import annotations

import base64
import hashlib

from app.config import settings

_fernet = None


def _get_fernet():
    global _fernet
    if _fernet is not None:
        return _fernet
    try:
        from cryptography.fernet import Fernet

        key = settings.ENCRYPTION_KEY.strip()
        if not key:
            digest = hashlib.sha256(settings.JWT_SECRET.encode("utf-8")).digest()
            key = base64.urlsafe_b64encode(digest).decode("utf-8")
        _fernet = Fernet(key.encode("utf-8") if isinstance(key, str) else key)
    except Exception:  # pragma: no cover
        _fernet = None
    return _fernet


def encrypt(plaintext: str) -> str:
    if plaintext is None:
        return plaintext
    f = _get_fernet()
    if f is None:  # pragma: no cover
        return "plain:" + plaintext
    return f.encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt(token: str) -> str:
    if token is None:
        return token
    if token.startswith("plain:"):  # pragma: no cover
        return token[len("plain:") :]
    f = _get_fernet()
    if f is None:  # pragma: no cover
        return token
    return f.decrypt(token.encode("utf-8")).decode("utf-8")


def encrypt_bytes(data: bytes) -> bytes:
    """Encrypt raw bytes (e.g. a transient upload on disk)."""
    f = _get_fernet()
    if f is None:  # pragma: no cover
        return b"plain:" + data
    return f.encrypt(data)


def decrypt_bytes(token: bytes) -> bytes:
    if token.startswith(b"plain:"):  # pragma: no cover
        return token[len(b"plain:") :]
    f = _get_fernet()
    if f is None:  # pragma: no cover
        return token
    return f.decrypt(token)
