"""Comparative evaluation: Kubernetes HPA vs Reactive PPO vs Predictive (Forecasting + PPO).

Benchmarks all three autoscaling strategies under identical workload scenarios,
evaluating performance (latency, SLO violations) and resource cost (replica-hours, churn).
"""

from pathlib import Path
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from autoscaler.workload_generator import generate_workload, SCENARIOS
from autoscaler.forecast_model import ForecastModel
from autoscaler.observation import build_observation
from autoscaler.sb3_agent import SB3PPOAgent

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = Path(os.getenv("RESULTS_DIR", ROOT / "results"))
MODEL_PATH = Path(os.getenv("MODEL_PATH", OUT_DIR / "ppo_sb3.zip"))

CAPACITY_PER_REPLICA = 60.0
MIN_REPLICAS = 1
MAX_REPLICAS = 5
SLO_LATENCY_MS = 20.0
INTERVAL_SECONDS = 5.0
STARTUP_DELAY_STEPS = 2  # 10 seconds container startup delay


def compute_pod_metrics(rps: float, active_reps: int) -> tuple[float, float]:
    """Compute realistic latency and CPU utilization given active pod capacity."""
    capacity = max(1, active_reps) * CAPACITY_PER_REPLICA
    utilization = rps / capacity
    cpu_percent = min(100.0, max(5.0, utilization * 70.0))

    if utilization <= 0.8:
        latency = 2.0 + 8.0 * utilization
    elif utilization <= 1.0:
        latency = 2.0 + 8.0 * utilization + 25.0 * ((utilization - 0.8) / 0.2) ** 2
    else:
        latency = 35.0 + 60.0 * (utilization - 1.0)

    return float(latency), float(cpu_percent)


