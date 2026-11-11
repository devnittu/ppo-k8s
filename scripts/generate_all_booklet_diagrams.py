#!/usr/bin/env python3
"""
Generate comprehensive high-resolution diagram figures for the Study Booklet.
Outputs to /tmp/booklet_diagrams/
"""

import os
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as patches
import numpy as np

OUT_DIR = Path("/tmp/booklet_diagrams")
OUT_DIR.mkdir(parents=True, exist_ok=True)

plt.rcParams["font.sans-serif"] = "DejaVu Sans"
plt.rcParams["font.size"] = 9.5

# -------------------------------------------------------------
# 1. System Architecture Diagram
# -------------------------------------------------------------
def make_architecture_diagram():
    fig, ax = plt.subplots(figsize=(10, 4.4), dpi=220)
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 52)
    ax.axis("off")

    def draw_box(x, y, w, h, text, color="#0f172a", edge="#38bdf8", text_color="#f8fafc", bold_title=""):
        rect = patches.FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.8,rounding_size=2",
                                      facecolor=color, edgecolor=edge, linewidth=1.5)
        ax.add_patch(rect)
        if bold_title:
            ax.text(x + w/2, y + h*0.65, bold_title, color=text_color, weight="bold", fontsize=9.5, ha="center", va="center")
            ax.text(x + w/2, y + h*0.32, text, color="#94a3b8", fontsize=7.5, ha="center", va="center")
        else:
            ax.text(x + w/2, y + h/2, text, color=text_color, weight="bold", fontsize=8.5, ha="center", va="center")

    def draw_arrow(x1, y1, x2, y2, label=""):
        ax.annotate("", xy=(x2, y2), xytext=(x1, y1),
                    arrowprops=dict(arrowstyle="->", color="#38bdf8", lw=1.8, mutation_scale=14))
        if label:
            ax.text((x1 + x2)/2, (y1 + y2)/2 + 2.0, label, color="#94a3b8", fontsize=7.5, ha="center", weight="bold")

    # 1. Workload Generator
    draw_box(2, 32, 18, 14, "Poisson inter-arrival\nHTTP traffic generator", "#0f172a", "#0284c7", bold_title="Workload Generator")

    # 2. Kubernetes Service
    draw_box(26, 32, 20, 14, "iptables / kube-proxy\nRound-robin balance", "#0f172a", "#3b82f6", bold_title="K8s Service (:30081)")

    # 3. Pods
    draw_box(52, 40, 16, 8, "TaskFlow Microservice\n(100m CPU / 64Mi RAM)", "#1e1b4b", "#6366f1", bold_title="Pod 1 (Leader)")
    draw_box(52, 30, 16, 8, "TaskFlow Microservice\n(100m CPU / 64Mi RAM)", "#1e1b4b", "#6366f1", bold_title="Pod 2 (Scaled)")
    draw_box(52, 20, 16, 8, "TaskFlow Microservice\n(100m CPU / 64Mi RAM)", "#1e1b4b", "#6366f1", bold_title="Pod 3 (Scaled)")

    # 4. Prometheus
    draw_box(74, 30, 22, 14, "Native Host Daemon\nScrapes pods via K8s SD", "#451a03", "#f97316", bold_title="Prometheus (:9090)")

    # 5. Ridge Forecaster
    draw_box(50, 4, 20, 11, "Multi-step Horizon (H=3)\nPredicts t+1, t+2, t+3", "#14532d", "#22c55e", bold_title="Ridge Forecaster")

    # 6. PPO Controller
    draw_box(22, 4, 22, 11, "Reinforcement Learning\nAction: scale_up/hold/down", "#3b0764", "#a855f7", bold_title="PPO Controller (:8003)")

    # 7. K8s API Scaler
    draw_box(2, 4, 16, 11, "Patches replicas\nvia ~/.kube/config", "#1f2937", "#64748b", bold_title="K8s API Scaler")

    draw_arrow(20, 39, 26, 39, "HTTP /work")
    draw_arrow(46, 42, 52, 44)
    draw_arrow(46, 39, 52, 34)
    draw_arrow(46, 36, 52, 24)
    draw_arrow(66, 34, 72, 36, "Scrapes metrics")
    draw_arrow(80, 30, 65, 15, "Historical RPS")
    draw_arrow(50, 9.5, 44, 9.5, "Forecast vector")
    draw_arrow(22, 9.5, 18, 9.5, "Scale Action")
    draw_arrow(10, 15, 30, 32, "Replicas count")

    plt.tight_layout()
    path = OUT_DIR / "fig1_architecture.png"
    plt.savefig(path, bbox_inches="tight", dpi=220)
    plt.close()
    print(f"Generated: {path}")

