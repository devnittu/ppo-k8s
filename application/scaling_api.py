"""Modern task management demo web application with Prometheus metrics."""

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

app = FastAPI(title="TaskFlow Demo Application", version="1.0.0")
started_at = monotonic()
request_count = 0
request_times: deque[float] = deque(maxlen=2000)
latencies_ms: deque[float] = deque(maxlen=2000)
process = psutil.Process()
RATE_WINDOW_SECONDS = 10
cpu_work_ms = float(os.getenv("CPU_WORK_MS", "8.0"))
POD_NAME = os.getenv("HOSTNAME", socket.gethostname())
try:
    POD_IP = socket.gethostbyname(POD_NAME)
except Exception:
    POD_IP = "127.0.0.1"

# Background CPU tracker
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

# In-memory realistic task store
_todo_lock = threading.Lock()
_todos = [
    {
        "id": 1,
        "title": "Review product roadmap and quarterly milestones",
        "category": "Work",
        "completed": True,
        "created_at": "09:00",
    },
    {
        "id": 2,
        "title": "Design interactive customer onboarding walkthrough",
        "category": "Design",
        "completed": True,
        "created_at": "09:30",
    },
    {
        "id": 3,
        "title": "Prepare financial summary for leadership meeting",
        "category": "Finance",
        "completed": False,
        "created_at": "10:15",
    },
    {
        "id": 4,
        "title": "Schedule team sync and weekly backlog grooming",
        "category": "Work",
        "completed": False,
        "created_at": "11:00",
    },
    {
        "id": 5,
        "title": "Order replacement mechanical keyboard switches",
        "category": "Personal",
        "completed": False,
        "created_at": "12:30",
    },
]
_next_id = 6

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)


def _trim(now: float) -> None:
    while request_times and request_times[0] < now - RATE_WINDOW_SECONDS:
        request_times.popleft()


def _record_request(started: float) -> float:
    global request_count
    elapsed = (monotonic() - started) * 1000.0
    request_count += 1
    request_times.append(started)
    latencies_ms.append(elapsed)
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
    category: str = Field(default="Work", max_length=50)


class BatchTaskRequest(BaseModel):
    count: int = Field(default=10, ge=1, le=50)
    cpu_work_ms: float = Field(default=5.0, ge=0.0, le=50.0)


# ─── Web Frontend (Clean Demo App) ───────────────────────────────────────────
TODO_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>TaskFlow &mdash; Modern Task Manager</title>
<style>
:root {
  --bg: #090d16;
  --panel: #111827;
  --panel-hover: #182234;
  --line: #1f2937;
  --line-light: #374151;
  --text: #f3f4f6;
  --muted: #9ca3af;
  --blue: #3b82f6;
  --cyan: #06b6d4;
  --green: #10b981;
  --amber: #f59e0b;
  --rose: #f43f5e;
  --purple: #8b5cf6;
}
* { box-sizing: border-box; margin: 0; padding: 0; }
body {
  background: radial-gradient(circle at 50% 0, #1e293b 0, #090d16 65%);
  color: var(--text);
  font: 14px/1.5 Inter, system-ui, -apple-system, sans-serif;
  min-height: 100vh;
  padding: 32px 16px;
}
.container { max-width: 760px; margin: 0 auto; }

/* Header */
.header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 24px;
}
.logo-title {
  display: flex;
  align-items: center;
  gap: 14px;
}
.logo-icon {
  width: 42px;
  height: 42px;
  border-radius: 12px;
  background: linear-gradient(135deg, var(--cyan), var(--blue));
  display: grid;
  place-items: center;
  font-weight: 900;
  font-size: 20px;
  color: #07111d;
  box-shadow: 0 4px 14px rgba(6, 182, 212, 0.25);
}
h1 { font-size: 1.6rem; font-weight: 800; letter-spacing: -0.02em; }
.subtitle { color: var(--muted); font-size: 0.85rem; margin-top: 2px; }

