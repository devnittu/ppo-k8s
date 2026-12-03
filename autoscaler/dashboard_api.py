"""Live dashboard API connecting the web interface to controller, target app, and research studies.

Features:
 - Realistic SQLite-backed authentication (PBKDF2 salted hashing, signed HS256 tokens, session revocation, lockout)
 - Multi-user registration and Administrator RBAC user/audit management
 - Theme customization persistence per user (dark, light, nord, terminal)
 - Real-time telemetry bridge between Prometheus, PPO Controller, and Web UI
 - Static PNG icon assets served under /static
"""

import csv
import html
import json
import os
import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Optional

import requests
from fastapi import FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from autoscaler.auth import AuthManager

ROOT_DIR = Path(__file__).resolve().parents[1]
TARGET_URL = os.getenv("TARGET_URL", "http://127.0.0.1:8001")
TARGET_PUBLIC_URL = os.getenv("TARGET_PUBLIC_URL", "")
CONTROLLER_URL = os.getenv("CONTROLLER_URL", "http://127.0.0.1:8003")
PROMETHEUS_URL = os.getenv("PROMETHEUS_URL", "http://127.0.0.1:9090")
RESULTS_DIR = Path(os.getenv("RESULTS_DIR", ROOT_DIR / "results"))
AUTH_DB_PATH = Path(os.getenv("AUTH_DB_PATH", ROOT_DIR / "data" / "auth.db"))

WEB = Path(os.getenv("WEB_PATH", ROOT_DIR / "web" / "live.html"))
if not WEB.exists() and Path("/app/web/live.html").exists():
    WEB = Path("/app/web/live.html")

STATIC_DIR = WEB.parent / "static"

app = FastAPI(title="Autoscaling Live Dashboard", version="3.0.0")
if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

auth_manager = AuthManager(AUTH_DB_PATH)

workload_thread: threading.Thread | None = None
workload_stop = threading.Event()
workload_state: dict[str, object] = {"running": False, "scenario": None, "rate": 0}
WORKLOAD_MAX_WORKERS = 600
current_mode: str = "forecasting_ppo"


class LoginRequest(BaseModel):
    username: str
    password: str
    remember_me: bool = False


class RegisterRequest(BaseModel):
    username: str
    email: str
    full_name: str
    password: str
    role_code: str = Field(default="viewer")


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str


class AdminCreateUserRequest(BaseModel):
    username: str
    email: str
    full_name: str
    password: str
    role_code: str = Field(default="viewer", pattern="^(admin|viewer)$")


class AdminUpdateUserRequest(BaseModel):
    role_code: Optional[str] = Field(default=None, pattern="^(admin|viewer)$")
    is_active: Optional[bool] = None
    unlock: bool = False


class DirectScaleRequest(BaseModel):
    direction: str = Field(pattern="^(up|down|set)$")
    replicas: Optional[int] = Field(default=None, ge=1, le=20)


class PreferencesRequest(BaseModel):
    theme: str = Field(default="dark", pattern="^(dark|light|nord|terminal)$")
    auto_refresh: bool = True
    refresh_interval_ms: int = Field(default=1000, ge=500, le=5000)


class WorkloadRequest(BaseModel):
    scenario: str = Field(pattern="^(steady|spike|ramp|periodic)$")
    rate: int | None = Field(default=None, ge=1, le=1000)
    duration_seconds: int = Field(default=120, ge=1, le=3600)
    cpu_work_ms: float = Field(default=25, ge=0, le=500)


class ModeRequest(BaseModel):
    mode: str = Field(pattern="^(forecasting_ppo|ppo_only|hpa)$")


def _client_ip(req: Optional[Request]) -> str:
    if req is None:
        return "127.0.0.1"
    fwd = req.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()
    return req.client.host if req.client else "127.0.0.1"


def _extract_bearer(authorization: Optional[str]) -> str | None:
    if not authorization:
        return None
    parts = authorization.strip().split(" ")
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1].strip()
    if len(parts) == 1:
        return parts[0].strip()
    return None


