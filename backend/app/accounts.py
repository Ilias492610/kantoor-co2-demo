import secrets
from datetime import timedelta
from functools import lru_cache
from hmac import compare_digest
from uuid import uuid4

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from .db import utc_text
from .security import is_secret, token_hash

PRELOGIN_AGE = 600
SESSION_AGE = 28800
_passwords = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=4)


def password_hash(password: str) -> str:
    return _passwords.hash(password)


@lru_cache(maxsize=1)
def dummy_hash() -> str:
    return password_hash(secrets.token_hex(32))


def correct_password(hash_value: str | None, candidate: str) -> bool:
    stored_hash = hash_value or dummy_hash()
    try:
        return _passwords.verify(stored_hash, candidate) and hash_value is not None
    except (VerificationError, InvalidHashError):
        return False


def user_by_email(conn, email):
    return conn.execute(
        "SELECT * FROM users WHERE email = ?",
        (email.strip().lower(),),
    ).fetchone()


def public_user(row):
    return {key: row[key] for key in ("id", "email", "role")} | {"active": bool(row["active"])}


def create_user(conn, data, encoded_password):
    user = {"id": str(uuid4()), "email": data.email, "role": data.role, "active": True}
    conn.execute(
        "INSERT INTO users VALUES (?, ?, ?, ?, 1)",
        (user["id"], user["email"], encoded_password, user["role"]),
    )
    return user