/* Stats Bar */
.stats-grid {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 12px;
  margin-bottom: 20px;
}
.stat-card {
  background: var(--panel);
  border: 1px solid var(--line);
  border-radius: 10px;
  padding: 14px 16px;
  display: flex;
  flex-direction: column;
}
.stat-label {
  font-size: 0.72rem;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  color: var(--muted);
  margin-bottom: 4px;
  font-weight: 600;
}
.stat-num {
  font-size: 1.35rem;
  font-weight: 800;
  color: var(--text);
}
.stat-num.active { color: var(--cyan); }
.stat-num.completed { color: var(--green); }

/* Progress Card */
.progress-card {
  background: var(--panel);
  border: 1px solid var(--line);
  border-radius: 10px;
  padding: 14px 18px;
  margin-bottom: 20px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.progress-header {
  display: flex;
  justify-content: space-between;
  font-size: 0.8rem;
  font-weight: 600;
  color: var(--muted);
}
.progress-track {
  width: 100%;
  height: 8px;
  background: #1f2937;
  border-radius: 999px;
  overflow: hidden;
}
.progress-fill {
  height: 100%;
  background: linear-gradient(90deg, var(--cyan), var(--green));
  width: 0%;
  transition: width 0.3s ease;
}

/* Main Panel */
.panel {
  background: var(--panel);
  border: 1px solid var(--line);
  border-radius: 14px;
  padding: 24px;
  box-shadow: 0 10px 30px rgba(0, 0, 0, 0.3);
}

/* Add Form */
.add-form {
  display: flex;
  gap: 10px;
  margin-bottom: 20px;
  flex-wrap: wrap;
}
.input {
  flex: 1;
  min-width: 220px;
  background: #1f2937;
  border: 1px solid var(--line-light);
  color: var(--text);
  padding: 11px 16px;
  border-radius: 9px;
  font-size: 0.92rem;
  transition: border-color 0.15s;
}
.input:focus {
  outline: none;
  border-color: var(--cyan);
}
.select {
  background: #1f2937;
  border: 1px solid var(--line-light);
  color: var(--text);
  padding: 11px 14px;
  border-radius: 9px;
  font-size: 0.88rem;
  cursor: pointer;
}
.select:focus { outline: none; border-color: var(--cyan); }
.btn {
  background: var(--cyan);
  color: #07111d;
  border: 0;
  padding: 11px 20px;
  border-radius: 9px;
  font-weight: 700;
  font-size: 0.88rem;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  transition: all 0.15s;
}
.btn:hover {
  background: #22d3ee;
  transform: translateY(-1px);
}
.btn-subtle {
  background: transparent;
  color: var(--muted);
  border: 1px solid var(--line);
  padding: 7px 12px;
  border-radius: 7px;
  font-size: 0.8rem;
  cursor: pointer;
  font-weight: 600;
  transition: all 0.15s;
}
.btn-subtle:hover {
  color: var(--text);
  border-color: var(--muted);
}

/* Action & Filter Bar */
.action-bar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding-bottom: 16px;
  margin-bottom: 16px;
  border-bottom: 1px solid var(--line);
  flex-wrap: wrap;
  gap: 10px;
}
.filters { display: flex; gap: 6px; }
.filter-btn {
  background: transparent;
  border: 0;
  color: var(--muted);
  padding: 6px 12px;
  border-radius: 6px;
  cursor: pointer;
  font-size: 0.82rem;
  font-weight: 600;
  transition: all 0.15s;
}
.filter-btn:hover { color: var(--text); }
.filter-btn.active {
  background: #1f2937;
  color: var(--cyan);
}

