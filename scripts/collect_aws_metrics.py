"""Collect real-time metrics, Kubernetes pod scaling telemetry, RBAC checks, and Prometheus data from live AWS EC2."""

import csv
import json
import time
from pathlib import Path
import requests

EC2_BASE = "http://32.202.60.12:8002"
TUNNEL_BASE = "https://bigger-horizon-bath-rug.trycloudflare.com"
NODEPORT_METRICS = "http://32.202.60.12:30081/metrics"

OUT_DIR = Path("/home/itinn/autoscaler-model/verification/aws_live_metrics")
OUT_DIR.mkdir(parents=True, exist_ok=True)


def check_endpoints():
    endpoints = [
        ("Cloudflare HTTPS Dashboard", f"{TUNNEL_BASE}/api/health"),
        ("Cloudflare HTTPS Target App Proxy", f"{TUNNEL_BASE}/target/"),
        ("Cloudflare HTTPS Target Todo API", f"{TUNNEL_BASE}/target/api/todos"),
        ("Cloudflare HTTPS Controller Docs", f"{TUNNEL_BASE}/proxy/controller/docs"),
        ("Cloudflare HTTPS Prometheus View", f"{TUNNEL_BASE}/proxy/prometheus/"),
        ("Direct EC2 Dashboard Health", f"{EC2_BASE}/api/health"),
        ("Direct EC2 NodePort Metrics", NODEPORT_METRICS),
    ]
    results = []
    for name, url in endpoints:
        t0 = time.perf_counter()
        try:
            r = requests.get(url, timeout=10)
            ms = round((time.perf_counter() - t0) * 1000, 1)
            results.append({"name": name, "url": url, "status": r.status_code, "latency_ms": ms})
        except Exception as e:
            ms = round((time.perf_counter() - t0) * 1000, 1)
            results.append({"name": name, "url": url, "status": f"ERR: {e}", "latency_ms": ms})
    return results


