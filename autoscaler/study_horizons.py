"""Study the impact of prediction horizons under scaling delay and forecast uncertainty.

Simulates Kubernetes autoscaling across varying:
- Prediction horizons H in {1, 2, 3, 5, 8, 12} intervals
- Pod startup delays tau in {0, 1, 2, 4} intervals (0s, 5s, 10s, 20s)
- Forecast uncertainty levels sigma in {0.0, 0.05, 0.15, 0.30} (0% to 30% error)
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

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = Path(os.getenv("RESULTS_DIR", ROOT / "results"))
CAPACITY_PER_REPLICA = 60.0
MIN_REPLICAS = 1
MAX_REPLICAS = 5
SLO_LATENCY_MS = 20.0
INTERVAL_SECONDS = 5.0


def simulate_horizon_run(
    workload_trace: np.ndarray,
    horizon: int,
    startup_delay: int,
    uncertainty: float,
    seed: int = 42,
) -> dict[str, float]:
    """Run discrete simulation for one (horizon, startup_delay, uncertainty) parameter tuple."""
    rng = np.random.default_rng(seed)
    n_steps = len(workload_trace)

    # Precompute forecasts with recursive Ridge and added uncertainty noise
    model = ForecastModel().fit(workload_trace[: min(120, n_steps)])
    forecasts = np.zeros(n_steps)
    for t in range(n_steps):
        history = workload_trace[max(0, t - 6) : t + 1]
        if len(history) < 6:
            pred = float(workload_trace[t])
        else:
            pred = float(model.predict(history[-6:], horizon)[-1])
        # Add forecast uncertainty
        if uncertainty > 0.0:
            noise = rng.normal(0, uncertainty * max(10.0, pred))
            pred = max(0.0, pred + noise)
        forecasts[t] = pred

    provisioned = MIN_REPLICAS
    active = MIN_REPLICAS
    pending_pods = []  # (ready_interval, delta)

    latencies = []
    slo_violations = 0
    overload_duration = 0
    scaling_events = 0
    replica_intervals = 0

    for t in range(n_steps):
        # Progress pending pods
        due = sum(cnt for rdy, cnt in pending_pods if rdy <= t)
        active += due
        pending_pods = [(rdy, cnt) for rdy, cnt in pending_pods if rdy > t]

        # Anticipatory scaling decision based on forecast
        anticipated_demand = forecasts[t]
        needed_replicas = int(
            np.clip(
                int(np.ceil(anticipated_demand / CAPACITY_PER_REPLICA)),
                MIN_REPLICAS,
                MAX_REPLICAS,
            )
        )

        delta = needed_replicas - provisioned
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
            provisioned = needed_replicas

        actual_rps = workload_trace[t]
        capacity = active * CAPACITY_PER_REPLICA
        utilization = actual_rps / max(1.0, capacity)

        if utilization <= 0.8:
            lat = 2.0 + 8.0 * utilization
        elif utilization <= 1.0:
            lat = 2.0 + 8.0 * utilization + 25.0 * ((utilization - 0.8) / 0.2) ** 2
        else:
            lat = 35.0 + 60.0 * (utilization - 1.0)
            overload_duration += 1

        if lat > SLO_LATENCY_MS or actual_rps > capacity:
            slo_violations += 1

        latencies.append(lat)
        replica_intervals += active

    lat_arr = np.array(latencies)
    return {
        "mean_latency_ms": round(float(np.mean(lat_arr)), 2),
        "p95_latency_ms": round(float(np.percentile(lat_arr, 95)), 2),
        "p99_latency_ms": round(float(np.percentile(lat_arr, 99)), 2),
        "slo_violation_rate": round(float(slo_violations / n_steps), 4),
        "slo_violations": slo_violations,
        "overload_seconds": overload_duration * INTERVAL_SECONDS,
        "scaling_churn": scaling_events,
        "replica_hours": round(float(replica_intervals * INTERVAL_SECONDS / 3600.0), 4),
        "mean_active_replicas": round(float(replica_intervals / n_steps), 2),
    }


def run_horizon_study(
    horizons=(1, 2, 3, 5, 8, 12),
    delays=(0, 1, 2, 4),
    uncertainties=(0.0, 0.05, 0.15, 0.30),
) -> pd.DataFrame:
    """Execute complete parameter sweep and export data and figures."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    records = []

    # Generate test workloads across scenarios
    scenarios_data = {}
    for sc in SCENARIOS:
        workload = generate_workload(360)
        df_sc = pd.DataFrame([r for r in workload if r["scenario"] == sc])
        scenarios_data[sc] = df_sc.request_rate_rps.to_numpy(dtype=float)

    for sc, trace in scenarios_data.items():
        for h in horizons:
            for d in delays:
                for unc in uncertainties:
                    metrics = simulate_horizon_run(
                        workload_trace=trace,
                        horizon=h,
                        startup_delay=d,
                        uncertainty=unc,
                    )
                    records.append({
                        "scenario": sc,
                        "horizon": h,
                        "horizon_seconds": h * INTERVAL_SECONDS,
                        "startup_delay_intervals": d,
                        "startup_delay_seconds": d * INTERVAL_SECONDS,
                        "forecast_uncertainty": unc,
                        **metrics,
                    })

    df_results = pd.DataFrame(records)
    csv_path = OUT_DIR / "study_horizons.csv"
    df_results.to_csv(csv_path, index=False)
    print(f"Saved horizon study metrics to {csv_path}")

    # Plot research figures
    fig, axes = plt.subplots(2, 2, figsize=(14, 10), constrained_layout=True)

    # 1. SLO Violations vs Horizon for different startup delays (at uncertainty=0.05)
    subset_delays = df_results[
        (df_results.forecast_uncertainty == 0.05) & (df_results.scenario == "spike")
    ]
    ax1 = axes[0, 0]
    for d in delays:
        sub = subset_delays[subset_delays.startup_delay_intervals == d].sort_values("horizon")
        ax1.plot(
            sub.horizon,
            sub.slo_violation_rate * 100.0,
            marker="o",
            label=f"Startup Delay = {d * 5}s ({d} intervals)",
            lw=2,
        )
    ax1.set_title("SLO Violations vs Horizon (Spike Workload, 5% Noise)", fontsize=11, fontweight="bold")
    ax1.set_xlabel("Prediction Horizon (intervals)")
    ax1.set_ylabel("SLO Violation Rate (%)")
    ax1.grid(alpha=0.3)
    ax1.legend()

    # 2. P95 Latency vs Forecast Uncertainty (for different horizons at delay=2)
    subset_unc = df_results[
        (df_results.startup_delay_intervals == 2) & (df_results.scenario == "spike")
    ]
    ax2 = axes[0, 1]
    for h in (1, 3, 6, 12):
        sub = subset_unc[subset_unc.horizon == h].sort_values("forecast_uncertainty")
        ax2.plot(
            sub.forecast_uncertainty * 100.0,
            sub.p95_latency_ms,
            marker="s",
            label=f"Horizon H = {h} ({h*5}s)",
            lw=2,
        )
    ax2.set_title("P95 Latency vs Forecast Uncertainty (10s Startup Delay)", fontsize=11, fontweight="bold")
    ax2.set_xlabel("Forecast Uncertainty / Error (%)")
    ax2.set_ylabel("P95 Latency (ms)")
    ax2.grid(alpha=0.3)
    ax2.legend()

    # 3. Resource Cost (Replica-Hours) vs Horizon
    ax3 = axes[1, 0]
    for sc in SCENARIOS:
        sub_cost = df_results[
            (df_results.scenario == sc)
            & (df_results.startup_delay_intervals == 1)
            & (df_results.forecast_uncertainty == 0.05)
        ].sort_values("horizon")
        ax3.plot(sub_cost.horizon, sub_cost.replica_hours, marker="^", label=f"Scenario: {sc}", lw=1.8)
    ax3.set_title("Resource Consumption (Replica-Hours) vs Horizon", fontsize=11, fontweight="bold")
    ax3.set_xlabel("Prediction Horizon (intervals)")
    ax3.set_ylabel("Replica-Hours")
    ax3.grid(alpha=0.3)
    ax3.legend()

    # 4. Scaling Churn (Oscillations) vs Horizon across Uncertainty Levels
    ax4 = axes[1, 1]
    for unc in uncertainties:
        sub_churn = df_results[
            (df_results.scenario == "periodic")
            & (df_results.startup_delay_intervals == 1)
            & (df_results.forecast_uncertainty == unc)
        ].sort_values("horizon")
        ax4.plot(
            sub_churn.horizon,
            sub_churn.scaling_churn,
            marker="d",
            label=f"Uncertainty: {int(unc*100)}%",
            lw=1.8,
        )
    ax4.set_title("Autoscaling Churn vs Horizon (Periodic Workload)", fontsize=11, fontweight="bold")
    ax4.set_xlabel("Prediction Horizon (intervals)")
    ax4.set_ylabel("Scaling Events Count")
    ax4.grid(alpha=0.3)
    ax4.legend()

    plot_path = OUT_DIR / "study_horizons.png"
    fig.savefig(plot_path, dpi=150)
    plt.close(fig)
    print(f"Saved horizon study plots to {plot_path}")
    return df_results


if __name__ == "__main__":
    run_horizon_study()
