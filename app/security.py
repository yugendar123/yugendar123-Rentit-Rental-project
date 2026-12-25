"""Security utilities: password hashing, opaque session tokens, and CSRF checks."""

from __future__ import annotations

import hmac
import secrets
from datetime import datetime, timedelta, timezone

import bcrypt


def utcnow() -> datetime:
    """Return a naive UTC datetime for consistent SQLite/PostgreSQL storage."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def hash_password(plain_password: str) -> str:
    """Hash a password securely using bcrypt."""
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(plain_password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored bcrypt hash in constant time."""
    if not plain_password or not password_hash:
        return False
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def generate_session_token() -> str:
    """Generate a cryptographically random opaque server-side session token."""
    return secrets.token_urlsafe(48)


def generate_csrf_token() -> str:
    """Generate a cryptographically random CSRF token bound to a server session."""
    return secrets.token_urlsafe(32)


def verify_csrf_token(expected: str | None, provided: str | None) -> bool:
    """Constant-time comparison for CSRF token validation."""
    if not expected or not provided:
        return False
    return hmac.compare_digest(expected, provided)


def session_expiry(max_age_seconds: int) -> datetime:
    return utcnow() + timedelta(seconds=max_age_seconds)