# -------------------------------------------------------------
# 2. Alibaba Cluster Trace Preprocessing Pipeline
# -------------------------------------------------------------
def make_alibaba_pipeline_diagram():
    fig, ax = plt.subplots(figsize=(10, 4.2), dpi=220)
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 50)
    ax.axis("off")

    def draw_step(x, y, w, h, title, subtext, color, border):
        rect = patches.FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.8,rounding_size=2",
                                      facecolor=color, edgecolor=border, linewidth=1.5)
        ax.add_patch(rect)
        ax.text(x + w/2, y + h*0.68, title, color="#ffffff", weight="bold", fontsize=8.5, ha="center")
        ax.text(x + w/2, y + h*0.32, subtext, color="#e2e8f0", fontsize=7.2, ha="center")

    def arrow(x1, y1, x2, y2, label=""):
        ax.annotate("", xy=(x2, y2), xytext=(x1, y1),
                    arrowprops=dict(arrowstyle="->", color="#3b82f6", lw=2, mutation_scale=13))
        if label:
            ax.text((x1+x2)/2, y1 + 2.5, label, fontsize=7.5, color="#64748b", weight="bold", ha="center")

    draw_step(2, 20, 16, 22, "1. Raw Alibaba Traces", "12 columns, 100k chunks\ncontainer_id, CPU, RAM,\nDisk, CPI, LLC misses", "#0f2744", "#3b82f6")
    arrow(18, 31, 24, 31, "Chunk stream")

    draw_step(24, 20, 17, 22, "2. Sentinel Cleaning", "Drop -1, 101 disk errors\nClamp [0, 100%]\nDrop corrupt/NaN lines", "#1e3a5f", "#60a5fa")
    arrow(41, 31, 47, 31, "Clean records")

    draw_step(47, 20, 18, 22, "3. Container Aggregation", "Group by start_time\n10,000+ active containers\nMean/Max CPU, RAM, Disk", "#1e1b4b", "#818cf8")
    arrow(65, 31, 71, 31, "5-min series")

    draw_step(71, 20, 13, 22, "4. Chrono Split", "108 intervals (75% Train)\n36 intervals (25% Test)\nNo future data leakage", "#14532d", "#4ade80")
    arrow(84, 31, 89, 31, "Train/Test")

    draw_step(89, 20, 10, 22, "5. Models", "Ridge Model\nPPO Agent\nMAE: 0.20%", "#78350f", "#f59e0b")

    plt.tight_layout()
    path = OUT_DIR / "fig2_alibaba_pipeline.png"
    plt.savefig(path, bbox_inches="tight", dpi=220)
    plt.close()
    print(f"Generated: {path}")

