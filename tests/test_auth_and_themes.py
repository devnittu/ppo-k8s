"""Tests for two-role (Admin / Reviewer) RBAC authentication, direct pod scaling, and PNG assets."""

from unittest.mock import patch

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


def test_login_by_username_and_email_two_roles_only(client):
    res_admin = client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"})
    assert res_admin.status_code == 200
    data = res_admin.json()
    assert data["success"] is True
    assert data["user"]["role_code"] == "admin"
    assert "control_pods" in data["user"]["permissions"]
    assert len(data["token"].split(".")) == 3

    res_email = client.post(
        "/api/auth/login",
        json={"username": "reviewer@autoscaler.local", "password": "Reviewer@2026"},
    )
    assert res_email.status_code == 200
    assert res_email.json()["user"]["username"] == "reviewer"
    assert res_email.json()["user"]["role_code"] == "viewer"

    # Legacy operator account must not exist
    res_op = client.post("/api/auth/login", json={"username": "operator", "password": "Operator@2026"})
    assert res_op.status_code == 401


def test_registration_locked_to_reviewer_only(client):
    weak = client.post(
        "/api/auth/register",
        json={
            "username": "alice",
            "email": "alice@example.com",
            "full_name": "Alice Doe",
            "password": "short",
            "role_code": "viewer",
        },
    )
    assert weak.status_code == 400

    # Cannot self-register as admin or legacy operator
    for forbidden_role in ("admin", "operator"):
        blocked = client.post(
            "/api/auth/register",
            json={
                "username": "alice",
                "email": "alice@example.com",
                "full_name": "Alice Doe",
                "password": "Password123",
                "role_code": forbidden_role,
            },
        )
        assert blocked.status_code == 403

    # Valid reviewer signup succeeds
    ok = client.post(
        "/api/auth/register",
        json={
            "username": "alice",
            "email": "alice@example.com",
            "full_name": "Alice Doe",
            "password": "Password123",
            "role_code": "viewer",
        },
    )
    assert ok.status_code == 201
    token = ok.json()["token"]
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["user"]["role_code"] == "viewer"

    # Duplicate username rejected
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
        r = client.post("/api/auth/login", json={"username": "reviewer", "password": "WrongPassword1"})
        assert r.status_code == 401

    locked = client.post("/api/auth/login", json={"username": "reviewer", "password": "WrongPassword1"})
    assert locked.status_code == 429

    still_locked = client.post("/api/auth/login", json={"username": "reviewer", "password": "Reviewer@2026"})
    assert still_locked.status_code == 429

    admin_tok = client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"}).json()["token"]
    unlock = client.patch(
        "/api/admin/users/reviewer",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"unlock": True},
    )
    assert unlock.status_code == 200

    ok = client.post("/api/auth/login", json={"username": "reviewer", "password": "Reviewer@2026"})
    assert ok.status_code == 200


def test_change_password_revokes_other_sessions_and_logout(client):
    s1 = client.post("/api/auth/login", json={"username": "reviewer", "password": "Reviewer@2026"}).json()["token"]
    s2 = client.post("/api/auth/login", json={"username": "reviewer", "password": "Reviewer@2026"}).json()["token"]

    cp = client.post(
        "/api/auth/change-password",
        headers={"Authorization": f"Bearer {s2}"},
        json={"current_password": "Reviewer@2026", "new_password": "AuditCheck#9021"},
    )
    assert cp.status_code == 200

    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {s1}"}).status_code == 401
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {s2}"}).status_code == 200

    assert client.post("/api/auth/logout", headers={"Authorization": f"Bearer {s2}"}).status_code == 200
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {s2}"}).status_code == 401


