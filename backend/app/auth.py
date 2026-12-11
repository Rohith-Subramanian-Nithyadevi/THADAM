"""Passwords, TOTP codes and session tokens (F02). No web code here; see auth_api.py.

- Passwords: Argon2id (argon2-cffi defaults, the RFC 9106 low-memory profile).
- TOTP: 6 digits, 30-second steps (RFC 6238, pyotp). Codes from the step before or after are accepted
  (clock drift), and a step can be used only once per account.
- TOTP secrets are stored encrypted (Fernet) with a key derived from THADAM_APP_KEY, which lives in .env,
  outside the database.
- Session tokens: 32 random bytes in the cookie; only their SHA-256 is stored.
"""

import base64
import hashlib
import hmac
import secrets
import time
from uuid import UUID

import psycopg
import pyotp
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.config import Settings

COOKIE_NAME = "thadam_session"
TOTP_ISSUER = "THADAM"
TOTP_STEP_SECONDS = 30
ROLES = ("analyst", "reviewer", "admin", "auditor")

# Time source for TOTP checks (tests replace it).
clock = time.time

_hasher = PasswordHasher()
_dummy_hash: str | None = None


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


def spend_equal_time(password: str) -> None:
    """Run one Argon2 check for an unknown user, so the answer takes as long as for a real one."""
    global _dummy_hash
    if _dummy_hash is None:
        _dummy_hash = hash_password(secrets.token_urlsafe(16))
    verify_password(_dummy_hash, password)


def generate_password() -> str:
    """20 characters, about 120 bits of randomness."""
    return secrets.token_urlsafe(15)


def new_session_token() -> tuple[str, bytes]:
    token = secrets.token_urlsafe(32)
    return token, token_hash(token)


def token_hash(token: str) -> bytes:
    return hashlib.sha256(token.encode("utf-8")).digest()


# ---------------------------------------------------------------- TOTP secret encryption


def _fernet(settings: Settings) -> Fernet:
    if settings.thadam_app_key is None:
        raise RuntimeError("THADAM_APP_KEY is not set: run scripts/init-env.ps1, then restart THADAM.")
    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=b"thadam totp-secret v1").derive(
        settings.thadam_app_key.get_secret_value().encode("utf-8"))
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt_secret(settings: Settings, secret: str) -> bytes:
    return _fernet(settings).encrypt(secret.encode("ascii"))


def decrypt_secret(settings: Settings, blob: bytes) -> str:
    return _fernet(settings).decrypt(bytes(blob)).decode("ascii")


# ---------------------------------------------------------------- TOTP codes


def new_totp_secret() -> str:
    return pyotp.random_base32()


def provisioning_uri(secret: str, username: str) -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=username, issuer_name=TOTP_ISSUER)


def matching_step(secret: str, code: str) -> int | None:
    """The 30-second step whose code equals `code` (previous, current or next step), or None."""
    code = code.strip()
    if len(code) != 6 or not code.isdigit():
        return None
    totp = pyotp.TOTP(secret)
    now = clock()
    found = None
    for offset in (-1, 0, 1):  # check all three every time: same work whatever the answer
        at = now + offset * TOTP_STEP_SECONDS
        if hmac.compare_digest(totp.at(at), code) and found is None:
            found = int(at // TOTP_STEP_SECONDS)
    return found


# ---------------------------------------------------------------- accounts


def create_user(conn: psycopg.Connection, settings: Settings, *, username: str, display_name: str, role: str,
                password: str, totp_secret: str | None = None, created_by: UUID | None = None,
                is_synthetic: bool = False) -> UUID:
    """Insert one account in the caller's transaction. With a TOTP secret, enrolment is already done."""
    if role not in ROLES:
        raise ValueError(f"unknown role {role!r}")
    row = conn.execute(
        "INSERT INTO app.app_user (username, display_name, role, password_hash, totp_secret_enc, totp_enabled, "
        "created_by, is_synthetic) VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
        (username, display_name, role, hash_password(password),
         encrypt_secret(settings, totp_secret) if totp_secret else None, totp_secret is not None,
         created_by, is_synthetic),
    ).fetchone()
    return row[0]