def simulate_autoscaler(
    policy_type: str,  # "hpa", "ppo_reactive", "forecasting_ppo"
    workload_trace: np.ndarray,
    startup_delay: int = STARTUP_DELAY_STEPS,
    ppo_agent: SB3PPOAgent | None = None,
) -> dict[str, object]:
    """Simulate autoscaler execution over a discrete-time trace."""
    n_steps = len(workload_trace)
    provisioned = MIN_REPLICAS
    active = MIN_REPLICAS
    pending_pods = []  # (ready_step, count)

    prev_cpu = 15.0
    prev_rps = float(workload_trace[0])
    hpa_last_scale_step = -100
    hpa_cooldown_steps = 3  # 15s cooldown

    # Pre-fit forecaster for predictive mode
    forecaster = ForecastModel().fit(workload_trace[: min(120, n_steps)])

    step_records = []
    latencies = []
    slo_violations = 0
    scaling_events = 0
    overload_steps = 0
    overprovisioned_steps = 0

    for t in range(n_steps):
        # Progress pending pods
        due = sum(cnt for rdy, cnt in pending_pods if rdy <= t)
        active += due
        pending_pods = [(rdy, cnt) for rdy, cnt in pending_pods if rdy > t]

        current_rps = float(workload_trace[t])
        current_latency, current_cpu = compute_pod_metrics(current_rps, active)

        # Scaling Decision based on policy
        target_replicas = provisioned
        action_name = "hold"

        if policy_type == "hpa":
            # Kubernetes HPA: desired = ceil(current * (currentCPU / targetCPU))
            target_cpu = 70.0
            if t - hpa_last_scale_step >= hpa_cooldown_steps:
                hpa_calc = int(np.ceil(provisioned * (current_cpu / target_cpu)))
                # Demand floor check
                demand_calc = int(np.ceil(current_rps / CAPACITY_PER_REPLICA))
                recommended = int(np.clip(max(hpa_calc, demand_calc), MIN_REPLICAS, MAX_REPLICAS))
                if recommended != provisioned:
                    target_replicas = recommended
                    hpa_last_scale_step = t
                    action_name = "scale_up" if target_replicas > provisioned else "scale_down"

        elif policy_type in ("ppo_reactive", "forecasting_ppo"):
            if policy_type == "forecasting_ppo":
                # Multi-step ahead forecast
                history = workload_trace[max(0, t - 6) : t + 1]
                if len(history) < 6:
                    pred_rps = current_rps
                else:
                    pred_rps = float(forecaster.predict(history[-6:], horizon=3)[-1])
            else:
                # Reactive PPO sees no future forecast
                pred_rps = current_rps

            if ppo_agent is not None:
                obs = build_observation(
                    cpu_percent=current_cpu,
                    memory_mb=64.0 + provisioned * 20.0,
                    request_rate_rps=current_rps,
                    predicted_rps=pred_rps,
                    replicas=provisioned,
                    previous_cpu=prev_cpu,
                    previous_rps=prev_rps,
                    max_replicas=MAX_REPLICAS,
                    max_request_rate=250.0,
                )
                action_idx, _, _ = ppo_agent.act(obs, deterministic=True)
                delta = action_idx - 1  # 0 -> -1, 1 -> 0, 2 -> +1
                target_replicas = int(np.clip(provisioned + delta, MIN_REPLICAS, MAX_REPLICAS))
                # Protective demand floor to prevent collapse
                demand_floor = int(np.clip(int(np.ceil(pred_rps / CAPACITY_PER_REPLICA)), MIN_REPLICAS, MAX_REPLICAS))
                target_replicas = max(target_replicas, demand_floor)
                action_name = "scale_up" if target_replicas > provisioned else "scale_down" if target_replicas < provisioned else "hold"

        # Apply scaling delta
        delta = target_replicas - provisioned
        if delta != 0:
            scaling_events += 1
            if delta > 0:
                if startup_delay == 0:
                    active += delta
                else:
                    pending_pods.append((t + startup_delay, delta))
            else:
                reduction = -delta
                updated_pending = []
                for rdy, cnt in pending_pods:
                    cancel = min(cnt, reduction)
                    cnt -= cancel
                    reduction -= cancel
                    if cnt > 0:
                        updated_pending.append((rdy, cnt))
                pending_pods = updated_pending
                active = max(MIN_REPLICAS, active - reduction)
            provisioned = target_replicas

        # Recompute post-decision performance for the interval
        capacity = active * CAPACITY_PER_REPLICA
        utilization = current_rps / max(1.0, capacity)
        lat, cpu = compute_pod_metrics(current_rps, active)

        if lat > SLO_LATENCY_MS or current_rps > capacity:
            slo_violations += 1
        if current_rps > capacity:
            overload_steps += 1
        if utilization < 0.30 and active > 1:
            overprovisioned_steps += 1

        latencies.append(lat)
        prev_cpu = cpu
        prev_rps = current_rps

        step_records.append({
            "step": t,
            "elapsed_seconds": t * INTERVAL_SECONDS,
            "actual_rps": current_rps,
            "active_replicas": active,
            "provisioned_replicas": provisioned,
            "latency_ms": lat,
            "cpu_percent": cpu,
            "action": action_name,
        })

    lat_arr = np.array(latencies)
    summary = {
        "policy": policy_type,
        "mean_latency_ms": round(float(np.mean(lat_arr)), 2),
        "p95_latency_ms": round(float(np.percentile(lat_arr, 95)), 2),
        "p99_latency_ms": round(float(np.percentile(lat_arr, 99)), 2),
        "slo_violations": slo_violations,
        "slo_violation_rate": round(float(slo_violations / n_steps * 100.0), 2),
        "overload_seconds": overload_steps * INTERVAL_SECONDS,
        "overprovisioned_percent": round(float(overprovisioned_steps / n_steps * 100.0), 2),
        "replica_hours": round(float(sum(r["active_replicas"] for r in step_records) * INTERVAL_SECONDS / 3600.0), 4),
        "mean_active_replicas": round(float(np.mean([r["active_replicas"] for r in step_records])), 2),
        "scaling_events": scaling_events,
    }
    return {"summary": summary, "trajectory": pd.DataFrame(step_records)}