def _get_current_user(authorization: Optional[str] = Header(None)) -> dict:
    """Verify Bearer JWT token against SQLite session table and active user state."""
    token = _extract_bearer(authorization)
    if token:
        user = auth_manager.verify_token(token)
        if user:
            return user
    raise HTTPException(
        status_code=401,
        detail="Authentication required. Please sign in with valid credentials.",
    )


def _require_permission(user: dict, permission: str, reason: str) -> None:
    if permission not in user.get("permissions", []):
        raise HTTPException(status_code=403, detail=reason)


# ─── AUTHENTICATION & SECURITY ROUTES ──────────────────────────────────────────

@app.post("/api/auth/login")
def login(payload: LoginRequest, request: Request) -> dict:
    status_code, result = auth_manager.authenticate(
        identifier=payload.username,
        password=payload.password,
        ip_address=_client_ip(request),
        user_agent=request.headers.get("user-agent", ""),
        remember_me=payload.remember_me,
    )
    if status_code != 200:
        raise HTTPException(status_code=status_code, detail=result["detail"])
    return result


@app.post("/api/auth/register", status_code=201)
def register(payload: RegisterRequest, request: Request) -> dict:
    ip = _client_ip(request)
    status_code, reg_result = auth_manager.register_user(
        username=payload.username,
        email=payload.email,
        full_name=payload.full_name,
        password=payload.password,
        requested_role=payload.role_code,
        ip_address=ip,
        allow_admin=False,
    )
    if status_code != 201:
        raise HTTPException(status_code=status_code, detail=reg_result["detail"])

    # Issue a real signed session immediately after registration
    auth_status, auth_result = auth_manager.authenticate(
        identifier=payload.username,
        password=payload.password,
        ip_address=ip,
        user_agent=request.headers.get("user-agent", ""),
        remember_me=False,
    )
    if auth_status != 200:
        return reg_result
    return {
        "success": True,
        "token": auth_result["token"],
        "expires_at": auth_result["expires_at"],
        "user": auth_result["user"],
        "message": "Account created and signed in.",
    }


@app.post("/api/auth/logout")
def logout(request: Request, authorization: Optional[str] = Header(None)) -> dict:
    token = _extract_bearer(authorization)
    if token:
        auth_manager.logout_token(token, ip_address=_client_ip(request))
    return {"success": True, "message": "Session revoked and signed out."}


@app.get("/api/auth/me")
def get_me(authorization: Optional[str] = Header(None)) -> dict:
    user = _get_current_user(authorization)
    return {"user": user}


@app.post("/api/auth/change-password")
def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    authorization: Optional[str] = Header(None),
) -> dict:
    user = _get_current_user(authorization)
    status_code, result = auth_manager.change_password(
        username=user["username"],
        current_password=payload.current_password,
        new_password=payload.new_password,
        current_token_id=user["token_id"],
        ip_address=_client_ip(request),
    )
    if status_code != 200:
        raise HTTPException(status_code=status_code, detail=result["detail"])
    return result


@app.get("/api/auth/sessions")
def list_my_sessions(authorization: Optional[str] = Header(None)) -> list[dict]:
    user = _get_current_user(authorization)
    return auth_manager.list_user_sessions(user["id"], user["token_id"])


@app.delete("/api/auth/sessions/{token_id}")
def revoke_my_session(
    token_id: str,
    request: Request,
    authorization: Optional[str] = Header(None),
) -> dict:
    user = _get_current_user(authorization)
    ok = auth_manager.revoke_user_session(user["id"], token_id, user["username"], _client_ip(request))
    if not ok:
        raise HTTPException(status_code=404, detail="Session not found or already revoked.")
    return {"success": True}


# ─── ADMIN USER MANAGEMENT & AUDIT LOGS ────────────────────────────────────────

