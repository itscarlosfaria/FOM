"""API keys and the admin token.

A person's key is a random secret shown once. The database stores only
its SHA-256 hash. The admin token lives in the environment and is the
only credential that can create or revoke keys over HTTP.
"""

import hashlib
import hmac
import os
import secrets

KEY_PREFIX = "fom_"
HINT_LENGTH = 12


def new_secret() -> str:
    return KEY_PREFIX + secrets.token_urlsafe(32)


def key_hint(secret: str) -> str:
    return secret[:HINT_LENGTH]


def hash_key(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def secrets_match(presented: str, expected: str) -> bool:
    """Compare two secrets without leaking which one is longer."""
    return hmac.compare_digest(
        hashlib.sha256(presented.encode("utf-8")).digest(),
        hashlib.sha256(expected.encode("utf-8")).digest(),
    )


def admin_token() -> str:
    return os.environ.get("FOM_ADMIN_TOKEN", "")


def bearer_token(header: str | None) -> str | None:
    if not header:
        return None
    scheme, separator, token = header.partition(" ")
    if separator != " " or scheme.lower() != "bearer":
        return None
    token = token.strip()
    if not token or " " in token:
        return None
    return token
