"""
Staff accounts and sign-in (v1.2).

* Every staff member has their own account: username, display name, role and a
  password stored only as a salted PBKDF2-SHA256 hash (never in plain text).
* Roles:  admin - everything, including managing staff accounts
          staff - add / edit / delete documents, see the dashboard and question log
* Signing in returns a random session token (sent as "Authorization: Bearer <token>").
  Only a SHA-256 hash of the token is stored, and sessions expire after SESSION_HOURS.
* After LOGIN_MAX_ATTEMPTS wrong passwords, the account is locked for LOGIN_LOCK_MINUTES.
* When there are no accounts yet, an admin account is created from ADMIN_USERNAME /
  ADMIN_PASSWORD in .env. If that password is the default, it must be changed at first sign-in.

Only Python's standard library is used (hashlib, secrets, hmac).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone

from app import config
from app.database import get_conn, now_iso

PBKDF2_ITERATIONS = 260_000
MIN_PASSWORD_LENGTH = 8
ROLES = ("admin", "staff")
DEFAULT_PASSWORDS = {"admin123", "password", "changeme"}


class AuthError(Exception):
    def __init__(self, message: str, status_code: int = 401):
        super().__init__(message)
        self.status_code = status_code


# --------------------------------------------------------------------------
# Passwords
# --------------------------------------------------------------------------
def hash_password(password: str, iterations: int = PBKDF2_ITERATIONS) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    b64 = lambda b: base64.b64encode(b).decode("ascii")  # noqa: E731
    return f"pbkdf2_sha256${iterations}${b64(salt)}${b64(digest)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algorithm, iterations, salt, digest = stored.split("$")
        if algorithm != "pbkdf2_sha256":
            return False
        expected = base64.b64decode(digest)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), base64.b64decode(salt), int(iterations))
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def check_password_rules(password: str, username: str = "") -> None:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise AuthError(f"The password must have at least {MIN_PASSWORD_LENGTH} characters.", 400)
    if password.lower() in DEFAULT_PASSWORDS or (username and password.lower() == username.lower()):
        raise AuthError("Choose a less obvious password.", 400)


def _normalise_username(username: str) -> str:
    name = (username or "").strip().lower()
    if not (3 <= len(name) <= 32) or not all(ch.isalnum() or ch in "._-" for ch in name):
        raise AuthError("Usernames have 3 to 32 letters, digits, dots, dashes or underscores.", 400)
    return name


# --------------------------------------------------------------------------
# Accounts
# --------------------------------------------------------------------------
PUBLIC_FIELDS = "id, username, display_name, role, active, must_change_password, created_at, last_login_at"


def _public(row) -> dict:
    d = dict(row)
    d["active"] = bool(d["active"])
    d["must_change_password"] = bool(d["must_change_password"])
    return d


def ensure_initial_admin() -> None:
    """Create the first admin account from .env when there are no accounts yet."""
    with get_conn() as conn:
        if conn.execute("SELECT COUNT(*) AS n FROM staff_users").fetchone()["n"]:
            return
        must_change = int(config.ADMIN_PASSWORD.lower() in DEFAULT_PASSWORDS or len(config.ADMIN_PASSWORD) < MIN_PASSWORD_LENGTH)
        conn.execute(
            """INSERT INTO staff_users (username, display_name, password_hash, role, active,
                                        must_change_password, created_at)
               VALUES (?, ?, ?, 'admin', 1, ?, ?)""",
            (config.ADMIN_USERNAME, "Administrator", hash_password(config.ADMIN_PASSWORD), must_change, now_iso()),
        )


def list_users() -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(f"SELECT {PUBLIC_FIELDS} FROM staff_users ORDER BY role, username").fetchall()
    return [_public(r) for r in rows]


def get_user(user_id: int) -> dict:
    with get_conn() as conn:
        row = conn.execute(f"SELECT {PUBLIC_FIELDS} FROM staff_users WHERE id = ?", (user_id,)).fetchone()
    if row is None:
        raise AuthError("Unknown staff account.", 404)
    return _public(row)


def create_user(username: str, display_name: str, password: str, role: str = "staff") -> dict:
    username = _normalise_username(username)
    if role not in ROLES:
        raise AuthError(f"Role must be one of: {', '.join(ROLES)}.", 400)
    check_password_rules(password, username)
    display_name = (display_name or "").strip()[:80] or username
    with get_conn() as conn:
        if conn.execute("SELECT 1 FROM staff_users WHERE username = ?", (username,)).fetchone():
            raise AuthError(f"The username '{username}' is already taken.", 409)
        cur = conn.execute(
            """INSERT INTO staff_users (username, display_name, password_hash, role, active,
                                        must_change_password, created_at)
               VALUES (?, ?, ?, ?, 1, 1, ?)""",
            (username, display_name, hash_password(password), role, now_iso()),
        )
        user_id = cur.lastrowid
    return get_user(user_id)


def _active_admins(conn, excluding: int | None = None) -> int:
    return conn.execute(
        "SELECT COUNT(*) AS n FROM staff_users WHERE role = 'admin' AND active = 1 AND id != ?",
        (excluding or -1,),
    ).fetchone()["n"]


def update_user(user_id: int, display_name: str | None = None, role: str | None = None,
                active: bool | None = None, password: str | None = None) -> dict:
    current = get_user(user_id)
    with get_conn() as conn:
        demoting = (role is not None and role != "admin") or active is False
        if current["role"] == "admin" and current["active"] and demoting and _active_admins(conn, user_id) == 0:
            raise AuthError("There must always be at least one active admin.", 400)
        if display_name is not None:
            conn.execute("UPDATE staff_users SET display_name = ? WHERE id = ?",
                         (display_name.strip()[:80] or current["username"], user_id))
        if role is not None:
            if role not in ROLES:
                raise AuthError(f"Role must be one of: {', '.join(ROLES)}.", 400)
            conn.execute("UPDATE staff_users SET role = ? WHERE id = ?", (role, user_id))
        if active is not None:
            conn.execute("UPDATE staff_users SET active = ? WHERE id = ?", (int(active), user_id))
            if not active:
                conn.execute("DELETE FROM staff_sessions WHERE user_id = ?", (user_id,))
        if password is not None:
            check_password_rules(password, current["username"])
            # An admin reset: the staff member must choose their own password at next sign-in.
            conn.execute("UPDATE staff_users SET password_hash = ?, must_change_password = 1 WHERE id = ?",
                         (hash_password(password), user_id))
            conn.execute("DELETE FROM staff_sessions WHERE user_id = ?", (user_id,))
    return get_user(user_id)


def delete_user(user_id: int, acting_user_id: int) -> None:
    if user_id == acting_user_id:
        raise AuthError("You can't delete your own account.", 400)
    current = get_user(user_id)
    with get_conn() as conn:
        if current["role"] == "admin" and current["active"] and _active_admins(conn, user_id) == 0:
            raise AuthError("There must always be at least one active admin.", 400)
        conn.execute("DELETE FROM staff_sessions WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM staff_users WHERE id = ?", (user_id,))


def change_password(user_id: int, current_password: str, new_password: str) -> dict:
    with get_conn() as conn:
        row = conn.execute("SELECT username, password_hash FROM staff_users WHERE id = ?", (user_id,)).fetchone()
        if row is None or not verify_password(current_password, row["password_hash"]):
            raise AuthError("The current password is not correct.", 400)
        if current_password == new_password:
            raise AuthError("Choose a new password that is different from the current one.", 400)
        check_password_rules(new_password, row["username"])
        conn.execute("UPDATE staff_users SET password_hash = ?, must_change_password = 0 WHERE id = ?",
                     (hash_password(new_password), user_id))
    return get_user(user_id)


# --------------------------------------------------------------------------
# Sign-in, sessions and lockout
# --------------------------------------------------------------------------
_failures: dict[str, list[float]] = {}
_failures_lock = threading.Lock()


def _recent_failures(username: str) -> list[float]:
    window = config.LOGIN_LOCK_MINUTES * 60
    now = time.time()
    with _failures_lock:
        attempts = [t for t in _failures.get(username, []) if now - t < window]
        _failures[username] = attempts
        return list(attempts)


def _record_failure(username: str) -> None:
    with _failures_lock:
        _failures.setdefault(username, []).append(time.time())


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def login(username: str, password: str) -> dict:
    name = (username or "").strip().lower()
    failures = _recent_failures(name)
    if len(failures) >= config.LOGIN_MAX_ATTEMPTS:
        wait = int(config.LOGIN_LOCK_MINUTES * 60 - (time.time() - failures[0])) // 60 + 1
        raise AuthError(f"Too many failed sign-ins. Try again in {wait} minute{'s' if wait != 1 else ''}.", 429)

    with get_conn() as conn:
        row = conn.execute("SELECT * FROM staff_users WHERE username = ?", (name,)).fetchone()
        if row is None or not verify_password(password or "", row["password_hash"]):
            _record_failure(name)
            raise AuthError("Incorrect username or password.", 401)
        if not row["active"]:
            raise AuthError("This account has been deactivated. Ask an admin to re-activate it.", 403)

        token = secrets.token_urlsafe(32)
        created = datetime.now(timezone.utc)
        expires = created + timedelta(hours=config.SESSION_HOURS)
        conn.execute("DELETE FROM staff_sessions WHERE expires_at < ?", (created.isoformat(timespec="seconds"),))
        conn.execute(
            "INSERT INTO staff_sessions (token_hash, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
            (_token_hash(token), row["id"], created.isoformat(timespec="seconds"), expires.isoformat(timespec="seconds")),
        )
        conn.execute("UPDATE staff_users SET last_login_at = ? WHERE id = ?", (now_iso(), row["id"]))
    with _failures_lock:
        _failures.pop(name, None)
    return {"token": token, "expires_at": expires.isoformat(timespec="seconds"), "user": get_user(row["id"])}


def logout(token: str) -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM staff_sessions WHERE token_hash = ?", (_token_hash(token),))


def user_for_token(token: str) -> dict | None:
    if not token:
        return None
    with get_conn() as conn:
        row = conn.execute(
            f"""SELECT {', '.join('u.' + f.strip() for f in PUBLIC_FIELDS.split(','))}, s.expires_at
                FROM staff_sessions s JOIN staff_users u ON u.id = s.user_id
                WHERE s.token_hash = ?""",
            (_token_hash(token),),
        ).fetchone()
    if row is None or not row["active"] or row["expires_at"] < now_iso():
        return None
    user = _public(row)
    user.pop("expires_at", None)
    return user


# The user that scripts get when they authenticate with X-Admin-Key (local development only).
SCRIPT_USER = {"id": 0, "username": "script", "display_name": "Script (X-Admin-Key)", "role": "admin",
               "active": True, "must_change_password": False}
