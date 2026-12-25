"""Argon2id password hashing and opaque session token utilities."""

import hashlib
import hmac
import secrets

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerifyMismatchError

_HASHER = PasswordHasher(
    time_cost=3,
    memory_cost=65536,
    parallelism=2,
    hash_len=32,
    salt_len=16,
    type=Type.ID,
)


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _HASHER.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored Argon2id hash."""
    try:
        return _HASHER.verify(password_hash, plain_password)
    except (VerifyMismatchError, InvalidHashError, TypeError, ValueError):
        return False


def password_needs_rehash(password_hash: str) -> bool:
    """Return True if stored Argon2id parameters should be upgraded."""
    try:
        return _HASHER.check_needs_rehash(password_hash)
    except (InvalidHashError, TypeError, ValueError):
        return False


def constant_time_equals(left: str, right: str) -> bool:
    """Compare two strings in constant time."""
    return hmac.compare_digest(left.encode("utf-8"), right.encode("utf-8"))


def generate_session_token() -> str:
    """Generate a cryptographically secure random session cookie token."""
    return secrets.token_urlsafe(32)


def hash_session_token(raw_token: str) -> str:
    """Hash an opaque session token with SHA-256 before storing in SQLite."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