@app.get("/api/admin/users")
def admin_list_users(authorization: Optional[str] = Header(None)) -> list[dict]:
    user = _get_current_user(authorization)
    _require_permission(user, "manage_users", "Administrator privileges required to view user directory.")
    return auth_manager.list_all_users()


@app.post("/api/admin/users", status_code=201)
def admin_create_user(
    payload: AdminCreateUserRequest,
    request: Request,
    authorization: Optional[str] = Header(None),
) -> dict:
    user = _get_current_user(authorization)
    _require_permission(user, "manage_users", "Administrator privileges required to create users.")
    status_code, result = auth_manager.register_user(
        username=payload.username,
        email=payload.email,
        full_name=payload.full_name,
        password=payload.password,
        requested_role=payload.role_code,
        ip_address=_client_ip(request),
        allow_admin=True,
    )
    if status_code != 201:
        raise HTTPException(status_code=status_code, detail=result["detail"])
    auth_manager.log_event(
        "ADMIN_USER_CREATED",
        user["username"],
        _client_ip(request),
        True,
        f"Created account '{payload.username}' with role '{payload.role_code}'.",
    )
    return result


@app.patch("/api/admin/users/{target_username}")
def admin_update_user(
    target_username: str,
    payload: AdminUpdateUserRequest,
    request: Request,
    authorization: Optional[str] = Header(None),
) -> dict:
    user = _get_current_user(authorization)
    _require_permission(user, "manage_users", "Administrator privileges required to modify users.")
    status_code, result = auth_manager.admin_update_user(
        actor_username=user["username"],
        target_username=target_username,
        role_code=payload.role_code,
        is_active=payload.is_active,
        unlock=payload.unlock,
        ip_address=_client_ip(request),
    )
    if status_code != 200:
        raise HTTPException(status_code=status_code, detail=result["detail"])
    return result


@app.delete("/api/admin/users/{target_username}")
def admin_delete_user(
    target_username: str,
    request: Request,
    authorization: Optional[str] = Header(None),
) -> dict:
    user = _get_current_user(authorization)
    _require_permission(user, "manage_users", "Administrator privileges required to delete users.")
    status_code, result = auth_manager.admin_delete_user(
        actor_username=user["username"],
        target_username=target_username,
        ip_address=_client_ip(request),
    )
    if status_code != 200:
        raise HTTPException(status_code=status_code, detail=result["detail"])
    return result


@app.get("/api/admin/audit-logs")
def admin_audit_logs(
    limit: int = Query(default=60, ge=1, le=200),
    authorization: Optional[str] = Header(None),
) -> list[dict]:
    user = _get_current_user(authorization)
    _require_permission(user, "view_audit_logs", "Administrator privileges required to view security audit logs.")
    return auth_manager.list_audit_logs(limit=limit)


# ─── USER PREFERENCES ──────────────────────────────────────────────────────────

@app.get("/api/user/preferences")
def get_preferences(authorization: Optional[str] = Header(None)) -> dict:
    user = _get_current_user(authorization)
    return {
        "theme": user.get("theme", "dark"),
        "auto_refresh": True,
        "refresh_interval_ms": 1000,
    }


@app.post("/api/user/preferences")
def update_preferences(
    req: PreferencesRequest,
    authorization: Optional[str] = Header(None),
) -> dict:
    user = _get_current_user(authorization)
    auth_manager.update_theme(user["username"], req.theme)
    return {
        "success": True,
        "preferences": {
            "theme": req.theme,
            "auto_refresh": req.auto_refresh,
            "refresh_interval_ms": req.refresh_interval_ms,
        },
    }


# ─── WORKLOAD ENGINE & ARRIVAL PROCESS ─────────────────────────────────────────

