"""Realistic SQLite-backed authentication, RBAC, session management, and audit logging.

Two-role strict security model for cloud/AWS deployment:
- `admin` (Administrator): Full ID/password control including direct pod scale up/down,
  policy overrides, traffic simulation, user administration, and security audit logs.
- `viewer` (Reviewer - Read-Only): Read-only inspection of live telemetry, charts,
  benchmarks, and cluster health without mutation privileges.

No intermediate operator role is permitted, preventing misuse of cluster resources.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

PBKDF2_ITERATIONS = 260_000
TOKEN_TTL_SECONDS = 8 * 3600
REMEMBER_TTL_SECONDS = 7 * 24 * 3600
MAX_FAILED_ATTEMPTS = 5
LOCKOUT_SECONDS = 60

ROLE_DEFINITIONS: dict[str, dict[str, Any]] = {
    "admin": {
        "label": "Administrator",
        "description": "Full cluster control: direct pod up/down scaling, policy switching, traffic simulation, and user/audit management.",
        "permissions": [
            "view_telemetry",
            "view_benchmarks",
            "control_pods",
            "control_workload",
            "control_mode",
            "configure_app",
            "manage_users",
            "view_audit_logs",
        ],
    },
    "viewer": {
        "label": "Reviewer (Read-Only)",
        "description": "Read-only access to view live telemetry, scaling charts, and benchmarks without cluster control.",
        "permissions": [
            "view_telemetry",
            "view_benchmarks",
        ],
    },
}

USERNAME_RE = re.compile(r"^[a-zA-Z0-9_.-]{3,32}$")
EMAIL_RE = re.compile(r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$")


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


def hash_password(password: str, salt_hex: str | None = None) -> tuple[str, str]:
    """Generate (salt_hex, pbkdf2_hash_hex) using a 16-byte cryptographic random salt."""
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return salt.hex(), digest.hex()


def verify_password(password: str, salt_hex: str, expected_hash_hex: str) -> bool:
    """Verify password against stored salt and hash in constant time."""
    _, computed = hash_password(password, salt_hex)
    return hmac.compare_digest(computed, expected_hash_hex)


def validate_password_strength(password: str, username: str = "") -> str | None:
    """Return an explanatory error string if weak, else None."""
    if len(password) < 8:
        return "Password must be at least 8 characters long."
    if len(password) > 128:
        return "Password must be 128 characters or fewer."
    if not re.search(r"[A-Za-z]", password):
        return "Password must contain at least one letter."
    if not re.search(r"[0-9]", password):
        return "Password must contain at least one number."
    if username and username.lower() in password.lower():
        return "Password cannot contain your username."
    return None


class AuthManager:
    """Thread-safe SQLite authentication & two-role (Admin / Reviewer) RBAC manager."""

    def __init__(self, db_path: Path | str, secret_file: Path | str | None = None) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._ip_failures: dict[str, list[float]] = {}
        self._secret_key = self._load_or_create_secret(secret_file)
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._init_schema()
        self._migrate_remove_operator_role()
        self._seed_initial_accounts()

    def _load_or_create_secret(self, secret_file: Path | str | None) -> bytes:
        env_secret = os.getenv("AUTH_SECRET_KEY")
        if env_secret:
            return env_secret.encode("utf-8")
        path = Path(secret_file) if secret_file else (self.db_path.parent / ".auth_secret")
        if path.exists():
            raw = path.read_text(encoding="utf-8").strip()
            if raw:
                return raw.encode("utf-8")
        generated = secrets.token_hex(32)
        path.write_text(generated, encoding="utf-8")
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
        return generated.encode("utf-8")

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT UNIQUE NOT NULL,
                    email TEXT UNIQUE NOT NULL,
                    full_name TEXT NOT NULL,
                    role_code TEXT NOT NULL CHECK (role_code IN ('admin', 'viewer')),
                    password_salt TEXT NOT NULL,
                    password_hash TEXT NOT NULL,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    theme TEXT NOT NULL DEFAULT 'dark',
                    failed_attempts INTEGER NOT NULL DEFAULT 0,
                    locked_until REAL NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL,
                    last_login_at REAL
                );

                CREATE TABLE IF NOT EXISTS sessions (
                    token_id TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    created_at REAL NOT NULL,
                    expires_at REAL NOT NULL,
                    ip_address TEXT NOT NULL DEFAULT '',
                    user_agent TEXT NOT NULL DEFAULT '',
                    revoked INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS audit_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp REAL NOT NULL,
                    event_type TEXT NOT NULL,
                    username TEXT NOT NULL DEFAULT '',
                    ip_address TEXT NOT NULL DEFAULT '',
                    success INTEGER NOT NULL,
                    details TEXT NOT NULL DEFAULT ''
                );

                CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
                CREATE INDEX IF NOT EXISTS idx_audit_ts ON audit_logs(timestamp DESC);
                """
            )
            self._conn.commit()

    def _migrate_remove_operator_role(self) -> None:
        """Remove legacy operator role/accounts so only admin and viewer (Reviewer) exist."""
        with self._lock:
            table_sql = self._conn.execute(
                "SELECT sql FROM sqlite_master WHERE type='table' AND name='users'"
            ).fetchone()
            self._conn.execute("DELETE FROM users WHERE role_code = 'operator' OR username = 'operator'")
            if table_sql and "'operator'" in (table_sql["sql"] or ""):
                self._conn.execute("PRAGMA foreign_keys = OFF")
                self._conn.executescript(
                    """
                    CREATE TABLE users_new (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        username TEXT UNIQUE NOT NULL,
                        email TEXT UNIQUE NOT NULL,
                        full_name TEXT NOT NULL,
                        role_code TEXT NOT NULL CHECK (role_code IN ('admin', 'viewer')),
                        password_salt TEXT NOT NULL,
                        password_hash TEXT NOT NULL,
                        is_active INTEGER NOT NULL DEFAULT 1,
                        theme TEXT NOT NULL DEFAULT 'dark',
                        failed_attempts INTEGER NOT NULL DEFAULT 0,
                        locked_until REAL NOT NULL DEFAULT 0,
                        created_at REAL NOT NULL,
                        last_login_at REAL
                    );
                    INSERT INTO users_new
                    SELECT id, username, email, full_name,
                           CASE WHEN role_code IN ('admin', 'viewer') THEN role_code ELSE 'viewer' END,
                           password_salt, password_hash, is_active, theme, failed_attempts, locked_until,
                           created_at, last_login_at
                    FROM users;
                    DROP TABLE users;
                    ALTER TABLE users_new RENAME TO users;
                    """
                )
                self._conn.execute("PRAGMA foreign_keys = ON")
            self._conn.commit()

    def _seed_initial_accounts(self) -> None:
        with self._lock:
            row = self._conn.execute("SELECT COUNT(*) AS cnt FROM users").fetchone()
            if row and row["cnt"] > 0:
                return
            now = time.time()
            admin_user = os.getenv("ADMIN_USERNAME", "admin").strip().lower() or "admin"
            admin_pass = os.getenv("ADMIN_PASSWORD", "Admin@2026")
            admin_email = os.getenv("ADMIN_EMAIL", "admin@autoscaler.local")
            defaults = [
                (admin_user, admin_email, "System Administrator", "admin", admin_pass, "dark"),
                ("reviewer", "reviewer@autoscaler.local", "Faculty Reviewer", "viewer", "Reviewer@2026", "light"),
            ]
            for username, email, full_name, role_code, raw_pw, theme in defaults:
                salt, pw_hash = hash_password(raw_pw)
                self._conn.execute(
                    """
                    INSERT INTO users (
                        username, email, full_name, role_code, password_salt, password_hash,
                        is_active, theme, failed_attempts, locked_until, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, 1, ?, 0, 0, ?)
                    """,
                    (username, email, full_name, role_code, salt, pw_hash, theme, now),
                )
            self._conn.commit()
            self.log_event("SYSTEM_BOOTSTRAP", "system", "127.0.0.1", True, "Initialized Admin and Read-Only Reviewer accounts.")

    def _serialize_user(self, row: sqlite3.Row) -> dict[str, Any]:
        role_code = row["role_code"]
        role_meta = ROLE_DEFINITIONS.get(role_code, ROLE_DEFINITIONS["viewer"])
        words = [w for w in str(row["full_name"]).split() if w]
        initials = "".join(w[0].upper() for w in words[:2]) or row["username"][:2].upper()
        return {
            "id": row["id"],
            "username": row["username"],
            "email": row["email"],
            "name": row["full_name"],
            "full_name": row["full_name"],
            "initials": initials,
            "role": role_meta["label"],
            "role_code": role_code,
            "description": role_meta["description"],
            "permissions": list(role_meta["permissions"]),
            "theme": row["theme"],
            "is_active": bool(row["is_active"]),
            "locked_until": float(row["locked_until"] or 0),
            "created_at": row["created_at"],
            "last_login_at": row["last_login_at"],
        }

    def log_event(self, event_type: str, username: str, ip_address: str, success: bool, details: str = "") -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO audit_logs (timestamp, event_type, username, ip_address, success, details) VALUES (?, ?, ?, ?, ?, ?)",
                (time.time(), event_type, username, ip_address or "unknown", 1 if success else 0, details),
            )
            self._conn.commit()

    def _issue_jwt(self, user: dict[str, Any], token_id: str, iat: int, exp: int) -> str:
        header = _b64url_encode(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode("utf-8"))
        payload = _b64url_encode(
            json.dumps(
                {
                    "sub": user["username"],
                    "uid": user["id"],
                    "role": user["role_code"],
                    "jti": token_id,
                    "iat": iat,
                    "exp": exp,
                },
                separators=(",", ":"),
            ).encode("utf-8")
        )
        signing_input = f"{header}.{payload}".encode("ascii")
        signature = hmac.new(self._secret_key, signing_input, hashlib.sha256).digest()
        return f"{header}.{payload}.{_b64url_encode(signature)}"

    def _decode_jwt(self, token: str) -> dict[str, Any] | None:
        parts = token.strip().split(".")
        if len(parts) != 3:
            return None
        header_b64, payload_b64, sig_b64 = parts
        signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
        expected_sig = hmac.new(self._secret_key, signing_input, hashlib.sha256).digest()
        try:
            actual_sig = _b64url_decode(sig_b64)
            if not hmac.compare_digest(expected_sig, actual_sig):
                return None
            payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
        except Exception:
            return None
        if not isinstance(payload, dict):
            return None
        if int(payload.get("exp", 0)) <= int(time.time()):
            return None
        return payload

    def _record_ip_failure(self, ip_address: str) -> bool:
        now = time.time()
        window = [ts for ts in self._ip_failures.get(ip_address, []) if now - ts < 60.0]
        window.append(now)
        self._ip_failures[ip_address] = window
        return len(window) > 15

    def _is_ip_rate_limited(self, ip_address: str) -> bool:
        now = time.time()
        window = [ts for ts in self._ip_failures.get(ip_address, []) if now - ts < 60.0]
        self._ip_failures[ip_address] = window
        return len(window) >= 15

    def authenticate(
        self,
        identifier: str,
        password: str,
        ip_address: str = "127.0.0.1",
        user_agent: str = "",
        remember_me: bool = False,
    ) -> tuple[int, dict[str, Any]]:
        """Authenticate by username or email. Returns (http_status, payload_or_error)."""
        ident = identifier.strip().lower()
        now = time.time()

        if self._is_ip_rate_limited(ip_address):
            self.log_event("LOGIN_RATE_LIMITED", ident, ip_address, False, "Too many failed login attempts from IP.")
            return 429, {"detail": "Too many failed attempts from your network address. Wait 60 seconds and try again."}

        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM users WHERE lower(username) = ? OR lower(email) = ?",
                (ident, ident),
            ).fetchone()

            if not row:
                self._record_ip_failure(ip_address)
                self.log_event("LOGIN_FAILED", ident, ip_address, False, "Unknown username or email.")
                return 401, {"detail": "Invalid username/email or password."}

            if not row["is_active"]:
                self.log_event("LOGIN_DISABLED", row["username"], ip_address, False, "Account disabled by administrator.")
                return 403, {"detail": "This account has been deactivated by an administrator."}

            locked_until = float(row["locked_until"] or 0)
            if locked_until > now:
                remaining = max(1, int(locked_until - now))
                self.log_event("LOGIN_LOCKED", row["username"], ip_address, False, f"Blocked during {remaining}s lockout.")
                return 429, {"detail": f"Account temporarily locked after repeated failures. Try again in {remaining}s."}

            if not verify_password(password, row["password_salt"], row["password_hash"]):
                self._record_ip_failure(ip_address)
                attempts = int(row["failed_attempts"] or 0) + 1
                new_lock = now + LOCKOUT_SECONDS if attempts >= MAX_FAILED_ATTEMPTS else 0.0
                self._conn.execute(
                    "UPDATE users SET failed_attempts = ?, locked_until = ? WHERE id = ?",
                    (attempts, new_lock, row["id"]),
                )
                self._conn.commit()
                if new_lock > 0:
                    self.log_event(
                        "ACCOUNT_LOCKED",
                        row["username"],
                        ip_address,
                        False,
                        f"Locked for {LOCKOUT_SECONDS}s after {attempts} consecutive failed logins.",
                    )
                    return 429, {
                        "detail": f"Too many failed login attempts. Account locked for {LOCKOUT_SECONDS} seconds."
                    }
                remaining_tries = MAX_FAILED_ATTEMPTS - attempts
                self.log_event(
                    "LOGIN_FAILED",
                    row["username"],
                    ip_address,
                    False,
                    f"Incorrect password ({attempts}/{MAX_FAILED_ATTEMPTS}).",
                )
                return 401, {
                    "detail": f"Invalid username/email or password ({remaining_tries} attempts remaining before lockout)."
                }

            self._ip_failures.pop(ip_address, None)
            self._conn.execute(
                "UPDATE users SET failed_attempts = 0, locked_until = 0, last_login_at = ? WHERE id = ?",
                (now, row["id"]),
            )
            ttl = REMEMBER_TTL_SECONDS if remember_me else TOKEN_TTL_SECONDS
            iat = int(now)
            exp = iat + ttl
            token_id = secrets.token_hex(16)
            self._conn.execute(
                """
                INSERT INTO sessions (token_id, user_id, created_at, expires_at, ip_address, user_agent, revoked)
                VALUES (?, ?, ?, ?, ?, ?, 0)
                """,
                (token_id, row["id"], now, float(exp), ip_address, (user_agent or "")[:200]),
            )
            self._conn.commit()

            refreshed = self._conn.execute("SELECT * FROM users WHERE id = ?", (row["id"],)).fetchone()
            user_data = self._serialize_user(refreshed)
            token = self._issue_jwt(user_data, token_id, iat, exp)
            self.log_event("LOGIN_SUCCESS", row["username"], ip_address, True, f"Signed in as {user_data['role']}.")
            return 200, {
                "success": True,
                "token": token,
                "expires_at": exp,
                "user": user_data,
                "message": f"Signed in as {user_data['full_name']}.",
            }

    def register_user(
        self,
        username: str,
        email: str,
        full_name: str,
        password: str,
        requested_role: str = "viewer",
        ip_address: str = "127.0.0.1",
        allow_admin: bool = False,
    ) -> tuple[int, dict[str, Any]]:
        """Register a user. Self-registration is strictly locked to Read-Only Reviewer (`viewer`)."""
        clean_user = username.strip().lower()
        clean_email = email.strip().lower()
        clean_name = " ".join(full_name.strip().split())

        if not USERNAME_RE.match(clean_user):
            return 400, {"detail": "Username must be 3-32 characters (letters, numbers, ., _, -)."}
        if not EMAIL_RE.match(clean_email):
            return 400, {"detail": "Please provide a valid email address."}
        if len(clean_name) < 2 or len(clean_name) > 80:
            return 400, {"detail": "Full name must be between 2 and 80 characters."}

        pw_error = validate_password_strength(password, clean_user)
        if pw_error:
            return 400, {"detail": pw_error}

        allowed_roles = ("admin", "viewer") if allow_admin else ("viewer",)
        if requested_role not in allowed_roles:
            return 403, {"detail": "Self-registration is strictly limited to Reviewer (Read-Only) accounts. Only Administrators can manage cluster controls."}

        salt, pw_hash = hash_password(password)
        now = time.time()
        with self._lock:
            existing = self._conn.execute(
                "SELECT username, email FROM users WHERE lower(username) = ? OR lower(email) = ?",
                (clean_user, clean_email),
            ).fetchone()
            if existing:
                if existing["username"].lower() == clean_user:
                    return 409, {"detail": "That username is already registered."}
                return 409, {"detail": "That email address is already associated with an account."}

            self._conn.execute(
                """
                INSERT INTO users (
                    username, email, full_name, role_code, password_salt, password_hash,
                    is_active, theme, failed_attempts, locked_until, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, 1, 'dark', 0, 0, ?)
                """,
                (clean_user, clean_email, clean_name, requested_role, salt, pw_hash, now),
            )
            self._conn.commit()
            row = self._conn.execute("SELECT * FROM users WHERE username = ?", (clean_user,)).fetchone()
            user_data = self._serialize_user(row)

        self.log_event("USER_REGISTERED", clean_user, ip_address, True, f"Account created with role '{requested_role}'.")
        return 201, {"success": True, "user": user_data}

    def verify_token(self, token: str) -> dict[str, Any] | None:
        """Verify JWT signature, expiry, session revocation state, and active user status."""
        payload = self._decode_jwt(token)
        if not payload:
            return None
        token_id = str(payload.get("jti", ""))
        user_id = payload.get("uid")
        if not token_id or user_id is None:
            return None

        now = time.time()
        with self._lock:
            row = self._conn.execute(
                """
                SELECT u.*, s.expires_at AS session_exp, s.revoked AS session_revoked
                FROM sessions s
                JOIN users u ON u.id = s.user_id
                WHERE s.token_id = ? AND s.user_id = ?
                """,
                (token_id, user_id),
            ).fetchone()
            if not row:
                return None
            if row["session_revoked"] or float(row["session_exp"]) <= now:
                return None
            if not row["is_active"]:
                return None
            user = self._serialize_user(row)
            user["token_id"] = token_id
            user["authenticated"] = True
            user["session_expires_at"] = float(row["session_exp"])
            return user

    def logout_token(self, token: str, ip_address: str = "127.0.0.1") -> None:
        payload = self._decode_jwt(token)
        if not payload:
            return
        token_id = str(payload.get("jti", ""))
        username = str(payload.get("sub", ""))
        with self._lock:
            self._conn.execute("UPDATE sessions SET revoked = 1 WHERE token_id = ?", (token_id,))
            self._conn.commit()
        if username:
            self.log_event("LOGOUT", username, ip_address, True, "User signed out and revoked token.")

    def update_theme(self, username: str, theme: str) -> None:
        with self._lock:
            self._conn.execute("UPDATE users SET theme = ? WHERE username = ?", (theme, username))
            self._conn.commit()

    def change_password(
        self,
        username: str,
        current_password: str,
        new_password: str,
        current_token_id: str,
        ip_address: str = "127.0.0.1",
    ) -> tuple[int, dict[str, Any]]:
        pw_error = validate_password_strength(new_password, username)
        if pw_error:
            return 400, {"detail": pw_error}

        with self._lock:
            row = self._conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
            if not row or not verify_password(current_password, row["password_salt"], row["password_hash"]):
                self.log_event("PASSWORD_CHANGE_FAILED", username, ip_address, False, "Current password mismatch.")
                return 401, {"detail": "Current password is incorrect."}

            salt, pw_hash = hash_password(new_password)
            self._conn.execute(
                "UPDATE users SET password_salt = ?, password_hash = ? WHERE id = ?",
                (salt, pw_hash, row["id"]),
            )
            self._conn.execute(
                "UPDATE sessions SET revoked = 1 WHERE user_id = ? AND token_id != ?",
                (row["id"], current_token_id),
            )
            self._conn.commit()

        self.log_event("PASSWORD_CHANGED", username, ip_address, True, "Password updated and other sessions invalidated.")
        return 200, {"success": True, "message": "Password updated successfully. Other active sessions were signed out."}

    def list_user_sessions(self, user_id: int, current_token_id: str) -> list[dict[str, Any]]:
        now = time.time()
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT token_id, created_at, expires_at, ip_address, user_agent
                FROM sessions
                WHERE user_id = ? AND revoked = 0 AND expires_at > ?
                ORDER BY created_at DESC
                """,
                (user_id, now),
            ).fetchall()
            return [
                {
                    "token_id": r["token_id"],
                    "created_at": r["created_at"],
                    "expires_at": r["expires_at"],
                    "ip_address": r["ip_address"],
                    "user_agent": r["user_agent"],
                    "is_current": r["token_id"] == current_token_id,
                }
                for r in rows
            ]

    def revoke_user_session(self, user_id: int, token_id: str, username: str, ip_address: str) -> bool:
        with self._lock:
            cur = self._conn.execute(
                "UPDATE sessions SET revoked = 1 WHERE token_id = ? AND user_id = ? AND revoked = 0",
                (token_id, user_id),
            )
            self._conn.commit()
            changed = cur.rowcount > 0
        if changed:
            self.log_event("SESSION_REVOKED", username, ip_address, True, f"Revoked session {token_id[:8]}.")
        return changed

    def list_all_users(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM users ORDER BY id ASC").fetchall()
            return [self._serialize_user(r) for r in rows]

    def admin_update_user(
        self,
        actor_username: str,
        target_username: str,
        role_code: str | None = None,
        is_active: bool | None = None,
        unlock: bool = False,
        ip_address: str = "127.0.0.1",
    ) -> tuple[int, dict[str, Any]]:
        if role_code is not None and role_code not in ROLE_DEFINITIONS:
            return 400, {"detail": "Invalid role code. Allowed roles: admin, viewer."}
        if actor_username == target_username and (is_active is False or (role_code and role_code != "admin")):
            return 400, {"detail": "Administrators cannot deactivate or demote their own active account."}

        with self._lock:
            row = self._conn.execute("SELECT * FROM users WHERE username = ?", (target_username,)).fetchone()
            if not row:
                return 404, {"detail": "User not found."}

            new_role = role_code if role_code is not None else row["role_code"]
            new_active = (1 if is_active else 0) if is_active is not None else row["is_active"]
            new_failed = 0 if unlock else row["failed_attempts"]
            new_locked = 0.0 if unlock else row["locked_until"]

            self._conn.execute(
                "UPDATE users SET role_code = ?, is_active = ?, failed_attempts = ?, locked_until = ? WHERE id = ?",
                (new_role, new_active, new_failed, new_locked, row["id"]),
            )
            if is_active is False:
                self._conn.execute("UPDATE sessions SET revoked = 1 WHERE user_id = ?", (row["id"],))
            self._conn.commit()
            updated = self._conn.execute("SELECT * FROM users WHERE id = ?", (row["id"],)).fetchone()
            user_data = self._serialize_user(updated)

        self.log_event(
            "ADMIN_USER_UPDATED",
            actor_username,
            ip_address,
            True,
            f"Updated {target_username}: role={new_role}, active={bool(new_active)}, unlock={unlock}",
        )
        return 200, {"success": True, "user": user_data}

    def admin_delete_user(
        self,
        actor_username: str,
        target_username: str,
        ip_address: str = "127.0.0.1",
    ) -> tuple[int, dict[str, Any]]:
        if actor_username == target_username:
            return 400, {"detail": "You cannot delete your own account."}
        with self._lock:
            cur = self._conn.execute("DELETE FROM users WHERE username = ?", (target_username,))
            self._conn.commit()
            if cur.rowcount == 0:
                return 404, {"detail": "User not found."}
        self.log_event("ADMIN_USER_DELETED", actor_username, ip_address, True, f"Deleted account '{target_username}'.")
        return 200, {"success": True, "message": f"User '{target_username}' deleted."}

    def list_audit_logs(self, limit: int = 80) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, timestamp, event_type, username, ip_address, success, details FROM audit_logs ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [
                {
                    "id": r["id"],
                    "timestamp": r["timestamp"],
                    "event_type": r["event_type"],
                    "username": r["username"],
                    "ip_address": r["ip_address"],
                    "success": bool(r["success"]),
                    "details": r["details"],
                }
                for r in rows
            ]
