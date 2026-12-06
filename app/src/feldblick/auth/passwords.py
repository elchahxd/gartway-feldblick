"""Passwörter mit argon2id."""

from __future__ import annotations

import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

_hasher = PasswordHasher(time_cost=3, memory_cost=64 * 1024, parallelism=2)

MIN_LENGTH = 12

# Hash eines zufälligen Passworts für gleich lange Prüfzeiten bei unbekannten Konten.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(24))


def hash_password(password: str) -> str:
    if len(password) < MIN_LENGTH:
        raise ValueError(f"Das Passwort muss mindestens {MIN_LENGTH} Zeichen lang sein.")
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    """Prüft ein Passwort. Ohne Hash wird trotzdem gerechnet."""
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


def generate_password() -> str:
    """Zufälliges Passwort für Demokonten und Einmal-Zugänge."""
    return secrets.token_urlsafe(18)