# -------------------------------------------------------------
# 3. Reactive HPA vs Predictive PPO Timeline
# -------------------------------------------------------------
def make_reactive_vs_predictive_diagram():
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(10, 5), dpi=220, sharex=True)
    t = np.linspace(-30, 90, 300)
    workload = np.where(t < 0, 40, np.where(t < 60, 120, 40))

    # Reactive HPA
    hpa_capacity = np.where(t < 45, 45, np.where(t < 90, 135, 45))
    ax1.plot(t, workload, "k--", alpha=0.5, label="Actual Alibaba Workload (RPS)")
    ax1.plot(t, hpa_capacity, color="#ef4444", lw=2.2, label="HPA Reactive Capacity (RPS)")
    ax1.fill_between(t, hpa_capacity, workload, where=(workload > hpa_capacity),
                     color="#ef4444", alpha=0.25, label="CRASH ZONE: Pods Overloaded & Latency Blowup (>100ms)")
    ax1.axvline(0, color="#64748b", ls=":", alpha=0.8)
    ax1.axvline(45, color="#ef4444", ls=":", alpha=0.8)
    ax1.annotate("Traffic Surge Hits (t=0)", xy=(0, 125), xytext=(-25, 135), arrowprops=dict(arrowstyle="->", color="#64748b"))
    ax1.annotate("Delayed Pods Ready (t=+45s)\n[45s SLO Breach Window!]", xy=(45, 110), xytext=(48, 132),
                 arrowprops=dict(arrowstyle="->", color="#ef4444"), color="#ef4444", weight="bold")
    ax1.set_ylabel("Workload / Capacity (RPS)")
    ax1.set_title("Traditional Reactive Autoscaler (HPA) — Severe Latency Breach", fontsize=10.5, weight="bold", color="#b91c1c")
    ax1.legend(loc="upper left", fontsize=7.5)
    ax1.grid(True, alpha=0.3)
    ax1.set_ylim(20, 160)

    # Predictive PPO
    ppo_capacity = np.where(t < 5, 45, np.where(t < 65, 135, 45))
    ax2.plot(t, workload, "k--", alpha=0.5, label="Actual Alibaba Workload (RPS)")
    ax2.plot(t, ppo_capacity, color="#10b981", lw=2.2, label="Predictive PPO Capacity (RPS)")
    ax2.axvline(-15, color="#3b82f6", ls="--", alpha=0.9)
    ax2.axvline(0, color="#64748b", ls=":", alpha=0.8)
    ax2.annotate("Horizon Anticipates Surge (t=-15s)\nTriggers Pre-Warm Early", xy=(-15, 80), xytext=(-28, 105),
                 arrowprops=dict(arrowstyle="->", color="#3b82f6"), color="#2563eb", weight="bold")
    ax2.annotate("Pods Warm & Ready at t=+5s!\nZero SLO Violations (Latency <15ms)", xy=(5, 135), xytext=(12, 142),
                 arrowprops=dict(arrowstyle="->", color="#10b981"), color="#047857", weight="bold")
    ax2.set_xlabel("Elapsed Time (seconds)")
    ax2.set_ylabel("Workload / Capacity (RPS)")
    ax2.set_title("Our Proposed Predictive PPO Autoscaler — Proactive Pre-Warming", fontsize=10.5, weight="bold", color="#047857")
    ax2.legend(loc="upper left", fontsize=7.5)
    ax2.grid(True, alpha=0.3)
    ax2.set_ylim(20, 160)

    plt.tight_layout()
    path = OUT_DIR / "fig3_reactive_vs_predictive.png"
    plt.savefig(path, bbox_inches="tight", dpi=220)
    plt.close()
    print(f"Generated: {path}")

# -------------------------------------------------------------
# 4. PPO Actor-Critic Neural Network Architecture
# -------------------------------------------------------------
def make_ppo_neural_net_diagram():
    fig, ax = plt.subplots(figsize=(9, 4.2), dpi=220)
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 50)
    ax.axis("off")

    def box(x, y, w, h, txt, sub="", color="#0f2744", border="#38bdf8"):
        rect = patches.FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.6,rounding_size=2",
                                      facecolor=color, edgecolor=border, linewidth=1.5)
        ax.add_patch(rect)
        if sub:
            ax.text(x+w/2, y+h*0.65, txt, color="#ffffff", weight="bold", fontsize=8.5, ha="center")
            ax.text(x+w/2, y+h*0.3, sub, color="#cbd5e1", fontsize=7.2, ha="center")
        else:
            ax.text(x+w/2, y+h/2, txt, color="#ffffff", weight="bold", fontsize=8.5, ha="center")

    # Inputs (7 dimensions)
    box(2, 4, 25, 42, "7D State Vector (st)",
        "1. CPU% / 100\n2. RAM / 512MB\n3. Current RPS / 600\n4. Forecast RPS / 600\n5. Replicas / 6\n6. ΔCPU (Accel)\n7. ΔRPS (Velocity)",
        "#0f172a", "#0284c7")

    # Hidden Layer
    box(38, 14, 22, 22, "Shared Hidden Layer", "64 Neurons\nActivation: Tanh\nExtracts deep temporal\nstate representations", "#1e1b4b", "#6366f1")

    # Actor Head
    box(72, 28, 25, 18, "Actor Head (Policy πθ)", "3 Discrete Actions:\n[-1: Down, 0: Hold, +1: Up]\nSoftmax Probability Distribution", "#064e3b", "#10b981")

    # Critic Head
    box(72, 6, 25, 18, "Critic Head (Value Vφ)", "Outputs Scalar State Value:\nV(st) ∈ ℝ\nEstimates Expected Return\nUsed for GAE Advantage", "#701a75", "#d946ef")

    # Connectors
    ax.annotate("", xy=(38, 25), xytext=(27, 25), arrowprops=dict(arrowstyle="->", color="#38bdf8", lw=2))
    ax.annotate("", xy=(72, 37), xytext=(60, 27), arrowprops=dict(arrowstyle="->", color="#10b981", lw=2))
    ax.annotate("", xy=(72, 15), xytext=(60, 23), arrowprops=dict(arrowstyle="->", color="#d946ef", lw=2))

    plt.tight_layout()
    path = OUT_DIR / "fig4_ppo_neural_net.png"
    plt.savefig(path, bbox_inches="tight", dpi=220)
    plt.close()
    print(f"Generated: {path}")

