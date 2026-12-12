"""Password hashing, password policy, JWT and TOTP helpers."""
from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import UTC, datetime, timedelta

import bcrypt
import jwt
import pyotp

from app.core.config import get_settings


def utcnow() -> datetime:
    return datetime.now(UTC)


# ---------------------------------------------------------------- passwords
def hash_password(password: str) -> str:
    # bcrypt only uses the first 72 bytes; pre-hash to keep long passphrases meaningful.
    digest = hashlib.sha256(password.encode()).hexdigest().encode()
    return bcrypt.hashpw(digest, bcrypt.gensalt(rounds=get_settings().bcrypt_rounds)).decode()


def verify_password(password: str, hashed: str) -> bool:
    digest = hashlib.sha256(password.encode()).hexdigest().encode()
    try:
        return bcrypt.checkpw(digest, hashed.encode())
    except ValueError:
        return False


def password_policy_errors(password: str) -> list[str]:
    s = get_settings()
    errors: list[str] = []
    if len(password) < s.password_min_length:
        errors.append(f"must be at least {s.password_min_length} characters")
    if not re.search(r"[A-Z]", password):
        errors.append("must contain an upper-case letter")
    if not re.search(r"[a-z]", password):
        errors.append("must contain a lower-case letter")
    if not re.search(r"\d", password):
        errors.append("must contain a digit")
    if not re.search(r"[^A-Za-z0-9]", password):
        errors.append("must contain a symbol")
    return errors


# ---------------------------------------------------------------- JWT
def create_access_token(*, user_id: uuid.UUID, tenant_id: uuid.UUID, session_id: uuid.UUID) -> str:
    s = get_settings()
    now = utcnow()
    payload = {
        "sub": str(user_id),
        "tid": str(tenant_id),
        "sid": str(session_id),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=s.access_token_minutes)).timestamp()),
        "iss": "valcore",
    }
    return jwt.encode(payload, s.jwt_secret, algorithm=s.jwt_algorithm)


def decode_access_token(token: str) -> dict:
    s = get_settings()
    return jwt.decode(token, s.jwt_secret, algorithms=[s.jwt_algorithm], issuer="valcore")


# ---------------------------------------------------------------- TOTP (MFA)
def new_totp_secret() -> str:
    return pyotp.random_base32()


def totp_uri(secret: str, email: str, issuer: str = "VALCORE") -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=email, issuer_name=issuer)


def verify_totp(secret: str, code: str | None) -> bool:
    if not code:
        return False
    return pyotp.TOTP(secret).verify(code.strip(), valid_window=1)


# ---------------------------------------------------------------- hashing
def canonical_hash(data: object) -> str:
    """Deterministic SHA-256 over JSON-serialisable data (used for record hashes)."""
    blob = json.dumps(data, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(blob.encode()).hexdigest()
