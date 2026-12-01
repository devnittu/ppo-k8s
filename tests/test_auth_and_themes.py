"""Tests for realistic SQLite-backed authentication, RBAC, sessions, audit logs, and PNG assets."""

import pytest
from fastapi.testclient import TestClient

import autoscaler.dashboard_api as dashboard_api
from autoscaler.auth import AuthManager, hash_password, verify_password


@pytest.fixture
def client(tmp_path, monkeypatch):
    manager = AuthManager(
        db_path=tmp_path / "test_auth.db",
        secret_file=tmp_path / ".test_secret",
    )
    monkeypatch.setattr(dashboard_api, "auth_manager", manager)
    return TestClient(dashboard_api.app)


def test_pbkdf2_salted_hashing():
    salt1, hash1 = hash_password("StrongPass123")
    salt2, hash2 = hash_password("StrongPass123")
    assert salt1 != salt2
    assert hash1 != hash2
    assert verify_password("StrongPass123", salt1, hash1) is True
    assert verify_password("WrongPass123", salt1, hash1) is False


def test_login_by_username_and_email(client):
    res_user = client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"})
    assert res_user.status_code == 200
    data = res_user.json()
    assert data["success"] is True
    assert data["user"]["role_code"] == "admin"
    assert len(data["token"].split(".")) == 3  # HS256 JWT format

    res_email = client.post("/api/auth/login", json={"username": "operator@autoscaler.local", "password": "Operator@2026"})
    assert res_email.status_code == 200
    assert res_email.json()["user"]["username"] == "operator"


def test_registration_and_privilege_escalation_blocked(client):
    # Weak password rejected
    weak = client.post(
        "/api/auth/register",
        json={
            "username": "alice",
            "email": "alice@example.com",
            "full_name": "Alice Doe",
            "password": "short",
            "role_code": "operator",
        },
    )
    assert weak.status_code == 400

    # Cannot self-register as admin
    admin_reg = client.post(
        "/api/auth/register",
        json={
            "username": "alice",
            "email": "alice@example.com",
            "full_name": "Alice Doe",
            "password": "Password123",
            "role_code": "admin",
        },
    )
    assert admin_reg.status_code == 403

    # Valid registration creates user and logs in immediately
    ok = client.post(
        "/api/auth/register",
        json={
            "username": "alice",
            "email": "alice@example.com",
            "full_name": "Alice Doe",
            "password": "Password123",
            "role_code": "operator",
        },
    )
    assert ok.status_code == 201
    token = ok.json()["token"]
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["user"]["username"] == "alice"

    # Duplicate username rejected with 409
    dup = client.post(
        "/api/auth/register",
        json={
            "username": "alice",
            "email": "other@example.com",
            "full_name": "Alice Clone",
            "password": "Password123",
            "role_code": "viewer",
        },
    )
    assert dup.status_code == 409


def test_brute_force_lockout_and_admin_unlock(client):
    for _ in range(4):
        r = client.post("/api/auth/login", json={"username": "operator", "password": "WrongPassword1"})
        assert r.status_code == 401

    locked = client.post("/api/auth/login", json={"username": "operator", "password": "WrongPassword1"})
    assert locked.status_code == 429
    assert "locked" in locked.json()["detail"].lower()

    # Even right password fails while locked
    still_locked = client.post("/api/auth/login", json={"username": "operator", "password": "Operator@2026"})
    assert still_locked.status_code == 429

    # Admin unlocks operator
    admin_tok = client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"}).json()["token"]
    unlock = client.patch(
        "/api/admin/users/operator",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"unlock": True},
    )
    assert unlock.status_code == 200

    # Now valid login succeeds again
    ok = client.post("/api/auth/login", json={"username": "operator", "password": "Operator@2026"})
    assert ok.status_code == 200


def test_change_password_revokes_other_sessions_and_logout(client):
    s1 = client.post("/api/auth/login", json={"username": "operator", "password": "Operator@2026"}).json()["token"]
    s2 = client.post("/api/auth/login", json={"username": "operator", "password": "Operator@2026"}).json()["token"]

    cp = client.post(
        "/api/auth/change-password",
        headers={"Authorization": f"Bearer {s2}"},
        json={"current_password": "Operator@2026", "new_password": "ClusterOps#9021"},
    )
    assert cp.status_code == 200

    # Previous session s1 was revoked
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {s1}"}).status_code == 401
    # Current session s2 remains active
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {s2}"}).status_code == 200

    # Logout revokes s2
    assert client.post("/api/auth/logout", headers={"Authorization": f"Bearer {s2}"}).status_code == 200
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {s2}"}).status_code == 401


def test_rbac_permissions_and_admin_endpoints(client):
    reviewer_tok = client.post("/api/auth/login", json={"username": "reviewer", "password": "Reviewer@2026"}).json()["token"]
    admin_tok = client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"}).json()["token"]

    # Viewer cannot dispatch workload or switch mode or access admin users
    wl = client.post(
        "/api/workload",
        headers={"Authorization": f"Bearer {reviewer_tok}"},
        json={"scenario": "spike", "rate": 100, "duration_seconds": 60, "cpu_work_ms": 8.0},
    )
    assert wl.status_code == 403
    mode = client.post(
        "/api/mode",
        headers={"Authorization": f"Bearer {reviewer_tok}"},
        json={"mode": "hpa"},
    )
    assert mode.status_code == 403
    assert client.get("/api/admin/users", headers={"Authorization": f"Bearer {reviewer_tok}"}).status_code == 403

    # Admin can view users and audit logs
    users_res = client.get("/api/admin/users", headers={"Authorization": f"Bearer {admin_tok}"})
    assert users_res.status_code == 200
    assert {u["username"] for u in users_res.json()} >= {"admin", "operator", "reviewer"}

    logs_res = client.get("/api/admin/audit-logs", headers={"Authorization": f"Bearer {admin_tok}"})
    assert logs_res.status_code == 200
    assert len(logs_res.json()) > 0


def test_theme_preferences_lifecycle(client):
    token = client.post("/api/auth/login", json={"username": "operator", "password": "Operator@2026"}).json()["token"]
    pref_res = client.post(
        "/api/user/preferences",
        headers={"Authorization": f"Bearer {token}"},
        json={"theme": "nord", "auto_refresh": True, "refresh_interval_ms": 1000},
    )
    assert pref_res.status_code == 200
    assert pref_res.json()["preferences"]["theme"] == "nord"

    get_res = client.get("/api/user/preferences", headers={"Authorization": f"Bearer {token}"})
    assert get_res.status_code == 200
    assert get_res.json()["theme"] == "nord"


def test_unauthenticated_and_tampered_requests_rejected(client):
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/state").status_code == 401
    assert client.get("/api/comparison").status_code == 401
    assert client.get("/api/admin/users").status_code == 401
    assert client.post("/api/workload", json={"scenario": "spike"}).status_code == 401
    assert client.post("/api/mode", json={"mode": "ppo_only"}).status_code == 401
    assert client.post("/api/user/preferences", json={"theme": "nord"}).status_code == 401

    # Tampered JWT signature rejected
    tok = client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"}).json()["token"]
    tampered = tok[:-4] + "AAAA"
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {tampered}"}).status_code == 401


def test_static_png_icons_served(client):
    logo = client.get("/static/brand-logo.png")
    assert logo.status_code == 200
    assert logo.headers["content-type"].startswith("image/png")

    icon = client.get("/static/icons/security.png")
    assert icon.status_code == 200
    assert icon.headers["content-type"].startswith("image/png")