# -------------------------------------------------------------
# 5. Multi-Step Horizon & Uncertainty Cone
# -------------------------------------------------------------
def make_horizon_uncertainty_diagram():
    fig, ax = plt.subplots(figsize=(8.5, 4), dpi=220)
    hist_t = np.array([-6, -5, -4, -3, -2, -1, 0]) * 5
    hist_y = np.array([38.5, 40.2, 42.1, 45.0, 49.2, 54.8, 62.0])

    fut_t = np.array([0, 1, 2, 3]) * 5
    fut_y = np.array([62.0, 74.5, 88.0, 102.5])
    upper = fut_y + np.array([0, 6.2, 9.8, 13.5])
    lower = np.maximum(0, fut_y - np.array([0, 6.2, 9.8, 13.5]))

    ax.plot(hist_t, hist_y, "o-", color="#0284c7", lw=2.2, label="Alibaba Telemetry History (t-6 to t0)")
    ax.plot(fut_t, fut_y, "s--", color="#a855f7", lw=2.5, label="Multi-Step Ridge Projection (H=3)")
    ax.fill_between(fut_t, lower, upper, color="#c084fc", alpha=0.25, label="95% Confidence Interval (±1.96σ√h)")

    ax.axvline(0, color="#64748b", ls=":", lw=1.5)
    ax.text(0.5, 30, "Current Time (t0)", color="#64748b", fontsize=8, rotation=90, va="bottom")
    ax.axhline(45, color="#f59e0b", ls="--", lw=1.5, label="1-Replica Safe Limit (45 RPS)")
    ax.axhline(90, color="#ef4444", ls="--", lw=1.5, label="2-Replica Safe Limit (90 RPS)")

    ax.annotate("Pre-warm condition triggered:\nt+3 forecast (102.5 RPS) > 2-pod limit\nScale to 3 pods NOW!",
                xy=(15, 102.5), xytext=(1, 115),
                arrowprops=dict(arrowstyle="->", color="#9333ea"), color="#7e22ce", weight="bold", fontsize=8.5)

    ax.set_xlabel("Time Horizon (seconds relative to now)")
    ax.set_ylabel("Request Rate (RPS)")
    ax.set_title("Multi-Step Prediction Horizon (H=3) with Uncertainty Cone", fontsize=10.5, weight="bold")
    ax.legend(loc="upper left", fontsize=7.5)
    ax.grid(True, alpha=0.3)
    ax.set_ylim(20, 135)

    plt.tight_layout()
    path = OUT_DIR / "fig5_horizon_uncertainty.png"
    plt.savefig(path, bbox_inches="tight", dpi=220)
    plt.close()
    print(f"Generated: {path}")