def _run_workload(request: WorkloadRequest) -> None:
    """Run workload with Poisson inter-arrival jitter across 1-second intervals."""
    global workload_state
    from autoscaler.workload_generator import generate_rate

    started = time.monotonic()
    interval = 0

    def send_request() -> None:
        try:
            response = requests.post(
                f"{TARGET_URL.rstrip('/')}/work",
                timeout=5,
                json={"source": "dashboard"},
            )
            response.raise_for_status()
        except Exception:
            pass

    try:
        with ThreadPoolExecutor(max_workers=WORKLOAD_MAX_WORKERS) as executor:
            while not workload_stop.is_set() and time.monotonic() - started < request.duration_seconds:
                loop_start = time.monotonic()
                target_rate = request.rate or max(1, round(generate_rate(request.scenario, interval)))

                interval_duration = 1.0
                if target_rate > 0:
                    if target_rate <= 60:
                        inter_arrival = interval_duration / target_rate
                        next_send = loop_start
                        for _ in range(target_rate):
                            if workload_stop.is_set():
                                break
                            now = time.monotonic()
                            jitter = random.expovariate(1.0 / inter_arrival) if inter_arrival > 0 else 0
                            next_send = max(now, next_send + jitter)
                            sleep_needed = next_send - time.monotonic()
                            if sleep_needed > 0:
                                time.sleep(sleep_needed)
                            executor.submit(send_request)
                    else:
                        slices = 20
                        chunk = target_rate // slices
                        rem = target_rate % slices
                        slice_duration = interval_duration / slices
                        for s_idx in range(slices):
                            if workload_stop.is_set():
                                break
                            s_start = time.monotonic()
                            count = chunk + (1 if s_idx < rem else 0)
                            for _ in range(count):
                                executor.submit(send_request)
                            s_elapsed = time.monotonic() - s_start
                            s_rem = slice_duration - s_elapsed
                            if s_rem > 0:
                                time.sleep(s_rem)

                interval += 1
                elapsed = time.monotonic() - loop_start
                remaining = interval_duration - elapsed
                if remaining > 0:
                    time.sleep(remaining)
    except Exception as e:
        workload_state["error"] = str(e)
    finally:
        workload_state["running"] = False


@app.post("/api/workload")
def start_workload(
    request: WorkloadRequest,
    http_request: Request,
    authorization: Optional[str] = Header(None),
) -> dict[str, object]:
    global workload_thread, workload_stop, workload_state
    user = _get_current_user(authorization)
    _require_permission(
        user,
        "control_workload",
        f"Role '{user.get('role')}' has read-only access and cannot dispatch cluster load.",
    )

    if workload_thread and workload_thread.is_alive():
        raise HTTPException(status_code=409, detail="A workload simulation is already running.")
    config = requests.post(
        f"{TARGET_URL.rstrip('/')}/config/workload",
        json={"cpu_work_ms": request.cpu_work_ms},
        timeout=2,
    )
    config.raise_for_status()
    workload_stop = threading.Event()
    workload_state = {
        "running": True,
        "scenario": request.scenario,
        "rate": request.rate,
        "duration_seconds": request.duration_seconds,
        "cpu_work_ms": request.cpu_work_ms,
        "initiated_by": user.get("name"),
    }
    workload_thread = threading.Thread(target=_run_workload, args=(request,), daemon=True)
    workload_thread.start()
    auth_manager.log_event(
        "WORKLOAD_DISPATCHED",
        user["username"],
        _client_ip(http_request),
        True,
        f"Started {request.scenario} at {request.rate or 'auto'} RPS for {request.duration_seconds}s.",
    )
    return workload_state


@app.post("/api/workload/stop")
def stop_workload(
    http_request: Request,
    authorization: Optional[str] = Header(None),
) -> dict[str, object]:
    user = _get_current_user(authorization)
    _require_permission(user, "control_workload", "Read-only accounts cannot modify active workloads.")
    workload_stop.set()
    workload_state["running"] = False
    auth_manager.log_event("WORKLOAD_STOPPED", user["username"], _client_ip(http_request), True, "Stopped workload generator.")
    return workload_state


