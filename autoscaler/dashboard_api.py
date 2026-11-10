"""Live dashboard API connecting the web interface to controller, target app, and research studies."""

import csv
import os
import threading
import time
import random
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Optional

import requests
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, RedirectResponse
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
WORKLOAD_MAX_WORKERS = 600
current_mode: str = "forecasting_ppo"


class WorkloadRequest(BaseModel):
    scenario: str = Field(pattern="^(steady|spike|ramp|periodic)$")
    rate: int | None = Field(default=None, ge=1, le=1000)
    duration_seconds: int = Field(default=120, ge=1, le=3600)
    cpu_work_ms: float = Field(default=25, ge=0, le=500)


class ModeRequest(BaseModel):
    mode: str = Field(pattern="^(forecasting_ppo|ppo_only|hpa)$")


def _run_workload(request: WorkloadRequest) -> None:
    """Run workload with proper Poisson arrival spacing to match target RPS accurately.

    Instead of submitting all `rate` requests simultaneously (which creates large batched
    bursts and causes the app to see 3× or more the configured RPS), we use exponential
    inter-arrival times (Poisson process) to spread requests evenly across each 1-second
    window so that the observed RPS at the app closely tracks the configured rate.
    """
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
            pass  # Don't fail the whole workload on individual request errors

    try:
        with ThreadPoolExecutor(max_workers=WORKLOAD_MAX_WORKERS) as executor:
            while not workload_stop.is_set() and time.monotonic() - started < request.duration_seconds:
                loop_start = time.monotonic()
                target_rate = request.rate or max(1, round(generate_rate(request.scenario, interval)))

                # Use Poisson inter-arrival times for realistic traffic distribution.
                # Instead of sending all `rate` requests simultaneously (which creates bursts)
                # we spread them across the 1-second window using exponential inter-arrivals.
                interval_duration = 1.0
                if target_rate > 0:
                    if target_rate <= 60:
                        # For moderate rates: fine-grained Poisson inter-arrival jitter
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
                        # For high rates (>60 RPS): slice into 20 sub-intervals (50ms each)
                        # to bypass OS time.sleep() resolution limits (~2ms)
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
                # Wait for remainder of the 1-second window before next burst
                elapsed = time.monotonic() - loop_start
                remaining = interval_duration - elapsed
                if remaining > 0:
                    time.sleep(remaining)
    except Exception as e:
        workload_state["error"] = str(e)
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
