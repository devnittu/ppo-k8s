"""Live dashboard API connecting the web interface to controller, target app, and research studies.

Features:
 - User Authentication (login, logout, session tokens, user roles & permissions)
 - Theme Customization (dark, light, nord, terminal preferences persistence)
 - Real-time telemetry bridge between Prometheus, PPO Controller, and Web UI
 - Role-based access control for scaling controls and workload simulation
"""

import csv
import hashlib
import os
import secrets
import threading
import time
import random
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Optional

import requests
from fastapi import FastAPI, HTTPException, Header, Query
from fastapi.responses import FileResponse, RedirectResponse
from pydantic import BaseModel, Field

TARGET_URL = os.getenv("TARGET_URL", "http://127.0.0.1:8001")
CONTROLLER_URL = os.getenv("CONTROLLER_URL", "http://127.0.0.1:8003")
PROMETHEUS_URL = os.getenv("PROMETHEUS_URL", "http://127.0.0.1:9090")
RESULTS_DIR = Path(os.getenv("RESULTS_DIR", Path(__file__).resolve().parents[1] / "results"))
WEB = Path(os.getenv("WEB_PATH", Path(__file__).resolve().parents[1] / "web" / "live.html"))
if not WEB.exists() and Path("/app/web/live.html").exists():
    WEB = Path("/app/web/live.html")

app = FastAPI(title="Autoscaling Live Dashboard", version="2.5.0")
workload_thread: threading.Thread | None = None
workload_stop = threading.Event()
workload_state: dict[str, object] = {"running": False, "scenario": None, "rate": 0}
WORKLOAD_MAX_WORKERS = 600
current_mode: str = "forecasting_ppo"

# ─── USER AUTHENTICATION & ROLE MANAGEMENT ───────────────────────────────────────

def _hash_pw(password: str) -> str:
    return hashlib.sha256(password.encode("utf-8")).hexdigest()

USERS_DB = {
    "admin": {
        "username": "admin",
        "password_hash": _hash_pw("admin123"),
        "name": "System Administrator",
        "role": "Administrator",
        "role_code": "admin",
        "email": "admin@cloudk8s.local",
        "avatar": "👨‍💼",
        "theme": "dark",
        "description": "Full cluster administration, scaling mode override & traffic injection privileges.",
        "permissions": ["control_workload", "control_mode", "configure_app", "view_telemetry"]
    },
    "operator": {
        "username": "operator",
        "password_hash": _hash_pw("operator123"),
        "name": "DevOps Engineer",
        "role": "DevOps Operator",
        "role_code": "operator",
        "email": "devops@cloudk8s.local",
        "avatar": "⚙️",
        "theme": "dark",
        "description": "Cluster operator with traffic generation, calibration & monitoring permissions.",
        "permissions": ["control_workload", "control_mode", "view_telemetry"]
    },
    "evaluator": {
        "username": "evaluator",
        "password_hash": _hash_pw("evaluator123"),
        "name": "Faculty Evaluator",
        "role": "Reviewer / Evaluator",
        "role_code": "evaluator",
        "email": "evaluator@gat.ac.in",
        "avatar": "🎓",
        "theme": "light",
        "description": "Academic committee evaluation mode with read-only benchmark and audit access.",
        "permissions": ["view_telemetry", "view_benchmarks"]
    },
    "nitin": {
        "username": "nitin",
        "password_hash": _hash_pw("nitin123"),
        "name": "Nitin J (Lead Researcher)",
        "role": "Research Lead",
        "role_code": "admin",
        "email": "nitin@gat.ac.in",
        "avatar": "🚀",
        "theme": "dark",
        "description": "Primary investigator & system developer with full administrative control plane access.",
        "permissions": ["control_workload", "control_mode", "configure_app", "view_telemetry"]
    }
}

ACTIVE_SESSIONS: dict[str, dict] = {}

class LoginRequest(BaseModel):
    username: str
    password: str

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

def _get_current_user(authorization: Optional[str] = Header(None)) -> dict:
    """Helper to extract user from Authorization header or return default demo user."""
    if authorization:
        parts = authorization.split(" ")
        token = parts[1] if len(parts) == 2 else parts[0]
        if token in ACTIVE_SESSIONS:
            username = ACTIVE_SESSIONS[token]["username"]
            if username in USERS_DB:
                user = USERS_DB[username].copy()
                user.pop("password_hash", None)
                user["token"] = token
                user["authenticated"] = True
                return user
    # Fallback default: admin for seamless demo use
    default_user = USERS_DB["admin"].copy()
    default_user.pop("password_hash", None)
    default_user["token"] = "demo-default-token"
    default_user["authenticated"] = True
    return default_user


@app.post("/api/auth/login")
def login(req: LoginRequest) -> dict:
    username = req.username.strip().lower()
    user_record = USERS_DB.get(username)
    if not user_record or user_record["password_hash"] != _hash_pw(req.password):
        raise HTTPException(status_code=401, detail="Invalid username or password. Available demo accounts: admin/admin123, operator/operator123, evaluator/evaluator123, nitin/nitin123")
    
    token = secrets.token_hex(20)
    ACTIVE_SESSIONS[token] = {
        "username": username,
        "login_time": time.time(),
        "role": user_record["role_code"]
    }
    
    user_data = user_record.copy()
    user_data.pop("password_hash", None)
    return {
        "success": True,
        "token": token,
        "user": user_data,
        "message": f"Welcome back, {user_record['name']}!"
    }