def test_rbac_direct_pod_scaling_admin_only(client):
    reviewer_tok = client.post("/api/auth/login", json={"username": "reviewer", "password": "Reviewer@2026"}).json()["token"]
    admin_tok = client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"}).json()["token"]

    # Unauthenticated and Reviewer blocked from direct pod up/down, workload, mode, and admin APIs
    assert client.post("/api/pods/scale", json={"direction": "up"}).status_code == 401
    assert client.post(
        "/api/pods/scale",
        headers={"Authorization": f"Bearer {reviewer_tok}"},
        json={"direction": "up"},
    ).status_code == 403
    assert client.post(
        "/api/pods/auto",
        headers={"Authorization": f"Bearer {reviewer_tok}"},
    ).status_code == 403
    assert client.post(
        "/api/workload",
        headers={"Authorization": f"Bearer {reviewer_tok}"},
        json={"scenario": "spike", "rate": 100, "duration_seconds": 60, "cpu_work_ms": 8.0},
    ).status_code == 403
    assert client.post(
        "/api/mode",
        headers={"Authorization": f"Bearer {reviewer_tok}"},
        json={"mode": "hpa"},
    ).status_code == 403
    assert client.get("/api/admin/users", headers={"Authorization": f"Bearer {reviewer_tok}"}).status_code == 403

    # Admin can execute direct pod scaling up/down & resume auto
    with patch("autoscaler.dashboard_api.requests.post") as mock_post:
        mock_post.return_value.raise_for_status.return_value = None
        mock_post.return_value.json.return_value = {
            "previous_replicas": 1,
            "target_replicas": 2,
            "actual_kubernetes_replicas": 2,
            "scaling_applied": True,
            "manual_override": True,
        }
        up_res = client.post(
            "/api/pods/scale",
            headers={"Authorization": f"Bearer {admin_tok}"},
            json={"direction": "up"},
        )
        assert up_res.status_code == 200
        assert up_res.json()["actual_kubernetes_replicas"] == 2

        auto_res = client.post("/api/pods/auto", headers={"Authorization": f"Bearer {admin_tok}"})
        assert auto_res.status_code == 200

    # Admin user directory rejects legacy operator role
    users_res = client.get("/api/admin/users", headers={"Authorization": f"Bearer {admin_tok}"})
    assert users_res.status_code == 200
    assert {u["username"] for u in users_res.json()} == {"admin", "reviewer"}
    assert client.post(
        "/api/admin/users",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={
            "username": "badop",
            "email": "badop@example.com",
            "full_name": "Bad Operator",
            "password": "Password123",
            "role_code": "operator",
        },
    ).status_code == 422


def test_theme_preferences_lifecycle(client):
    token = client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"}).json()["token"]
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

    tok = client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"}).json()["token"]
    tampered = tok[:-4] + "AAAA"
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {tampered}"}).status_code == 401


def test_static_png_icons_served(client):
    for rel in ("/static/brand-logo.png", "/static/icons/security.png", "/static/icons/arrow-up.png", "/static/icons/arrow-down.png"):
        res = client.get(rel)
        assert res.status_code == 200
        assert res.headers["content-type"].startswith("image/png")


def test_single_port_reverse_proxies(client):
    with patch("autoscaler.dashboard_api.requests.request") as mock_req:
        mock_req.return_value.status_code = 200
        mock_req.return_value.content = b"<html>TaskFlow</html>"
        mock_req.return_value.text = "<html>'/openapi.json'</html>"
        mock_req.return_value.headers = {"content-type": "text/html"}
        target_res = client.get("/target/")
        assert target_res.status_code == 200
        assert b"TaskFlow" in target_res.content

        ctrl_res = client.get("/proxy/controller/docs")
        assert ctrl_res.status_code == 200
        assert b"/proxy/controller/openapi.json" in ctrl_res.content

        mock_req.return_value.text = "<html><head><title>Prometheus</title></head></html>"
        mock_req.return_value.content = mock_req.return_value.text.encode("utf-8")
        prom_ui_redir = client.get("/prom", follow_redirects=False)
        assert prom_ui_redir.status_code == 307
        assert "/prom/graph" in prom_ui_redir.headers["location"]

        prom_ui_res = client.get("/prom/graph")
        assert prom_ui_res.status_code == 200
        assert b"Prometheus" in prom_ui_res.content

    with patch("autoscaler.dashboard_api.requests.get") as mock_get:
        mock_get.return_value.raise_for_status.return_value = None
        mock_get.return_value.json.return_value = {"data": {"activeTargets": [], "result": []}}
        prom_res = client.get("/proxy/prometheus/")
        assert prom_res.status_code == 200
        assert "Prometheus Live Telemetry Inspector" in prom_res.text
