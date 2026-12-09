"""Passwords, PINs and session tokens. Python standard library only.

- Passwords and PINs are stored as salted PBKDF2-SHA256 hashes, never as text.
- A session token is a random string kept in an HttpOnly cookie; the database
  stores only its SHA-256 hash, so a leaked database can't be used to sign in.
- Repeated wrong PINs or passwords lock that account for a few minutes.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import timedelta
from functools import lru_cache

ITERATIONS = 120_000
MAX_FAILURES = 5
LOCK_FOR = timedelta(minutes=5)
SESSION_LENGTH = {"weaver": timedelta(hours=12), "owner": timedelta(days=30)}
COOKIE = "maag_session"
UNUSABLE = "!"   # a hash nothing can match: for accounts that only sign in via the demo


def hash_secret(secret: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", secret.encode(), salt, ITERATIONS)
    return f"pbkdf2_sha256${ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_secret(secret: str, stored: str | None) -> bool:
    try:
        scheme, iterations, salt, digest = (stored or "").split("$")
    except ValueError:
        return False
    if scheme != "pbkdf2_sha256":
        return False
    candidate = hashlib.pbkdf2_hmac("sha256", secret.encode(), bytes.fromhex(salt), int(iterations))
    return hmac.compare_digest(candidate.hex(), digest)


@lru_cache(maxsize=None)
def demo_pin_hash(pin: str) -> str:
    """The demo shed's shared PIN, hashed once per process (hashing is slow on purpose)."""
    return hash_secret(pin)


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