@app.post("/api/auth/logout")
def logout(authorization: Optional[str] = Header(None)) -> dict:
    if authorization:
        parts = authorization.split(" ")
        token = parts[1] if len(parts) == 2 else parts[0]
        ACTIVE_SESSIONS.pop(token, None)
    return {"success": True, "message": "Successfully signed out."}


@app.get("/api/auth/me")
def get_me(authorization: Optional[str] = Header(None)) -> dict:
    user = _get_current_user(authorization)
    return {"user": user}


@app.get("/api/auth/users")
def list_available_users() -> list[dict]:
    """Expose available test profiles so reviewers and students can easily switch accounts."""
    out = []
    for uname, data in USERS_DB.items():
        out.append({
            "username": uname,
            "name": data["name"],
            "role": data["role"],
            "role_code": data["role_code"],
            "email": data["email"],
            "avatar": data["avatar"],
            "theme": data["theme"],
            "description": data["description"]
        })
    return out


@app.get("/api/user/preferences")
def get_preferences(authorization: Optional[str] = Header(None)) -> dict:
    user = _get_current_user(authorization)
    uname = user.get("username", "admin")
    theme = USERS_DB.get(uname, {}).get("theme", "dark")
    return {
        "theme": theme,
        "auto_refresh": True,
        "refresh_interval_ms": 1000
    }


@app.post("/api/user/preferences")
def update_preferences(req: PreferencesRequest, authorization: Optional[str] = Header(None)) -> dict:
    user = _get_current_user(authorization)
    uname = user.get("username", "admin")
    if uname in USERS_DB:
        USERS_DB[uname]["theme"] = req.theme
    return {
        "success": True,
        "preferences": {
            "theme": req.theme,
            "auto_refresh": req.auto_refresh,
            "refresh_interval_ms": req.refresh_interval_ms
        }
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
def start_workload(request: WorkloadRequest, authorization: Optional[str] = Header(None)) -> dict[str, object]:
    global workload_thread, workload_stop, workload_state
    user = _get_current_user(authorization)
    if "control_workload" not in user.get("permissions", []):
        raise HTTPException(
            status_code=403,
            detail=f"User role '{user.get('role')}' has read-only privileges and cannot dispatch live traffic. Sign in as Administrator or DevOps Operator to execute traffic tests."
        )

    if workload_thread and workload_thread.is_alive():
        raise HTTPException(status_code=409, detail="A workload is already running")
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
        "initiated_by": user.get("name")
    }
    workload_thread = threading.Thread(target=_run_workload, args=(request,), daemon=True)
    workload_thread.start()
    return workload_state


@app.post("/api/workload/stop")
def stop_workload(authorization: Optional[str] = Header(None)) -> dict[str, object]:
    user = _get_current_user(authorization)
    if "control_workload" not in user.get("permissions", []):
        raise HTTPException(status_code=403, detail="Read-only account cannot modify workloads.")
    workload_stop.set()
    workload_state["running"] = False
    return workload_state


@app.post("/api/mode")
def set_mode(request: ModeRequest, authorization: Optional[str] = Header(None)) -> dict[str, str]:
    global current_mode
    user = _get_current_user(authorization)
    if "control_mode" not in user.get("permissions", []):
        raise HTTPException(status_code=403, detail="Read-only account cannot alter cluster scaling mode.")
    current_mode = request.mode
    return {"mode": current_mode}


@app.get("/api/comparison")
def get_comparison() -> list[dict[str, object]]:
    csv_file = RESULTS_DIR / "autoscaler_comparison.csv"
    if not csv_file.exists():
        return []
    with open(csv_file, mode="r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        return list(reader)


@app.get("/api/study")
def get_study() -> list[dict[str, object]]:
    csv_file = RESULTS_DIR / "study_horizons.csv"
    if not csv_file.exists():
        return []
    with open(csv_file, mode="r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        rows = [row for row in reader if row.get("scenario") == "spike"]
        return rows[:24]


@app.get("/api/history")
def get_history() -> list[dict]:
    """Proxy scaling decision history from the controller."""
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
    """Health check endpoint for Prometheus and automated test probes."""
    return {
        "status": "healthy",
        "service": "dashboard_api",
        "version": "2.5.0",
        "mode": current_mode,
        "workload_running": workload_state.get("running", False),
        "target_url": TARGET_URL,
        "controller_url": CONTROLLER_URL,
        "prometheus_url": PROMETHEUS_URL
    }


@app.get("/", response_class=FileResponse)
def dashboard() -> FileResponse:
    return FileResponse(WEB)


@app.get("/app")
def todo_app_redirect():
    return RedirectResponse(url="http://172.21.230.214:30081/")


@app.get("/api/state")
def state(horizon: int = Query(default=3, ge=1, le=12)) -> dict[str, object]:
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
            "controller": decision.json(),
            "replicas": _pod_metrics(),
            "workload": workload_state,
            "mode": current_mode,
        }
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