/* Todo List */
.todo-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.todo-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 14px 18px;
  background: var(--panel-hover);
  border: 1px solid var(--line);
  border-radius: 10px;
  transition: all 0.15s ease;
}
.todo-item:hover {
  border-color: #374151;
  transform: translateX(2px);
}
.todo-item.done {
  opacity: 0.55;
}
.todo-left {
  display: flex;
  align-items: center;
  gap: 14px;
  flex: 1;
}
.checkbox {
  width: 20px;
  height: 20px;
  accent-color: var(--cyan);
  cursor: pointer;
  border-radius: 6px;
}
.todo-text {
  font-size: 0.94rem;
  font-weight: 500;
  color: var(--text);
  transition: all 0.15s;
}
.todo-item.done .todo-text {
  text-decoration: line-through;
  color: var(--muted);
}
.tag {
  font-size: 0.72rem;
  padding: 3px 8px;
  border-radius: 5px;
  font-weight: 700;
  letter-spacing: 0.02em;
}
.tag.Work { background: #1e3a5f; color: #60a5fa; }
.tag.Personal { background: #064e3b; color: #34d399; }
.tag.Design { background: #3b1e54; color: #c084fc; }
.tag.Finance { background: #451a03; color: #fb923c; }
.tag.Urgent { background: #4c0519; color: #fb7185; }
.todo-right {
  display: flex;
  align-items: center;
  gap: 14px;
}
.todo-time {
  font-size: 0.75rem;
  color: var(--muted);
}
.del-btn {
  background: transparent;
  border: 0;
  color: #6b7280;
  cursor: pointer;
  font-size: 18px;
  line-height: 1;
  padding: 4px 6px;
  border-radius: 4px;
  transition: color 0.15s;
}
.del-btn:hover { color: var(--rose); }
.empty-state {
  text-align: center;
  padding: 40px 0;
  color: var(--muted);
  font-size: 0.95rem;
}

/* Footer */
.footer {
  text-align: center;
  margin-top: 24px;
  color: #6b7280;
  font-size: 0.8rem;
}
</style>
</head>
<body>
<div class="container">
  <!-- Header -->
  <div class="header">
    <div class="logo-title">
      <div class="logo-icon">&#10003;</div>
      <div>
        <h1>TaskFlow</h1>
        <div class="subtitle">Streamlined Daily Tasks &amp; Project Workspace</div>
      </div>
    </div>
  </div>

  <!-- Stats Grid -->
  <div class="stats-grid">
    <div class="stat-card">
      <span class="stat-label">Total Tasks</span>
      <span class="stat-num" id="stat-total">0</span>
    </div>
    <div class="stat-card">
      <span class="stat-label">Active</span>
      <span class="stat-num active" id="stat-active">0</span>
    </div>
    <div class="stat-card">
      <span class="stat-label">Completed</span>
      <span class="stat-num completed" id="stat-completed">0</span>
    </div>
    <div class="stat-card">
      <span class="stat-label">Progress</span>
      <span class="stat-num" id="stat-pct">0%</span>
    </div>
  </div>

  <!-- Progress Bar -->
  <div class="progress-card">
    <div class="progress-header">
      <span>Task Completion</span>
      <span id="progress-text">0 of 0 completed</span>
    </div>
    <div class="progress-track">
      <div id="progress-fill" class="progress-fill"></div>
    </div>
  </div>

  <!-- Main Panel -->
  <div class="panel">
    <form class="add-form" onsubmit="event.preventDefault(); addTodo();">
      <input id="new-title" class="input" type="text" placeholder="What needs to be done today?" required>
      <select id="new-cat" class="select">
        <option value="Work">Work</option>
        <option value="Personal">Personal</option>
        <option value="Design">Design</option>
        <option value="Finance">Finance</option>
        <option value="Urgent">Urgent</option>
      </select>
      <button type="submit" class="btn">&#43; Add Task</button>
    </form>

    <div class="action-bar">
      <div class="filters">
        <button class="filter-btn active" onclick="setFilter('all', this)">All</button>
        <button class="filter-btn" onclick="setFilter('active', this)">Active</button>
        <button class="filter-btn" onclick="setFilter('completed', this)">Completed</button>
      </div>
      <button class="btn-subtle" onclick="clearCompleted()">Clear Completed</button>
    </div>

    <div id="todo-list" class="todo-list"></div>
  </div>

  <div class="footer">
    TaskFlow Demo &bull; Fast, Minimalist Productivity
  </div>
</div>

<script>
let currentFilter = 'all';
let todosData = [];

async function loadTodos() {
  try {
    const res = await fetch('/api/todos');
    if (!res.ok) return;
    const data = await res.json();
    todosData = data.todos || [];
    renderTodos();
    updateStats();
  } catch (e) {}
}

function updateStats() {
  const total = todosData.length;
  const completed = todosData.filter(t => t.completed).length;
  const active = total - completed;
  const pct = total === 0 ? 0 : Math.round((completed / total) * 100);

  document.getElementById('stat-total').textContent = total;
  document.getElementById('stat-active').textContent = active;
  document.getElementById('stat-completed').textContent = completed;
  document.getElementById('stat-pct').textContent = pct + '%';
  document.getElementById('progress-text').textContent = `${completed} of ${total} completed`;
  document.getElementById('progress-fill').style.width = pct + '%';
}

function renderTodos() {
  const container = document.getElementById('todo-list');
  const filtered = todosData.filter(t => {
    if (currentFilter === 'active') return !t.completed;
    if (currentFilter === 'completed') return t.completed;
    return true;
  });

  if (!filtered.length) {
    container.innerHTML = '<div class="empty-state">&#10024; No tasks found. Add a new task above!</div>';
    return;
  }

  container.innerHTML = filtered.map(t => `
    <div class="todo-item ${t.completed ? 'done' : ''}">
      <div class="todo-left">
        <input type="checkbox" class="checkbox" ${t.completed ? 'checked' : ''} onchange="toggleTodo(${t.id})">
        <span class="todo-text">${escapeHtml(t.title)}</span>
        <span class="tag ${t.category || 'Work'}">${escapeHtml(t.category || 'Work')}</span>
      </div>
      <div class="todo-right">
        <span class="todo-time">${t.created_at || ''}</span>
        <button class="del-btn" title="Delete task" onclick="deleteTodo(${t.id})">&times;</button>
      </div>
    </div>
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

async function clearCompleted() {
  try {
    const res = await fetch('/api/todos/clear-completed', { method: 'POST' });
    if (res.ok) loadTodos();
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

loadTodos();
</script>
</body>
</html>
"""


@app.get("/", response_class=HTMLResponse)
async def todo_web_page():
    return HTMLResponse(content=TODO_HTML)


@app.get("/api/todos")
async def get_todos() -> dict[str, object]:
    started = monotonic()
    _burn_cpu(max(1.0, cpu_work_ms))
    _record_request(started)
    with _todo_lock:
        return {"todos": list(_todos)}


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
            "created_at": datetime.now().strftime("%H:%M"),
        }
        _next_id += 1
        _todos.append(new_todo)
    _record_request(started)
    return {"todo": new_todo}


@app.post("/api/todos/{todo_id}/toggle")
async def toggle_todo(todo_id: int) -> dict[str, object]:
    started = monotonic()
    _burn_cpu(max(2.0, cpu_work_ms))
    with _todo_lock:
        for t in _todos:
            if t["id"] == todo_id:
                t["completed"] = not t["completed"]
                _record_request(started)
                return {"todo": t}
    raise HTTPException(status_code=404, detail="Task not found")


@app.delete("/api/todos/{todo_id}")
async def delete_todo(todo_id: int) -> dict[str, object]:
    started = monotonic()
    _burn_cpu(max(1.0, cpu_work_ms))
    with _todo_lock:
        for i, t in enumerate(_todos):
            if t["id"] == todo_id:
                _todos.pop(i)
                _record_request(started)
                return {"status": "deleted", "id": todo_id}
    raise HTTPException(status_code=404, detail="Task not found")


@app.post("/api/todos/clear-completed")
async def clear_completed() -> dict[str, object]:
    started = monotonic()
    _burn_cpu(max(2.0, cpu_work_ms))
    with _todo_lock:
        _todos[:] = [t for t in _todos if not t["completed"]]
    _record_request(started)
    return {"status": "cleared"}


@app.post("/api/todos/batch")
async def batch_todos(req: BatchTaskRequest) -> dict[str, object]:
    started = monotonic()
    _burn_cpu(req.count * req.cpu_work_ms)
    elapsed = _record_request(started)
    return {
        "status": "processed",
        "processed_count": req.count,
        "latency_ms": round(elapsed, 2),
    }


# ─── Workload / Metrics Endpoints (Autonomous Autoscaler Infrastructure) ────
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
    _record_request(started)
    return {"status": "processed", "cpu_work_ms": str(cpu_work_ms)}


@app.get("/metrics")
async def metrics() -> dict[str, object]:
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
