"""Live dashboard API connecting the web interface to controller, target app, and research studies."""

import csv
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Optional

import requests
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

TARGET_URL = os.getenv("TARGET_URL", "http://127.0.0.1:8001")
CONTROLLER_URL = os.getenv("CONTROLLER_URL", "http://127.0.0.1:8003")
PROMETHEUS_URL = os.getenv("PROMETHEUS_URL", "")
RESULTS_DIR = Path(os.getenv("RESULTS_DIR", Path(__file__).resolve().parents[1] / "results"))
WEB = Path(os.getenv("WEB_PATH", Path(__file__).resolve().parents[1] / "web" / "live.html"))
if not WEB.exists() and Path("/app/web/live.html").exists():
    WEB = Path("/app/web/live.html")

app = FastAPI(title="Autoscaling Live Dashboard", version="2.0.0")
workload_thread: threading.Thread | None = None
workload_stop = threading.Event()
workload_state: dict[str, object] = {"running": False, "scenario": None, "rate": 0}
WORKLOAD_MAX_WORKERS = 100
current_mode: str = "forecasting_ppo"


class WorkloadRequest(BaseModel):
    scenario: str = Field(pattern="^(steady|spike|ramp|periodic)$")
    rate: int | None = Field(default=None, ge=1, le=500)
    duration_seconds: int = Field(default=120, ge=1, le=3600)
    cpu_work_ms: float = Field(default=25, ge=0, le=500)


class ModeRequest(BaseModel):
    mode: str = Field(pattern="^(forecasting_ppo|ppo_only|hpa)$")


def _run_workload(request: WorkloadRequest) -> None:
    global workload_state
    from autoscaler.workload_generator import generate_rate

    started = time.monotonic()
    interval = 0

    def send_request() -> None:
        response = requests.post(
            f"{TARGET_URL.rstrip('/')}/work",
            timeout=2,
            json={"source": "dashboard"},
        )
        response.raise_for_status()

    try:
        with ThreadPoolExecutor(max_workers=WORKLOAD_MAX_WORKERS) as executor:
            while not workload_stop.is_set() and time.monotonic() - started < request.duration_seconds:
                loop_started = time.monotonic()
                rate = request.rate or max(1, round(generate_rate(request.scenario, interval)))
                futures = [executor.submit(send_request) for _ in range(rate)]
                for future in futures:
                    if workload_stop.is_set():
                        break
                    try:
                        future.result(timeout=2)
                    except requests.RequestException:
                        raise
                    except TimeoutError:
                        raise requests.RequestException("workload request timed out")
                interval += 1
                time.sleep(max(0, loop_started + 1 - time.monotonic()))
    except requests.RequestException:
        workload_state["error"] = "target application request failed"
    finally:
        workload_state["running"] = False


@app.post("/api/workload")
def start_workload(request: WorkloadRequest) -> dict[str, object]:
    global workload_thread, workload_stop, workload_state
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
    }
    workload_thread = threading.Thread(target=_run_workload, args=(request,), daemon=True)
    workload_thread.start()
    return workload_state


@app.post("/api/workload/stop")
def stop_workload() -> dict[str, object]:
    workload_stop.set()
    workload_state["running"] = False
    return workload_state


@app.post("/api/mode")
def set_mode(request: ModeRequest) -> dict[str, str]:
    global current_mode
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


def _pod_metrics() -> list[dict[str, object]]:
    if not PROMETHEUS_URL:
        return []
    query_url = f"{PROMETHEUS_URL.rstrip('/')}/api/v1/query"
    result: dict[str, dict[str, object]] = {}
    for metric, field, divisor in (
        ("autoscaler_process_cpu_percent", "cpu_percent", 1.0),
        ("autoscaler_process_memory_mb", "memory_mb", 1.0),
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


@app.get("/", response_class=FileResponse)
def dashboard() -> FileResponse:
    return FileResponse(WEB)


@app.get("/api/state")
def state() -> dict[str, object]:
    try:
        target = requests.get(f"{TARGET_URL.rstrip('/')}/metrics", timeout=2)
        target.raise_for_status()
        decision = requests.get(
            f"{CONTROLLER_URL.rstrip('/')}/decision",
            params={"mode": current_mode},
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
