"""Kubernetes demo workload service with JSON and Prometheus metrics."""

import time
import os
from collections import deque
from time import monotonic

import psutil
from fastapi import FastAPI, Response
from pydantic import BaseModel, Field
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(title="Predictive Autoscaling Demo Application", version="2.0.0")
started_at = monotonic()
request_count = 0
request_times: deque[float] = deque(maxlen=2000)
latencies_ms: deque[float] = deque(maxlen=2000)
process = psutil.Process()
RATE_WINDOW_SECONDS = 10
cpu_work_ms = float(os.getenv("CPU_WORK_MS", "0"))
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


def _trim(now: float) -> None:
    while request_times and request_times[0] < now - RATE_WINDOW_SECONDS:
        request_times.popleft()


class WorkloadConfig(BaseModel):
    cpu_work_ms: float = Field(ge=0, le=500)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/config/workload")
def configure_workload(config: WorkloadConfig) -> dict[str, float]:
    global cpu_work_ms
    cpu_work_ms = config.cpu_work_ms
    return {"cpu_work_ms": cpu_work_ms}


@app.post("/work")
def work() -> dict[str, object]:
    global request_count
    started = monotonic()
    deadline = started + cpu_work_ms / 1000
    value = 0.0
    while monotonic() < deadline:
        value = (value * 1.000001 + 1.0) % 1000000.0
    request_count += 1
    request_times.append(started)
    latencies_ms.append((monotonic() - started) * 1000)
    return {"status": "processed", "cpu_work_ms": str(cpu_work_ms)}


@app.get("/metrics")
def metrics() -> dict[str, float | int]:
    now = monotonic()
    _trim(now)
    recent = [value for value in latencies_ms]
    return {
        "request_count": request_count,
        "request_rate_rps": round(len(request_times) / RATE_WINDOW_SECONDS, 3),
        "latency_ms": round(sum(recent) / len(recent), 3) if recent else 0.0,
        "uptime_seconds": round(now - started_at, 2),
        "cpu_percent": process.cpu_percent(interval=0.05),
        "memory_mb": round(process.memory_info().rss / 1024 / 1024, 2),
        "cpu_work_ms": cpu_work_ms,
    }


@app.get("/metrics/prometheus")
def prometheus_metrics() -> Response:
    values = metrics()
    body = "\n".join(
        [
            "# HELP autoscaler_requests_total Total work requests.",
            "# TYPE autoscaler_requests_total counter",
            f"autoscaler_requests_total {values['request_count']}",
            "# HELP autoscaler_request_rate_rps Recent request rate.",
            "# TYPE autoscaler_request_rate_rps gauge",
            f"autoscaler_request_rate_rps {values['request_rate_rps']}",
            "# HELP autoscaler_latency_ms Mean request latency.",
            "# TYPE autoscaler_latency_ms gauge",
            f"autoscaler_latency_ms {values['latency_ms']}",
            "# HELP autoscaler_process_cpu_percent Process CPU utilization.",
            "# TYPE autoscaler_process_cpu_percent gauge",
            f"autoscaler_process_cpu_percent {values['cpu_percent']}",
            "# HELP autoscaler_process_memory_mb Resident memory.",
            "# TYPE autoscaler_process_memory_mb gauge",
            f"autoscaler_process_memory_mb {values['memory_mb']}",
            "# HELP autoscaler_cpu_work_ms Configured CPU work per request.",
            "# TYPE autoscaler_cpu_work_ms gauge",
            f"autoscaler_cpu_work_ms {values['cpu_work_ms']}",
            "",
        ]
    )
    return Response(content=body, media_type="text/plain; version=0.0.4")