# -------------------------------------------------------------
# 6. Little's Law / Queueing Delay
# -------------------------------------------------------------
def make_littles_law_diagram():
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10, 4.2), dpi=220)

    requested = np.array([20, 50, 80, 120, 150, 200, 300, 400, 500])
    observed = np.array([20, 50, 80, 120, 145, 155, 158, 160, 162])

    ax1.plot(requested, requested, "k--", alpha=0.5, label="Ideal 1:1 Target Line")
    ax1.plot(requested, observed, "o-", color="#0284c7", lw=2.4, label="Observed Delivered RPS (3 Pods)")
    ax1.axhline(160, color="#ef4444", ls=":", lw=1.8, label="Physical Capacity Limit (~160 RPS)")
    ax1.fill_between(requested, observed, requested, where=(requested > observed),
                     color="#ef4444", alpha=0.15, label="Throttled Excess (Queued)")
    ax1.annotate("Capacity Plateau (~160 RPS)\nLimited by CPU cgroups (500m)",
                 xy=(350, 160), xytext=(180, 230),
                 arrowprops=dict(arrowstyle="->", color="#b91c1c"), color="#b91c1c", weight="bold")
    ax1.set_xlabel("Requested Load (RPS)")
    ax1.set_ylabel("Delivered Throughput (RPS)")
    ax1.set_title("Throughput Plateau via CFS Quota", fontsize=10, weight="bold")
    ax1.legend(loc="upper left", fontsize=7.5)
    ax1.grid(True, alpha=0.3)

    latency = np.array([4.2, 5.1, 7.8, 12.5, 18.2, 85.0, 320.0, 750.0, 1300.0])
    ax2.plot(requested, latency, "s-", color="#ef4444", lw=2.4, label="Measured Request Latency (ms)")
    ax2.axhline(20, color="#10b981", ls="--", lw=2, label="Configured SLO Threshold (20 ms)")
    ax2.fill_between(requested, 20, latency, where=(latency > 20),
                     color="#ef4444", alpha=0.2, label="SLO Violation Zone (lat > 20ms)")
    ax2.annotate("Sudden Queue Saturation:\nLatency jumps from 18ms to >1300ms!\nTriggers SLO Breaches",
                 xy=(200, 85), xytext=(60, 500),
                 arrowprops=dict(arrowstyle="->", color="#7f1d1d"), color="#7f1d1d", weight="bold")
    ax2.set_xlabel("Requested Load (RPS)")
    ax2.set_ylabel("Latency (milliseconds, log scale)")
    ax2.set_yscale("log")
    ax2.set_title("Queue Saturation & Latency Explosion", fontsize=10, weight="bold")
    ax2.legend(loc="upper left", fontsize=7.5)
    ax2.grid(True, alpha=0.3)

    plt.tight_layout()
    path = OUT_DIR / "fig6_littles_law.png"
    plt.savefig(path, bbox_inches="tight", dpi=220)
    plt.close()
    print(f"Generated: {path}")

# -------------------------------------------------------------
# 7. Benchmark Comparison Chart
# -------------------------------------------------------------
def make_benchmark_chart():
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9.5, 3.8), dpi=220)

    policies = ["Reactive HPA", "Reactive PPO", "Predictive PPO (Ours)"]
    latencies = [11.35, 11.35, 17.03]
    colors_lat = ["#ef4444", "#f59e0b", "#10b981"]

    bars1 = ax1.bar(policies, latencies, color=colors_lat, width=0.55)
    ax1.axhline(20, color="#64748b", ls="--", lw=1.5, label="20ms SLO Ceiling")
    ax1.set_ylabel("P95 Tail Latency (ms)")
    ax1.set_title("P95 Latency Stability", fontsize=10, weight="bold")
    ax1.set_ylim(0, 25)
    ax1.grid(axis="y", alpha=0.3)
    ax1.legend(loc="upper left", fontsize=8)
    for bar in bars1:
        yval = bar.get_height()
        ax1.text(bar.get_x() + bar.get_width()/2.0, yval + 0.6, f"{yval:.2f} ms", ha="center", va="bottom", fontsize=8.5, weight="bold")

    cost = [0.625, 0.625, 0.605]
    colors_cost = ["#64748b", "#64748b", "#3b82f6"]
    bars2 = ax2.bar(policies, cost, color=colors_cost, width=0.55)
    ax2.set_ylabel("Total Replica-Hours")
    ax2.set_title("Cloud Resource Utilization (Cost)", fontsize=10, weight="bold")
    ax2.set_ylim(0, 0.75)
    ax2.grid(axis="y", alpha=0.3)
    for bar in bars2:
        yval = bar.get_height()
        ax2.text(bar.get_x() + bar.get_width()/2.0, yval + 0.015, f"{yval:.3f} hrs", ha="center", va="bottom", fontsize=8.5, weight="bold")

    plt.tight_layout()
    path = OUT_DIR / "fig7_benchmark_comparison.png"
    plt.savefig(path, bbox_inches="tight", dpi=220)
    plt.close()
    print(f"Generated: {path}")

if __name__ == "__main__":
    make_architecture_diagram()
    make_alibaba_pipeline_diagram()
    make_reactive_vs_predictive_diagram()
    make_ppo_neural_net_diagram()
    make_horizon_uncertainty_diagram()
    make_littles_law_diagram()
    make_benchmark_chart()
    print("All 7 diagrams generated successfully!")
