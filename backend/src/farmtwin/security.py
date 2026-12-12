"""Tokens (design D9): random 256-bit values, stored only as SHA-256 hashes.

Device tokens start with `ftd_`, the admin token with `fta_`, so one can never be
mistaken for the other.
"""

import hashlib
import hmac
import secrets

DEVICE_PREFIX = "ftd_"
ADMIN_PREFIX = "fta_"


def new_token(prefix: str) -> str:
    return prefix + secrets.token_urlsafe(32)  # 32 random bytes = 256 bits


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def hashes_match(a: str, b: str) -> bool:
    """Constant-time comparison of two hex digests."""
    return hmac.compare_digest(a.encode("ascii"), b.encode("ascii"))