def run_comparison() -> pd.DataFrame:
    """Execute head-to-head comparison between HPA, Reactive PPO, and Forecasting + PPO."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    agent = SB3PPOAgent.load(MODEL_PATH) if MODEL_PATH.exists() else None

    summaries = []
    trajectories = {}

    for scenario in SCENARIOS:
        workload = generate_workload(300)
        df_sc = pd.DataFrame([r for r in workload if r["scenario"] == scenario])
        trace = df_sc.request_rate_rps.to_numpy(dtype=float)

        for policy in ("hpa", "ppo_reactive", "forecasting_ppo"):
            res = simulate_autoscaler(
                policy_type=policy,
                workload_trace=trace,
                startup_delay=STARTUP_DELAY_STEPS,
                ppo_agent=agent,
            )
            item = dict(res["summary"])
            item["scenario"] = scenario
            summaries.append(item)
            trajectories[(scenario, policy)] = res["trajectory"]

    df_summary = pd.DataFrame(summaries)
    csv_path = OUT_DIR / "autoscaler_comparison.csv"
    df_summary.to_csv(csv_path, index=False)
    print(f"Saved autoscaler comparison results to {csv_path}")

    # Generate multi-panel research visualization
    fig, axes = plt.subplots(2, 2, figsize=(15, 10), constrained_layout=True)

    # 1. Trajectory comparison on Spike Workload
    ax1 = axes[0, 0]
    spike_hpa = trajectories[("spike", "hpa")]
    spike_ppo = trajectories[("spike", "ppo_reactive")]
    spike_fore = trajectories[("spike", "forecasting_ppo")]

    ax1.plot(spike_hpa.elapsed_seconds, spike_hpa.actual_rps, label="Workload (RPS)", color="#888888", ls=":", lw=1.5)
    ax1.step(spike_hpa.elapsed_seconds, spike_hpa.active_replicas * CAPACITY_PER_REPLICA, label="HPA Capacity", color="#d62728", lw=1.8, where="post")
    ax1.step(spike_ppo.elapsed_seconds, spike_ppo.active_replicas * CAPACITY_PER_REPLICA, label="Reactive PPO Capacity", color="#ff7f0e", lw=1.8, where="post")
    ax1.step(spike_fore.elapsed_seconds, spike_fore.active_replicas * CAPACITY_PER_REPLICA, label="Forecast + PPO Capacity", color="#2ca02c", lw=2.2, where="post")
    ax1.set_title("Spike Workload: Pod Capacity Tracking (10s Startup Delay)", fontsize=11, fontweight="bold")
    ax1.set_xlabel("Time (seconds)")
    ax1.set_ylabel("Capacity / Demand (RPS)")
    ax1.grid(alpha=0.3)
    ax1.legend(loc="upper left")

    # 2. Latency comparison (P95 Latency)
    ax2 = axes[0, 1]
    pvt_lat = df_summary.pivot(index="scenario", columns="policy", values="p95_latency_ms")
    pvt_lat = pvt_lat[["hpa", "ppo_reactive", "forecasting_ppo"]]
    pvt_lat.plot(kind="bar", ax=ax2, colormap="tab10", width=0.75)
    ax2.axhline(SLO_LATENCY_MS, color="black", linestyle="--", label="SLO Threshold (20ms)")
    ax2.set_title("P95 Latency by Autoscaler Strategy", fontsize=11, fontweight="bold")
    ax2.set_xlabel("Workload Scenario")
    ax2.set_ylabel("P95 Latency (ms)")
    ax2.grid(alpha=0.3)
    ax2.legend(["HPA", "Reactive PPO", "Forecast + PPO", "SLO Target"])

    # 3. SLO Violation Rate comparison
    ax3 = axes[1, 0]
    pvt_slo = df_summary.pivot(index="scenario", columns="policy", values="slo_violation_rate")
    pvt_slo = pvt_slo[["hpa", "ppo_reactive", "forecasting_ppo"]]
    pvt_slo.plot(kind="bar", ax=ax3, colormap="viridis", width=0.75)
    ax3.set_title("SLO Violation Rate (%) across Scenarios", fontsize=11, fontweight="bold")
    ax3.set_xlabel("Workload Scenario")
    ax3.set_ylabel("SLO Violations (%)")
    ax3.grid(alpha=0.3)
    ax3.legend(["HPA", "Reactive PPO", "Forecast + PPO"])

    # 4. Resource Cost (Replica-Hours) vs Churn (Scaling Events)
    ax4 = axes[1, 1]
    for policy, color, marker in (
        ("hpa", "#d62728", "o"),
        ("ppo_reactive", "#ff7f0e", "s"),
        ("forecasting_ppo", "#2ca02c", "^"),
    ):
        sub = df_summary[df_summary.policy == policy]
        ax4.scatter(
            sub.replica_hours,
            sub.scaling_events,
            s=120,
            color=color,
            marker=marker,
            label=policy.upper(),
            edgecolors="black",
        )
        for _, row in sub.iterrows():
            ax4.annotate(row["scenario"], (row["replica_hours"] + 0.002, row["scaling_events"] + 0.5), fontsize=8)

    ax4.set_title("Operational Trade-off: Resource Hours vs Scaling Churn", fontsize=11, fontweight="bold")
    ax4.set_xlabel("Resource Consumption (Replica-Hours)")
    ax4.set_ylabel("Total Scaling Actions (Churn)")
    ax4.grid(alpha=0.3)
    ax4.legend()

    plot_path = OUT_DIR / "autoscaler_comparison.png"
    fig.savefig(plot_path, dpi=150)
    plt.close(fig)
    print(f"Saved autoscaler comparison plot to {plot_path}")
    print("\nComparison Summary Table:")
    print(df_summary[["scenario", "policy", "mean_latency_ms", "p95_latency_ms", "slo_violation_rate", "replica_hours", "scaling_events"]].to_string(index=False))
    return df_summary


if __name__ == "__main__":
    run_comparison()
