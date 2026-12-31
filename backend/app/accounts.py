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


def new_session(conn, user_id, now, age):
    sid, csrf = secrets.token_hex(32), secrets.token_hex(32)
    expires_at = utc_text(now + timedelta(seconds=age))
    conn.execute(
        "INSERT INTO sessions VALUES (?, ?, ?, ?)",
        (token_hash(sid), user_id, expires_at, token_hash(csrf)),
    )
    return sid, csrf


def read_session(conn, sid, now):
    if not is_secret(sid):
        return None
    return conn.execute(
        "SELECT s.id_hash, s.user_id, s.expires_at, s.csrf_hash, u.id, u.email, u.role, u.active "
        "FROM sessions s LEFT JOIN users u ON u.id = s.user_id WHERE s.id_hash = ? AND s.expires_at > ?",
        (token_hash(sid), utc_text(now)),
    ).fetchone()


def good_csrf(session, cookie, header, origin, expected_origin):
    return (
        origin == expected_origin and is_secret(cookie) and is_secret(header) and
        compare_digest(cookie, header) and compare_digest(token_hash(header), session["csrf_hash"])
    )


def set_session_cookies(response, sid, csrf, age):
    common = {"max_age": age, "path": "/", "secure": True, "samesite": "lax"}
    response.set_cookie("sid", sid, httponly=True, **common)
    response.set_cookie("csrf_token", csrf, **common)


def clear_session_cookies(response):
    response.delete_cookie("sid", secure=True, httponly=True, samesite="lax")
    response.delete_cookie("csrf_token", secure=True, samesite="lax")
