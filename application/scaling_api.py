"""Kubernetes demo workload service with interactive Todo web app and Prometheus metrics."""

import html
import os
import socket
import threading
import time
from collections import deque
from datetime import datetime
from time import monotonic

import psutil
from fastapi import FastAPI, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

app = FastAPI(title="Predictive Autoscaling Demo Application", version="2.5.0")
started_at = monotonic()
request_count = 0
request_times: deque[float] = deque(maxlen=2000)
latencies_ms: deque[float] = deque(maxlen=2000)
process = psutil.Process()
RATE_WINDOW_SECONDS = 10
cpu_work_ms = float(os.getenv("CPU_WORK_MS", "0"))
POD_NAME = os.getenv("HOSTNAME", socket.gethostname())
try:
    POD_IP = socket.gethostbyname(POD_NAME)
except Exception:
    POD_IP = "127.0.0.1"

# Background CPU tracker - averages over last 5 seconds
_cpu_samples: deque[float] = deque(maxlen=10)
_cpu_lock = threading.Lock()
_last_cpu = 0.0


def _cpu_tracker():
    global _last_cpu
    while True:
        try:
            sample = process.cpu_percent(interval=None)
            with _cpu_lock:
                _cpu_samples.append(sample)
                if _cpu_samples:
                    _last_cpu = sum(_cpu_samples) / len(_cpu_samples)
        except Exception:
            pass
        time.sleep(0.5)


_cpu_thread = threading.Thread(target=_cpu_tracker, daemon=True)
_cpu_thread.start()
process.cpu_percent(interval=None)

# In-memory Todo store
_todo_lock = threading.Lock()
_todos = [
    {
        "id": 1,
        "title": "Deploy PPO Autoscaler with Multi-step Ridge Forecast",
        "category": "Deployment",
        "completed": True,
        "created_at": "09:00:15",
    },
    {
        "id": 2,
        "title": "Verify Kubernetes iptables load balancing across scaled pods",
        "category": "Network",
        "completed": True,
        "created_at": "09:15:30",
    },
    {
        "id": 3,
        "title": "Observe proactive pod pre-warming before traffic surge arrives",
        "category": "Autoscaling",
        "completed": False,
        "created_at": "09:30:00",
    },
    {
        "id": 4,
        "title": "Benchmark latency staying under 20ms SLO under high concurrency",
        "category": "Performance",
        "completed": False,
        "created_at": "09:45:00",
    },
]
_next_id = 5
_recent_requests: deque[dict] = deque(maxlen=15)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)


def _trim(now: float) -> None:
    while request_times and request_times[0] < now - RATE_WINDOW_SECONDS:
        request_times.popleft()


def _record_request(action: str, started: float, status: str = "200 OK") -> float:
    global request_count
    elapsed = (monotonic() - started) * 1000.0
    request_count += 1
    request_times.append(started)
    latencies_ms.append(elapsed)
    _recent_requests.append({
        "time": datetime.now().strftime("%H:%M:%S"),
        "action": action,
        "pod": POD_NAME,
        "latency_ms": round(elapsed, 2),
        "status": status,
    })
    return elapsed


def _burn_cpu(duration_ms: float) -> None:
    if duration_ms <= 0:
        return
    deadline = monotonic() + (duration_ms / 1000.0)
    val = 1.0
    while monotonic() < deadline:
        for _ in range(250):
            val = (val * 1.000001 + 1.0) % 1000000.0


class WorkloadConfig(BaseModel):
    cpu_work_ms: float = Field(ge=0, le=500)


class TodoCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    category: str = Field(default="General", max_length=50)


class BatchTaskRequest(BaseModel):
    count: int = Field(default=10, ge=1, le=50)
    cpu_work_ms: float = Field(default=5.0, ge=0.0, le=50.0)


