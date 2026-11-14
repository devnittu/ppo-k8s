"""Tests for User Authentication, Role-Based Access Control, and Theme Preferences."""

import pytest
from fastapi.testclient import TestClient
from autoscaler.dashboard_api import app, USERS_DB, ACTIVE_SESSIONS


@pytest.fixture
def client():
    return TestClient(app)


def test_login_success_admin(client):
    res = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    assert res.status_code == 200
    data = res.json()
    assert data["success"] is True
    assert "token" in data
    assert data["user"]["role"] == "Administrator"
    assert data["user"]["username"] == "admin"


def test_login_success_evaluator(client):
    res = client.post("/api/auth/login", json={"username": "evaluator", "password": "evaluator123"})
    assert res.status_code == 200
    data = res.json()
    assert data["success"] is True
    assert data["user"]["role_code"] == "evaluator"
    assert "view_telemetry" in data["user"]["permissions"]


def test_login_invalid_credentials(client):
    res = client.post("/api/auth/login", json={"username": "admin", "password": "wrongpassword"})
    assert res.status_code == 401
    assert "Invalid username or password" in res.json()["detail"]


def test_get_auth_me_with_token(client):
    login_res = client.post("/api/auth/login", json={"username": "operator", "password": "operator123"})
    token = login_res.json()["token"]

    me_res = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me_res.status_code == 200
    user = me_res.json()["user"]
    assert user["username"] == "operator"
    assert user["role_code"] == "operator"


def test_list_available_users(client):
    res = client.get("/api/auth/users")
    assert res.status_code == 200
    users = res.json()
    usernames = [u["username"] for u in users]
    assert "admin" in usernames
    assert "operator" in usernames
    assert "evaluator" in usernames
    assert "nitin" in usernames


def test_theme_preferences_lifecycle(client):
    # 1. Login as nitin
    login_res = client.post("/api/auth/login", json={"username": "nitin", "password": "nitin123"})
    token = login_res.json()["token"]

    # 2. Update theme to 'nord'
    pref_res = client.post(
        "/api/user/preferences",
        headers={"Authorization": f"Bearer {token}"},
        json={"theme": "nord", "auto_refresh": True, "refresh_interval_ms": 1000}
    )
    assert pref_res.status_code == 200
    assert pref_res.json()["preferences"]["theme"] == "nord"

    # 3. Verify get preferences reflects update
    get_res = client.get("/api/user/preferences", headers={"Authorization": f"Bearer {token}"})
    assert get_res.status_code == 200
    assert get_res.json()["theme"] == "nord"


def test_evaluator_role_blocked_from_workload_dispatch(client):
    # Evaluator has read-only permissions
    login_res = client.post("/api/auth/login", json={"username": "evaluator", "password": "evaluator123"})
    token = login_res.json()["token"]

    wl_res = client.post(
        "/api/workload",
        headers={"Authorization": f"Bearer {token}"},
        json={"scenario": "spike", "rate": 100, "duration_seconds": 60, "cpu_work_ms": 8.0}
    )
    assert wl_res.status_code == 403
    assert "read-only privileges" in wl_res.json()["detail"]


def test_logout(client):
    login_res = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    token = login_res.json()["token"]
    assert token in ACTIVE_SESSIONS

    logout_res = client.post("/api/auth/logout", headers={"Authorization": f"Bearer {token}"})
    assert logout_res.status_code == 200
    assert token not in ACTIVE_SESSIONS


def test_unauthenticated_requests_rejected(client):
    # 1. Missing token on /api/auth/me returns 401
    assert client.get("/api/auth/me").status_code == 401

    # 2. Invalid token on /api/auth/me returns 401
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer bad-token"}).status_code == 401

    # 3. Missing token on /api/workload returns 401
    assert client.post("/api/workload", json={"scenario": "spike"}).status_code == 401

    # 4. Missing token on /api/mode returns 401
    assert client.post("/api/mode", json={"mode": "ppo_only"}).status_code == 401

    # 5. Missing token on /api/user/preferences returns 401
    assert client.post("/api/user/preferences", json={"theme": "nord"}).status_code == 401