def main():
    print("1. Checking live AWS & Cloudflare Tunnel endpoints...")
    ep_results = check_endpoints()
    for row in ep_results:
        print(f"   {row['name']}: HTTP {row['status']} ({row['latency_ms']} ms)")

    print("2. Authenticating as Admin and Reviewer for RBAC & Session checks...")
    t0 = time.perf_counter()
    adm_login = requests.post(f"{EC2_BASE}/api/auth/login", json={"username": "admin", "password": "Admin@2026"}, timeout=10)
    adm_login.raise_for_status()
    adm_ms = round((time.perf_counter() - t0) * 1000, 1)
    adm_tok = adm_login.json()["token"]
    adm_hdr = {"Authorization": f"Bearer {adm_tok}"}

    rev_login = requests.post(f"{EC2_BASE}/api/auth/login", json={"username": "reviewer", "password": "Reviewer@2026"}, timeout=10)
    rev_login.raise_for_status()
    rev_tok = rev_login.json()["token"]
    rev_hdr = {"Authorization": f"Bearer {rev_tok}"}

    # Verify RBAC lockouts on live AWS
    rbac_checks = {
        "unauth_state_status": requests.get(f"{EC2_BASE}/api/state", timeout=8).status_code,
        "reviewer_pod_scale_status": requests.post(f"{EC2_BASE}/api/pods/scale", headers=rev_hdr, json={"direction": "up"}, timeout=8).status_code,
        "reviewer_workload_status": requests.post(f"{EC2_BASE}/api/workload", headers=rev_hdr, json={"scenario": "spike", "rate": 50, "duration_seconds": 10}, timeout=8).status_code,
        "reviewer_admin_users_status": requests.get(f"{EC2_BASE}/api/admin/users", headers=rev_hdr, timeout=8).status_code,
        "admin_login_latency_ms": adm_ms,
    }
    print("   RBAC checks:", rbac_checks)

    # Ensure auto mode and predictive policy
    requests.post(f"{EC2_BASE}/api/mode", headers=adm_hdr, json={"mode": "forecasting_ppo"}, timeout=8).raise_for_status()
    requests.post(f"{EC2_BASE}/api/pods/auto", headers=adm_hdr, timeout=8).raise_for_status()

    print("3. Testing Direct Pod Up/Down Control on live AWS Kubernetes...")
    up_res = requests.post(f"{EC2_BASE}/api/pods/scale", headers=adm_hdr, json={"direction": "up"}, timeout=10).json()
    time.sleep(2)
    down_res = requests.post(f"{EC2_BASE}/api/pods/scale", headers=adm_hdr, json={"direction": "down"}, timeout=10).json()
    auto_res = requests.post(f"{EC2_BASE}/api/pods/auto", headers=adm_hdr, timeout=10).json()
    direct_scale_log = {"scale_up": up_res, "scale_down": down_res, "resume_auto": auto_res}
    print("   Direct scale:", json.dumps(direct_scale_log))

    # Give cluster 3s settle before burst workload test
    time.sleep(3)

    print("4. Dispatching 40s Flash Spike (150 RPS, 8.0ms CPU work) + 35s Recovery observation on live AWS...")
    wl_res = requests.post(
        f"{EC2_BASE}/api/workload",
        headers=adm_hdr,
        json={"scenario": "spike", "rate": 150, "duration_seconds": 40, "cpu_work_ms": 8.0},
        timeout=10,
    )
    wl_res.raise_for_status()

    samples = []
    start_ts = time.time()
    for i in range(40):  # ~75-80s total (~2s interval)
        loop_t = time.time()
        try:
            st = requests.get(f"{EC2_BASE}/api/state?horizon=3", headers=adm_hdr, timeout=10).json()
            t = st.get("target", {})
            c = st.get("controller", {})
            reps = st.get("replicas", [])
            wl = st.get("workload", {})
            traj = c.get("predicted_trajectory", [0, 0, 0])
            row = {
                "step": i + 1,
                "elapsed_s": round(time.time() - start_ts, 2),
                "timestamp": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime()),
                "workload_running": bool(wl.get("running", False)),
                "observed_rps": float(c.get("request_rate_rps", t.get("request_rate_rps", 0.0))),
                "predicted_rps": float(c.get("predicted_rps", 0.0)),
                "pred_t1": float(traj[0]) if len(traj) > 0 else 0.0,
                "pred_t2": float(traj[1]) if len(traj) > 1 else 0.0,
                "pred_t3": float(traj[2]) if len(traj) > 2 else 0.0,
                "latency_ms": float(t.get("latency_ms", 0.0)),
                "cpu_percent": float(c.get("cpu_percent", t.get("cpu_percent", 0.0))),
                "memory_mb": float(c.get("memory_mb", t.get("memory_mb", 0.0))),
                "current_replicas": int(c.get("current_replicas", 1)),
                "recommended_replicas": int(c.get("recommended_replicas", 1)),
                "actual_k8s_replicas": int(c.get("actual_kubernetes_replicas", 1)),
                "prometheus_up_pods": len(reps),
                "action": c.get("action", "hold"),
                "proactive_scale": bool(c.get("proactive_scale", False)),
                "scaling_applied": bool(c.get("scaling_applied", False)),
                "trend": c.get("trend", "steady"),
                "cooldown_remaining": float(c.get("scale_cooldown_remaining", 0.0)),
                "policy_reason": c.get("policy_reason", ""),
            }
            samples.append(row)
            print(
                f"   [{row['elapsed_s']:5.1f}s] RPS={row['observed_rps']:6.1f} Pred={row['predicted_rps']:6.1f} "
                f"Lat={row['latency_ms']:5.1f}ms CPU={row['cpu_percent']:5.1f}% "
                f"Pods={row['actual_k8s_replicas']} (prom_up={row['prometheus_up_pods']}) Action={row['action']}"
            )
        except Exception as e:
            print(f"   Poll error at step {i+1}: {e}")
        spent = time.time() - loop_t
        if spent < 1.9:
            time.sleep(1.9 - spent)

    print("5. Fetching Prometheus scrape targets, metrics, and security audit trail...")
    prom_targets = requests.get(f"{EC2_BASE}/proxy/prometheus/api/v1/targets", timeout=8).json()
    prom_metrics = requests.get(
        f"{EC2_BASE}/proxy/prometheus/api/v1/query",
        params={"query": '{__name__=~"autoscaler_.*|up"}'},
        timeout=8,
    ).json()
    audit_logs = requests.get(f"{EC2_BASE}/api/admin/audit-logs?limit=25", headers=adm_hdr, timeout=8).json()
    users_list = requests.get(f"{EC2_BASE}/api/admin/users", headers=adm_hdr, timeout=8).json()

    # Logout test tokens cleanly
    requests.post(f"{EC2_BASE}/api/auth/logout", headers=adm_hdr, timeout=5)
    requests.post(f"{EC2_BASE}/api/auth/logout", headers=rev_hdr, timeout=5)

    # Write CSV timeseries
    csv_path = OUT_DIR / "aws_live_timeseries.csv"
    if samples:
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(samples[0].keys()))
            writer.writeheader()
            writer.writerows(samples)

    # Write complete summary JSON
    latencies = [s["latency_ms"] for s in samples if s["observed_rps"] > 0]
    rps_vals = [s["observed_rps"] for s in samples]
    pred_vals = [s["predicted_rps"] for s in samples]
    pod_vals = [s["actual_k8s_replicas"] for s in samples]
    cpu_vals = [s["cpu_percent"] for s in samples]
    slo_breaches = sum(1 for s in samples if s["latency_ms"] > 200.0)

    summary = {
        "captured_at": time.strftime("%Y-%m-%d %H:%M:%S %Z", time.localtime()),
        "ec2_ip": "32.202.60.12",
        "tunnel_url": TUNNEL_BASE,
        "endpoints": ep_results,
        "rbac_checks": rbac_checks,
        "direct_pod_control": direct_scale_log,
        "live_workload_summary": {
            "scenario": "spike (150 RPS, 40s burst + recovery)",
            "total_samples": len(samples),
            "duration_observed_s": samples[-1]["elapsed_s"] if samples else 0,
            "peak_observed_rps": max(rps_vals) if rps_vals else 0,
            "peak_predicted_rps": max(pred_vals) if pred_vals else 0,
            "min_pods": min(pod_vals) if pod_vals else 1,
            "peak_k8s_replicas": max(pod_vals) if pod_vals else 1,
            "peak_prometheus_up_pods": max((s["prometheus_up_pods"] for s in samples), default=1),
            "peak_cpu_percent": max(cpu_vals) if cpu_vals else 0,
            "mean_active_latency_ms": round(sum(latencies) / len(latencies), 2) if latencies else 0,
            "max_latency_ms": max((s["latency_ms"] for s in samples), default=0),
            "slo_breaches_over_200ms": slo_breaches,
            "scale_up_events": sum(1 for s in samples if s["action"] == "scale_up" and s["scaling_applied"]),
            "scale_down_events": sum(1 for s in samples if s["action"] == "scale_down" and s["scaling_applied"]),
        },
        "prometheus_active_targets": [
            {
                "job": t.get("labels", {}).get("job"),
                "pod": t.get("labels", {}).get("pod", t.get("labels", {}).get("instance")),
                "health": t.get("health"),
                "lastScrapeDuration": t.get("lastScrapeDuration"),
            }
            for t in prom_targets.get("data", {}).get("activeTargets", [])
        ],
        "prometheus_live_samples": [
            {
                "metric": m.get("metric", {}).get("__name__"),
                "job": m.get("metric", {}).get("job"),
                "pod": m.get("metric", {}).get("pod", m.get("metric", {}).get("instance")),
                "value": m.get("value", ["", ""])[1],
            }
            for m in prom_metrics.get("data", {}).get("result", [])
        ],
        "users_count": len(users_list),
        "recent_audit_logs": [
            {k: ("redacted" if k == "ip_address" else v) for k, v in entry.items()}
            for entry in audit_logs[:15]
        ],
    }

    json_path = OUT_DIR / "aws_live_metrics_summary.json"
    json_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"\nSaved {csv_path} and {json_path}")


if __name__ == "__main__":
    main()