# ─── Web Frontend (Todo App) ────────────────────────────────────────────────
TODO_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Cloud Tasks | Scaled Kubernetes Demo Service</title>
<style>
:root{--bg:#090d16;--panel:#111827;--line:#1f2937;--text:#f3f4f6;--muted:#9ca3af;--blue:#3b82f6;--cyan:#06b6d4;--green:#10b981;--amber:#f59e0b;--red:#ef4444;--purple:#8b5cf6}
*{box-sizing:border-box;margin:0;padding:0}
body{background:radial-gradient(circle at 50% 0,#1e293b 0,#090d16 65%);color:var(--text);font:14px/1.5 Inter,system-ui,-apple-system,sans-serif;min-height:100vh;padding:24px}
.container{max-width:960px;margin:0 auto}
.header{display:flex;justify-content:space-between;align-items:center;margin-bottom:20px;flex-wrap:wrap;gap:12px}
.logo-title{display:flex;align-items:center;gap:12px}
.logo-icon{width:36px;height:36px;border-radius:10px;background:linear-gradient(135deg,var(--cyan),var(--blue));display:grid;place-items:center;font-weight:900;font-size:18px;color:#07111d}
h1{font-size:1.5rem;font-weight:800;letter-spacing:-.02em}
.subtitle{color:var(--muted);font-size:.82rem}
.nav-link{display:inline-flex;align-items:center;gap:6px;background:#1e293b;border:1px solid var(--line);color:var(--cyan);text-decoration:none;padding:7px 14px;border-radius:8px;font-size:.82rem;font-weight:600;transition:all .15s}
.nav-link:hover{background:#334155;border-color:var(--cyan)}

/* Pod Banner */
.pod-banner{background:linear-gradient(135deg,#0f172a,#1e1b4b);border:1px solid #3730a3;border-radius:12px;padding:16px 20px;margin-bottom:20px;display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:12px;align-items:center}
.pod-stat{display:flex;flex-direction:column}
.pod-label{color:#a5b4fc;font-size:.72rem;text-transform:uppercase;letter-spacing:.05em;margin-bottom:4px}
.pod-val{font-size:1.15rem;font-weight:750;display:flex;align-items:center;gap:6px}
.pod-badge{background:#4338ca;color:#e0e7ff;padding:3px 8px;border-radius:6px;font-family:monospace;font-size:.82rem;font-weight:700}
.pulse-dot{width:8px;height:8px;border-radius:50%;background:var(--green);box-shadow:0 0 0 3px #10b98133;animation:pulse 2s infinite}
@keyframes pulse{0%,100%{box-shadow:0 0 0 3px #10b98133}50%{box-shadow:0 0 0 6px #10b98111}}

/* Controls & Add */
.panel{background:#111827;border:1px solid var(--line);border-radius:12px;padding:20px;margin-bottom:20px}
.add-form{display:flex;gap:10px;margin-bottom:16px;flex-wrap:wrap}
.input{flex:1;min-width:200px;background:#1f2937;border:1px solid #374151;color:var(--text);padding:10px 14px;border-radius:8px;font-size:.9rem}
.input:focus{outline:none;border-color:var(--cyan)}
.select{background:#1f2937;border:1px solid #374151;color:var(--text);padding:10px 14px;border-radius:8px;font-size:.85rem}
.btn{background:var(--cyan);color:#07111d;border:0;padding:10px 18px;border-radius:8px;font-weight:700;font-size:.85rem;cursor:pointer;display:inline-flex;align-items:center;gap:6px;transition:opacity .15s}
.btn:hover{opacity:.9}
.btn-batch{background:linear-gradient(135deg,var(--purple),var(--blue));color:#fff}
.btn-surge{background:linear-gradient(135deg,var(--amber),var(--red));color:#fff}

.action-bar{display:flex;justify-content:space-between;align-items:center;padding-top:12px;border-top:1px solid #1f2937;flex-wrap:wrap;gap:10px}
.filters{display:flex;gap:6px}
.filter-btn{background:transparent;border:0;color:var(--muted);padding:5px 10px;border-radius:6px;cursor:pointer;font-size:.8rem;font-weight:600}
.filter-btn.active{background:#1f2937;color:var(--cyan)}

/* Todo Items */
.todo-list{display:flex;flex-direction:column;gap:8px}
.todo-item{display:flex;align-items:center;justify-content:space-between;padding:12px 16px;background:#182234;border:1px solid #1f2937;border-radius:9px;transition:border-color .15s}
.todo-item:hover{border-color:#334155}
.todo-item.done{opacity:.55}
.todo-left{display:flex;align-items:center;gap:12px;flex:1}
.checkbox{width:18px;height:18px;accent-color:var(--cyan);cursor:pointer}
.todo-text{font-size:.92rem;font-weight:500}
.todo-item.done .todo-text{text-decoration:line-through}
.tag{font-size:.7rem;padding:2px 7px;border-radius:4px;font-weight:700;background:#1f2937;color:var(--muted)}
.tag.Deployment{background:#1e3a5f;color:#60a5fa}
.tag.Network{background:#134e4a;color:#2dd4bf}
.tag.Autoscaling{background:#3b1e54;color:#c084fc}
.tag.Performance{background:#451a03;color:#fb923c}
.tag.Workload{background:#3f2c00;color:#facc15}
.todo-right{display:flex;align-items:center;gap:12px}
.todo-time{font-size:.75rem;color:var(--muted);font-family:monospace}
.del-btn{background:transparent;border:0;color:#6b7280;cursor:pointer;font-size:16px;padding:2px 6px;border-radius:4px}
.del-btn:hover{color:var(--red)}

/* Request Log Console */
.log-panel{background:#0b0f19;border:1px solid #1f2937;border-radius:12px;padding:16px}
.log-title{font-size:.8rem;font-weight:700;text-transform:uppercase;color:var(--muted);margin-bottom:10px;display:flex;justify-content:space-between}
.log-table{width:100%;border-collapse:collapse;font-size:.78rem;font-family:ui-monospace,monospace}
.log-table th{text-align:left;color:var(--muted);padding:6px 8px;border-bottom:1px solid #1f2937}
.log-table td{padding:6px 8px;border-bottom:1px solid #141c2c}
.log-pod{color:var(--cyan);font-weight:700}
.log-lat{color:var(--green)}
.log-lat.warn{color:var(--amber)}
.empty-state{text-align:center;padding:30px 0;color:var(--muted);font-size:.9rem}
</style>
</head>
<body>
<div class="container">
  <div class="header">
    <div class="logo-title">
      <div class="logo-icon">&#10003;</div>
      <div>
        <h1>Cloud Tasks Microservice</h1>
        <div class="subtitle">Horizontally Scaled Workload Application &middot; Kubernetes PPO Demo</div>
      </div>
    </div>
    <a href="http://172.21.230.214:30082/" target="_blank" class="nav-link">&#128202; Autoscaler Operations Dashboard &rarr;</a>
  </div>

  <!-- Live Pod Identity Banner -->
  <div class="pod-banner">
    <div class="pod-stat">
      <span class="pod-label">Served By Pod</span>
      <span class="pod-val"><span class="pulse-dot"></span><span id="pod-id" class="pod-badge">loading...</span></span>
    </div>
    <div class="pod-stat">
      <span class="pod-label">Pod IP</span>
      <span class="pod-val" id="pod-ip">&mdash;</span>
    </div>
    <div class="pod-stat">
      <span class="pod-label">Pod Latency</span>
      <span class="pod-val" id="pod-lat">&mdash;</span>
    </div>
    <div class="pod-stat">
      <span class="pod-label">Handled by this Pod</span>
      <span class="pod-val" id="pod-reqs">&mdash;</span>
    </div>
    <div class="pod-stat">
      <span class="pod-label">Pod CPU Load</span>
      <span class="pod-val" id="pod-cpu">&mdash;</span>
    </div>
  </div>

  <!-- Main Todo Panel -->
  <div class="panel">
    <form class="add-form" onsubmit="event.preventDefault(); addTodo();">
      <input id="new-title" class="input" type="text" placeholder="Add a new cloud operational task..." required>
      <select id="new-cat" class="select">
        <option value="Deployment">Deployment</option>
        <option value="Autoscaling">Autoscaling</option>
        <option value="Performance">Performance</option>
        <option value="Network">Network</option>
        <option value="Workload">Workload</option>
      </select>
      <button type="submit" class="btn">&#43; Add Task</button>
    </form>

    <div class="action-bar">
      <div class="filters">
        <button class="filter-btn active" onclick="setFilter('all', this)">All</button>
        <button class="filter-btn" onclick="setFilter('active', this)">Active</button>
        <button class="filter-btn" onclick="setFilter('completed', this)">Completed</button>
      </div>
      <div style="display:flex;gap:8px;flex-wrap:wrap;">
        <button class="btn btn-batch" onclick="triggerBatch(10)">&#9889; Batch Work (10 Tasks)</button>
        <button class="btn btn-surge" onclick="triggerSurge()">&#128293; Simulate 80 RPS Surge</button>
      </div>
    </div>

    <div id="todo-list" class="todo-list" style="margin-top:16px;"></div>
  </div>

  <!-- Request Routing Audit Log -->
  <div class="log-panel">
    <div class="log-title">
      <span>Live Request Routing &amp; Load Balancing Log</span>
      <span style="font-weight:normal;color:#6b7280;">Updates dynamically on every interaction</span>
    </div>
    <table class="log-table">
      <thead>
        <tr>
          <th>Time</th>
          <th>Action</th>
          <th>Responding Pod</th>
          <th>Latency</th>
          <th>Status</th>
        </tr>
      </thead>
      <tbody id="log-body">
        <tr><td colspan="5" class="empty-state">Loading routing data...</td></tr>
      </tbody>
    </table>
  </div>
</div>

<script>
let currentFilter = 'all';
let todosData = [];

async function fetchInfo() {
  try {
    const res = await fetch('/api/info');
    if (!res.ok) return;
    const data = await res.json();
    document.getElementById('pod-id').textContent = data.pod_name;
    document.getElementById('pod-ip').textContent = data.pod_ip;
    document.getElementById('pod-lat').textContent = (data.latency_ms || 0).toFixed(1) + ' ms';
    document.getElementById('pod-reqs').textContent = data.request_count + ' reqs';
    document.getElementById('pod-cpu').textContent = (data.cpu_percent || 0).toFixed(1) + '%';
    renderLogs(data.recent_requests || []);
  } catch (e) {}
}

async function loadTodos() {
  try {
    const res = await fetch('/api/todos');
    if (!res.ok) return;
    const data = await res.json();
    todosData = data.todos || [];
    renderTodos();
    fetchInfo();
  } catch (e) {}
}

function renderTodos() {
  const container = document.getElementById('todo-list');
  const filtered = todosData.filter(t => {
    if (currentFilter === 'active') return !t.completed;
    if (currentFilter === 'completed') return t.completed;
    return true;
  });

  if (!filtered.length) {
    container.innerHTML = '<div class="empty-state">No tasks matching filter.</div>';
    return;
  }

  container.innerHTML = filtered.map(t => `
    <div class="todo-item ${t.completed ? 'done' : ''}">
      <div class="todo-left">
        <input type="checkbox" class="checkbox" ${t.completed ? 'checked' : ''} onchange="toggleTodo(${t.id})">
        <span class="todo-text">${escapeHtml(t.title)}</span>
        <span class="tag ${t.category}">${t.category}</span>
      </div>
      <div class="todo-right">
        <span class="todo-time">${t.created_at || ''}</span>
        <button class="del-btn" title="Delete" onclick="deleteTodo(${t.id})">&times;</button>
      </div>
    </div>
  `).join('');
}

function renderLogs(logs) {
  const tbody = document.getElementById('log-body');
  if (!logs.length) {
    tbody.innerHTML = '<tr><td colspan="5" class="empty-state">No requests recorded yet.</td></tr>';
    return;
  }
  tbody.innerHTML = logs.slice().reverse().map(l => `
    <tr>
      <td>${l.time}</td>
      <td><strong>${escapeHtml(l.action)}</strong></td>
      <td class="log-pod">${escapeHtml(l.pod)}</td>
      <td class="log-lat ${l.latency_ms > 20 ? 'warn' : ''}">${l.latency_ms} ms</td>
      <td><span style="color:#10b981;">${l.status}</span></td>
    </tr>
  `).join('');
}

async function addTodo() {
  const input = document.getElementById('new-title');
  const title = input.value.trim();
  const category = document.getElementById('new-cat').value;
  if (!title) return;
  input.value = '';
  try {
    const res = await fetch('/api/todos', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ title, category })
    });
    if (res.ok) loadTodos();
  } catch (e) {}
}

async function toggleTodo(id) {
  try {
    const res = await fetch(`/api/todos/${id}/toggle`, { method: 'POST' });
    if (res.ok) loadTodos();
  } catch (e) {}
}

async function deleteTodo(id) {
  try {
    const res = await fetch(`/api/todos/${id}`, { method: 'DELETE' });
    if (res.ok) loadTodos();
  } catch (e) {}
}

async function triggerBatch(count) {
  try {
    const res = await fetch('/api/todos/batch', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ count, cpu_work_ms: 5.0 })
    });
    if (res.ok) loadTodos();
  } catch (e) {}
}

async function triggerSurge() {
  alert('Triggering 80 RPS traffic surge to demonstrate Kubernetes scaling! Check the Operations Dashboard to watch the pods scale up.');
  try {
    await fetch('http://172.21.230.214:30082/api/workload', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ scenario: 'spike', rate: 80, cpu_work_ms: 5.0, duration_seconds: 40 })
    });
  } catch (e) {}
}

function setFilter(f, btn) {
  currentFilter = f;
  document.querySelectorAll('.filter-btn').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  renderTodos();
}

function escapeHtml(s) {
  return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

// Initial load + periodic polling to show round-robin load distribution
loadTodos();
setInterval(fetchInfo, 2500);
</script>
</body>
</html>
"""


@app.get("/", response_class=HTMLResponse)
async def todo_web_page():
    return HTMLResponse(content=TODO_HTML)


@app.get("/api/info")
async def pod_info() -> dict[str, object]:
    now = monotonic()
    _trim(now)
    with _cpu_lock:
        cpu = _last_cpu
    recent = list(latencies_ms)
    return {
        "pod_name": POD_NAME,
        "pod_ip": POD_IP,
        "request_count": request_count,
        "cpu_percent": round(cpu, 2),
        "memory_mb": round(process.memory_info().rss / 1024 / 1024, 2),
        "latency_ms": round(sum(recent) / len(recent), 2) if recent else 0.0,
        "uptime_seconds": round(now - started_at, 1),
        "recent_requests": list(_recent_requests),
    }


@app.get("/api/todos")
async def get_todos() -> dict[str, object]:
    started = monotonic()
    _burn_cpu(max(1.0, cpu_work_ms))
    _record_request("GET /api/todos", started)
    with _todo_lock:
        return {"todos": list(_todos), "pod": POD_NAME}


@app.post("/api/todos")
async def add_todo(item: TodoCreate) -> dict[str, object]:
    global _next_id
    started = monotonic()
    _burn_cpu(max(2.0, cpu_work_ms))
    with _todo_lock:
        new_todo = {
            "id": _next_id,
            "title": html.escape(item.title),
            "category": html.escape(item.category),
            "completed": False,
            "created_at": datetime.now().strftime("%H:%M:%S"),
        }
        _next_id += 1
        _todos.append(new_todo)
    _record_request(f"POST /api/todos ({item.category})", started)
    return {"todo": new_todo, "pod": POD_NAME}


@app.post("/api/todos/{todo_id}/toggle")
async def toggle_todo(todo_id: int) -> dict[str, object]:
    started = monotonic()
    _burn_cpu(max(2.0, cpu_work_ms))
    with _todo_lock:
        for t in _todos:
            if t["id"] == todo_id:
                t["completed"] = not t["completed"]
                _record_request(f"TOGGLE todo #{todo_id}", started)
                return {"todo": t, "pod": POD_NAME}
    raise HTTPException(status_code=404, detail="Todo not found")


@app.delete("/api/todos/{todo_id}")
async def delete_todo(todo_id: int) -> dict[str, object]:
    started = monotonic()
    _burn_cpu(max(1.0, cpu_work_ms))
    with _todo_lock:
        for i, t in enumerate(_todos):
            if t["id"] == todo_id:
                _todos.pop(i)
                _record_request(f"DELETE todo #{todo_id}", started)
                return {"status": "deleted", "id": todo_id, "pod": POD_NAME}
    raise HTTPException(status_code=404, detail="Todo not found")


@app.post("/api/todos/batch")
async def batch_todos(req: BatchTaskRequest) -> dict[str, object]:
    started = monotonic()
    _burn_cpu(req.count * req.cpu_work_ms)
    elapsed = _record_request(f"BATCH ({req.count} items)", started)
    return {
        "status": "processed",
        "processed_count": req.count,
        "pod": POD_NAME,
        "latency_ms": round(elapsed, 2),
    }


# ─── Workload / Kubernetes Endpoints ─────────────────────────────────────────
@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/config/workload")
async def configure_workload(config: WorkloadConfig) -> dict[str, float]:
    global cpu_work_ms
    cpu_work_ms = config.cpu_work_ms
    return {"cpu_work_ms": cpu_work_ms}


@app.post("/work")
def work() -> dict[str, object]:
    started = monotonic()
    if cpu_work_ms > 0:
        _burn_cpu(cpu_work_ms)
    _record_request("POST /work", started)
    return {"status": "processed", "cpu_work_ms": str(cpu_work_ms), "pod": POD_NAME}


@app.get("/metrics")
async def metrics() -> dict[str, float | int]:
    now = monotonic()
    _trim(now)
    recent = list(latencies_ms)
    with _cpu_lock:
        cpu = _last_cpu
    return {
        "request_count": request_count,
        "request_rate_rps": round(len(request_times) / RATE_WINDOW_SECONDS, 3),
        "latency_ms": round(sum(recent) / len(recent), 3) if recent else 0.0,
        "uptime_seconds": round(now - started_at, 2),
        "cpu_percent": round(cpu, 2),
        "memory_mb": round(process.memory_info().rss / 1024 / 1024, 2),
        "cpu_work_ms": cpu_work_ms,
        "pod": POD_NAME,
    }


@app.get("/metrics/prometheus")
async def prometheus_metrics() -> Response:
    values = await metrics()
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