@app.post("/api/mode")
def set_mode(
    request: ModeRequest,
    http_request: Request,
    authorization: Optional[str] = Header(None),
) -> dict[str, str]:
    global current_mode
    user = _get_current_user(authorization)
    _require_permission(user, "control_mode", "Only Administrator accounts can alter cluster scaling mode.")
    prev_mode = current_mode
    current_mode = request.mode
    try:
        requests.post(f"{CONTROLLER_URL.rstrip('/')}/scale/auto", timeout=3)
    except Exception:
        pass
    auth_manager.log_event(
        "POLICY_CHANGED",
        user["username"],
        _client_ip(http_request),
        True,
        f"Switched scaling policy from '{prev_mode}' to '{current_mode}'.",
    )
    return {"mode": current_mode}


@app.post("/api/pods/scale")
def direct_scale_pods(
    request: DirectScaleRequest,
    http_request: Request,
    authorization: Optional[str] = Header(None),
) -> dict[str, object]:
    """Admin-only direct manual pod scaling (+1, -1, or exact replica count)."""
    user = _get_current_user(authorization)
    _require_permission(
        user,
        "control_pods",
        "Only Administrator accounts can directly scale Kubernetes pods up or down.",
    )
    try:
        res = requests.post(
            f"{CONTROLLER_URL.rstrip('/')}/scale",
            json={"direction": request.direction, "replicas": request.replicas},
            timeout=8,
        )
        res.raise_for_status()
        payload = res.json()
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail=f"Controller scaling error: {exc}") from exc

    auth_manager.log_event(
        "POD_SCALED_DIRECT",
        user["username"],
        _client_ip(http_request),
        True,
        f"Direct scale ({request.direction}): {payload.get('previous_replicas')} -> {payload.get('actual_kubernetes_replicas')} pods.",
    )
    return payload


@app.post("/api/pods/auto")
def resume_pod_autoscaling(
    http_request: Request,
    authorization: Optional[str] = Header(None),
) -> dict[str, object]:
    """Admin-only endpoint to release manual pod pin and resume autonomous PPO/HPA."""
    user = _get_current_user(authorization)
    _require_permission(
        user,
        "control_pods",
        "Only Administrator accounts can toggle autonomous pod scaling.",
    )
    try:
        res = requests.post(f"{CONTROLLER_URL.rstrip('/')}/scale/auto", timeout=5)
        res.raise_for_status()
        payload = res.json()
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail=f"Controller error: {exc}") from exc

    auth_manager.log_event(
        "AUTOSCALING_RESUMED",
        user["username"],
        _client_ip(http_request),
        True,
        "Released manual pod lock and resumed autonomous scaling.",
    )
    return payload


@app.get("/api/comparison")
def get_comparison(authorization: Optional[str] = Header(None)) -> list[dict[str, object]]:
    user = _get_current_user(authorization)
    _require_permission(user, "view_benchmarks", "Permission required.")
    csv_file = RESULTS_DIR / "autoscaler_comparison.csv"
    if not csv_file.exists():
        return []
    with open(csv_file, mode="r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        return list(reader)


@app.get("/api/study")
def get_study(authorization: Optional[str] = Header(None)) -> list[dict[str, object]]:
    user = _get_current_user(authorization)
    _require_permission(user, "view_benchmarks", "Permission required.")
    csv_file = RESULTS_DIR / "study_horizons.csv"
    if not csv_file.exists():
        return []
    with open(csv_file, mode="r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        rows = [row for row in reader if row.get("scenario") == "spike"]
        return rows[:24]


@app.get("/api/history")
def get_history(authorization: Optional[str] = Header(None)) -> list[dict]:
    """Proxy scaling decision history from the controller."""
    user = _get_current_user(authorization)
    _require_permission(user, "view_telemetry", "Permission required.")
    try:
        res = requests.get(f"{CONTROLLER_URL.rstrip('/')}/history", timeout=3)
        res.raise_for_status()
        return res.json()
    except Exception:
        return []


def _pod_metrics() -> list[dict[str, object]]:
    if not PROMETHEUS_URL:
        return []
    query_url = f"{PROMETHEUS_URL.rstrip('/')}/api/v1/query"
    result: dict[str, dict[str, object]] = {}
    for metric, field, divisor in (
        ("autoscaler_process_cpu_percent", "cpu_percent", 1.0),
        ("autoscaler_process_memory_mb", "memory_mb", 1.0),
        ("autoscaler_request_rate_rps", "request_rate_rps", 1.0),
    ):
        try:
            response = requests.get(
                query_url,
                params={
                    "query": (
                        f'{metric}{{job="demo-application"}} '
                        'and on(pod) up{job="demo-application"} == 1'
                    )
                },
                timeout=2,
            )
            response.raise_for_status()
            payload = response.json()
            if payload.get("status") == "success":
                for sample in payload.get("data", {}).get("result", []):
                    labels = sample.get("metric", {})
                    pod = labels.get("pod") or labels.get("instance", "unknown")
                    result.setdefault(pod, {"pod": pod})[field] = round(
                        float(sample["value"][1]) / divisor, 2
                    )
        except Exception:
            pass
    return sorted(result.values(), key=lambda item: str(item["pod"]))


@app.get("/api/health")
def health_check() -> dict[str, object]:
    """Minimal public health check probe without leaking cluster configuration."""
    return {
        "status": "healthy",
        "service": "dashboard_api",
        "version": "3.0.0",
    }


@app.get("/", response_class=FileResponse)
def dashboard() -> FileResponse:
    return FileResponse(WEB)


@app.get("/app")
def todo_app_redirect():
    return RedirectResponse(url="/target/")


def _forward_http(base_url: str, subpath: str, request: Request, body_bytes: bytes | None = None) -> requests.Response:
    target = f"{base_url.rstrip('/')}/{subpath.lstrip('/')}" if subpath else f"{base_url.rstrip('/')}/"
    fwd_headers = {}
    if "content-type" in request.headers:
        fwd_headers["Content-Type"] = request.headers["content-type"]
    return requests.request(
        method=request.method,
        url=target,
        params=dict(request.query_params),
        data=body_bytes if body_bytes else None,
        headers=fwd_headers,
        timeout=8,
    )


@app.get("/target")
def target_root_redirect():
    return RedirectResponse(url="/target/")


@app.api_route("/target/{subpath:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
async def proxy_target(subpath: str, request: Request) -> Response:
    body_bytes = await request.body()
    try:
        upstream = _forward_http(TARGET_URL, subpath, request, body_bytes)
        media_type = upstream.headers.get("content-type", "application/json").split(";")[0]
        return Response(content=upstream.content, status_code=upstream.status_code, media_type=media_type)
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail=f"Target application unreachable: {exc}") from exc


@app.get("/proxy/controller")
def controller_docs_redirect():
    return RedirectResponse(url="/proxy/controller/docs")


@app.api_route("/proxy/controller/{subpath:path}", methods=["GET", "POST"])
async def proxy_controller(subpath: str, request: Request) -> Response:
    body_bytes = await request.body()
    try:
        upstream = _forward_http(CONTROLLER_URL, subpath, request, body_bytes)
        content = upstream.content
        media_type = upstream.headers.get("content-type", "application/json").split(";")[0]
        if subpath == "docs" and "html" in media_type:
            rewritten = upstream.text.replace("'/openapi.json'", "'/proxy/controller/openapi.json'").replace(
                '"/openapi.json"', '"/proxy/controller/openapi.json"'
            )
            content = rewritten.encode("utf-8")
        elif subpath == "openapi.json" and "json" in media_type:
            spec = upstream.json()
            spec["servers"] = [{"url": "/proxy/controller"}]
            content = json.dumps(spec).encode("utf-8")
        return Response(content=content, status_code=upstream.status_code, media_type=media_type)
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail=f"Controller service unreachable: {exc}") from exc


@app.get("/proxy/prometheus", include_in_schema=False)
def prometheus_redirect():
    return RedirectResponse(url="/proxy/prometheus/")


@app.get("/proxy/prometheus/", response_class=HTMLResponse)
def prometheus_live_view() -> HTMLResponse:
    """Render live Prometheus targets and scraped metrics through the single dashboard port."""
    targets_rows = []
    metrics_rows = []
    error_note = ""
    try:
        t_res = requests.get(f"{PROMETHEUS_URL.rstrip('/')}/api/v1/targets", timeout=3)
        t_res.raise_for_status()
        for t in t_res.json().get("data", {}).get("activeTargets", []):
            labels = t.get("labels", {})
            targets_rows.append(
                f"<tr><td>{html.escape(labels.get('job', '-'))}</td>"
                f"<td>{html.escape(labels.get('pod', labels.get('instance', '-')))}</td>"
                f"<td><code>{html.escape(t.get('scrapeUrl', '-'))}</code></td>"
                f"<td style='color:{'#10b981' if t.get('health') == 'up' else '#ef4444'};font-weight:700;'>"
                f"{html.escape(str(t.get('health', 'unknown')).upper())}</td></tr>"
            )
        m_res = requests.get(
            f"{PROMETHEUS_URL.rstrip('/')}/api/v1/query",
            params={"query": '{__name__=~"autoscaler_.*|up"}'},
            timeout=3,
        )
        m_res.raise_for_status()
        for sample in m_res.json().get("data", {}).get("result", []):
            metric = sample.get("metric", {})
            name = metric.get("__name__", "-")
            pod = metric.get("pod", metric.get("instance", "-"))
            val = sample.get("value", ["", "-"])[1]
            metrics_rows.append(
                f"<tr><td><code>{html.escape(name)}</code></td>"
                f"<td>{html.escape(metric.get('job', '-'))}</td>"
                f"<td>{html.escape(pod)}</td>"
                f"<td><strong>{html.escape(str(val))}</strong></td></tr>"
            )
    except Exception as exc:
        error_note = f"<p style='color:#ef4444;'>Unable to reach Prometheus at {html.escape(PROMETHEUS_URL)}: {html.escape(str(exc))}</p>"

    page = f"""<!doctype html><html><head><meta charset="utf-8"><title>Prometheus Telemetry Inspector</title>
    <meta http-equiv="refresh" content="5">
    <style>body{{background:#090e17;color:#f1f5f9;font-family:Inter,system-ui,sans-serif;padding:24px;max-width:1100px;margin:0 auto;}}
    h1{{font-size:1.3rem;margin-bottom:6px;}} p.sub{{color:#94a3b8;font-size:.85rem;margin-bottom:18px;}}
    .card{{background:#111b2e;border:1px solid #1e2c45;border-radius:10px;padding:16px;margin-bottom:18px;}}
    table{{width:100%;border-collapse:collapse;font-size:.83rem;}} th,td{{padding:9px 10px;border-bottom:1px solid #1e2c45;text-align:left;}}
    th{{color:#94a3b8;font-size:.73rem;text-transform:uppercase;}} a{{color:#3b82f6;text-decoration:none;font-weight:600;}}</style></head>
    <body>
    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:16px;">
      <div><h1>Prometheus Live Telemetry Inspector</h1><p class="sub">Auto-refreshes every 5s via Dashboard Proxy &middot; Raw API: <a href="/proxy/prometheus/api/v1/targets">/proxy/prometheus/api/v1/targets</a> &middot; <a href="/prom/graph?g0.expr=autoscaler_request_rate_rps&g0.tab=0">Open Real Prometheus Graph UI &rarr;</a></p></div>
      <a href="/">Back to Operations Console</a>
    </div>
    {error_note}
    <div class="card"><h2 style="font-size:.95rem;margin-bottom:10px;">Active Scrape Targets</h2>
      <table><thead><tr><th>Job</th><th>Pod / Instance</th><th>Scrape Endpoint</th><th>Health</th></tr></thead>
      <tbody>{"".join(targets_rows) or "<tr><td colspan='4'>No active targets found.</td></tr>"}</tbody></table>
    </div>
    <div class="card"><h2 style="font-size:.95rem;margin-bottom:10px;">Live Scraped Metrics (autoscaler_* &amp; up)</h2>
      <table><thead><tr><th>Metric</th><th>Job</th><th>Pod / Instance</th><th>Current Value</th></tr></thead>
      <tbody>{"".join(metrics_rows) or "<tr><td colspan='4'>No samples found.</td></tr>"}</tbody></table>
    </div></body></html>"""
    return HTMLResponse(content=page)


@app.get("/proxy/prometheus/api/{subpath:path}")
def proxy_prometheus_api(subpath: str, request: Request) -> Response:
    try:
        upstream = _forward_http(PROMETHEUS_URL, f"api/{subpath}", request)
        media_type = upstream.headers.get("content-type", "application/json").split(";")[0]
        return Response(content=upstream.content, status_code=upstream.status_code, media_type=media_type)
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail=f"Prometheus unreachable: {exc}") from exc


def _forward_prometheus_ui(subpath: str, request: Request, body_bytes: bytes | None = None) -> Response:
    try:
        upstream = _forward_http(PROMETHEUS_URL, subpath, request, body_bytes)
        content = upstream.content
        media_type = upstream.headers.get("content-type", "text/html").split(";")[0]
        if "html" in media_type and not PROMETHEUS_URL.rstrip("/").endswith("/prom"):
            text = upstream.text
            if "<base " not in text:
                text = text.replace("<head>", '<head><base href="/prom/">', 1)
            content = text.encode("utf-8")
        return Response(content=content, status_code=upstream.status_code, media_type=media_type)
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail=f"Prometheus UI unreachable: {exc}") from exc


@app.get("/prom", include_in_schema=False)
@app.get("/prom/", include_in_schema=False)
def prom_ui_root_redirect():
    return RedirectResponse(url="/prom/graph?g0.expr=autoscaler_request_rate_rps&g0.tab=0")


@app.api_route("/prom/{subpath:path}", methods=["GET", "POST"])
async def proxy_prometheus_ui(subpath: str, request: Request) -> Response:
    body_bytes = await request.body()
    return _forward_prometheus_ui(subpath, request, body_bytes)


@app.get("/assets/{subpath:path}", include_in_schema=False)
def proxy_prometheus_root_assets(subpath: str, request: Request) -> Response:
    return _forward_prometheus_ui(f"assets/{subpath}", request)


@app.api_route("/api/v1/{subpath:path}", methods=["GET", "POST"], include_in_schema=False)
async def proxy_prometheus_root_api(subpath: str, request: Request) -> Response:
    body_bytes = await request.body()
    return _forward_prometheus_ui(f"api/v1/{subpath}", request, body_bytes)


@app.get("/api/state")
def state(
    horizon: int = Query(default=3, ge=1, le=12),
    authorization: Optional[str] = Header(None),
) -> dict[str, object]:
    user = _get_current_user(authorization)
    _require_permission(user, "view_telemetry", "Permission required to read cluster state.")
    try:
        target = requests.get(f"{TARGET_URL.rstrip('/')}/metrics", timeout=5)
        target.raise_for_status()
        decision = requests.get(
            f"{CONTROLLER_URL.rstrip('/')}/decision",
            params={"mode": current_mode, "horizon": horizon},
            timeout=8,
        )
        decision.raise_for_status()
        return {
            "target": target.json(),
            "target_public_url": TARGET_PUBLIC_URL,
            "controller": decision.json(),
            "replicas": _pod_metrics(),
            "workload": workload_state,
            "mode": current_mode,
        }
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
