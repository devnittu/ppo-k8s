"""Generate high-resolution diagram figures for the student guide PDF."""

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as patches
import numpy as np

# Set clean styling
plt.rcParams["font.sans-serif"] = "DejaVu Sans"
plt.rcParams["font.size"] = 9

def generate_architecture_diagram(output_path="/tmp/fig1_arch.png"):
    fig, ax = plt.subplots(figsize=(10, 4.2), dpi=200)
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 50)
    ax.axis("off")

    def draw_box(x, y, w, h, text, color="#1e293b", edge="#3b82f6", text_color="#f8fafc", bold_title=""):
        rect = patches.FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.8,rounding_size=2",
                                      facecolor=color, edgecolor=edge, linewidth=1.5)
        ax.add_patch(rect)
        if bold_title:
            ax.text(x + w/2, y + h*0.65, bold_title, color=text_color, weight="bold",
                    fontsize=9.5, ha="center", va="center")
            ax.text(x + w/2, y + h*0.32, text, color="#94a3b8", fontsize=7.5,
                    ha="center", va="center")
        else:
            ax.text(x + w/2, y + h/2, text, color=text_color, weight="bold",
                    fontsize=8.5, ha="center", va="center")

    def draw_arrow(x1, y1, x2, y2, label=""):
        ax.annotate("", xy=(x2, y2), xytext=(x1, y1),
                    arrowprops=dict(arrowstyle="->", color="#38bdf8", lw=1.8, mutation_scale=14))
        if label:
            ax.text((x1 + x2)/2, (y1 + y2)/2 + 1.8, label, color="#94a3b8",
                    fontsize=7, ha="center", weight="bold")

    # 1. Workload Generator
    draw_box(2, 30, 18, 14, "Poisson inter-arrival\nHTTP traffic generator", "#0f172a", "#0284c7", bold_title="Workload Generator")

    # 2. Kubernetes Service
    draw_box(26, 30, 20, 14, "iptables / kube-proxy\nRound-robin balance", "#0f172a", "#3b82f6", bold_title="K8s Service (:30081)")

    # 3. Pods (Isolated in K8s namespace)
    draw_box(52, 38, 16, 8, "TaskFlow Microservice\n(100m CPU / 64Mi RAM)", "#1e1b4b", "#6366f1", bold_title="Pod 1 (Leader)")
    draw_box(52, 28, 16, 8, "TaskFlow Microservice\n(100m CPU / 64Mi RAM)", "#1e1b4b", "#6366f1", bold_title="Pod 2 (Scaled)")
    draw_box(52, 18, 16, 8, "TaskFlow Microservice\n(100m CPU / 64Mi RAM)", "#1e1b4b", "#6366f1", bold_title="Pod 3 (Scaled)")

    # 4. Prometheus (Host Daemon)
    draw_box(74, 28, 22, 14, "Native Host Daemon\nScrapes pods via K8s SD", "#451a03", "#f97316", bold_title="Prometheus (:9090)")

    # 5. Ridge Forecaster (Host Process)
    draw_box(50, 2, 20, 11, "Multi-step Horizon (H=3)\nPredicts t+1, t+2, t+3", "#14532d", "#22c55e", bold_title="Ridge Forecaster")

    # 6. PPO Controller (Host Process)
    draw_box(22, 2, 22, 11, "Reinforcement Learning\nAction: scale_up/hold/down", "#3b0764", "#a855f7", bold_title="PPO Controller (:8003)")

    # 7. K3s API Adapter
    draw_box(2, 2, 16, 11, "Patches replicas\nvia ~/.kube/config", "#1f2937", "#64748b", bold_title="K8s API Scaler")

    # Connect arrows
    draw_arrow(20, 37, 26, 37, "HTTP /work")
    draw_arrow(46, 40, 52, 42)
    draw_arrow(46, 37, 52, 32)
    draw_arrow(46, 34, 52, 22)
    draw_arrow(66, 32, 72, 34, "Scrapes metrics")
    draw_arrow(80, 28, 65, 13, "Historical RPS")
    draw_arrow(50, 7.5, 44, 7.5, "Forecast vector")
    draw_arrow(22, 7.5, 18, 7.5, "Scale Action")
    draw_arrow(10, 13, 30, 30, "Replicas count")

    plt.tight_layout()
    plt.savefig(output_path, bbox_inches="tight", dpi=200)
    plt.close()
    print(f"Generated {output_path}")

def generate_horizon_comparison(output_path="/tmp/fig2_horizon.png"):
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(10, 5), dpi=200, sharex=True)

    t = np.linspace(-30, 90, 300)
    # Workload curve: stable at 40, surges to 120 at t=0 for 60s
    workload = np.where(t < 0, 40, np.where(t < 60, 120, 40))

    # --- TOP: REACTIVE HPA ---
    ax1.plot(t, workload, "k--", alpha=0.5, label="Actual Workload (RPS)")
    # HPA reacts after 15s delay, takes 30s to boot pods (reaches 3 pods at t=45)
    hpa_capacity = np.where(t < 45, 45, np.where(t < 90, 135, 45))
    hpa_latency = np.where(t < 0, 7, np.where(t < 45, 65, 8))

    ax1.plot(t, hpa_capacity, color="#ef4444", lw=2.2, label="HPA Reactive Capacity (RPS)")
    ax1.fill_between(t, hpa_capacity, workload, where=(workload > hpa_capacity),
                     color="#ef4444", alpha=0.25, label="CRASH ZONE: Pods Overloaded & Queuing")
    ax1.axvline(0, color="#64748b", ls=":", alpha=0.8)
    ax1.axvline(45, color="#ef4444", ls=":", alpha=0.8)
    ax1.annotate("Traffic Surge Hits (t=0)", xy=(0, 125), xytext=(-25, 135),
                 arrowprops=dict(arrowstyle="->", color="#64748b"))
    ax1.annotate("Delayed Pods Ready at t=+45s\n(45s SLO Breach Window)", xy=(45, 110), xytext=(50, 130),
                 arrowprops=dict(arrowstyle="->", color="#ef4444"), color="#ef4444", weight="bold")

    ax1.set_ylabel("Workload / Capacity (RPS)")
    ax1.set_title("Traditional Reactive Autoscaling (HPA) — Severe Latency Breach", fontsize=10.5, weight="bold", color="#b91c1c")
    ax1.legend(loc="upper left", fontsize=7.5)
    ax1.grid(True, alpha=0.3)
    ax1.set_ylim(20, 160)

    # --- BOTTOM: PREDICTIVE PPO (OURS) ---
    ax2.plot(t, workload, "k--", alpha=0.5, label="Actual Workload (RPS)")
    # Predictive PPO detects surge 15s in advance (t=-15), scales at t=-15, pods Ready at t=+5
    ppo_capacity = np.where(t < 5, 45, np.where(t < 65, 135, 45))
    ax2.plot(t, ppo_capacity, color="#10b981", lw=2.2, label="Predictive PPO Capacity (RPS)")
    ax2.axvline(-15, color="#3b82f6", ls="--", alpha=0.9)
    ax2.axvline(0, color="#64748b", ls=":", alpha=0.8)

    ax2.annotate("Horizon Anticipates Surge (t=-15s)\nTriggers Pre-Warm Early", xy=(-15, 80), xytext=(-28, 105),
                 arrowprops=dict(arrowstyle="->", color="#3b82f6"), color="#2563eb", weight="bold")
    ax2.annotate("Pods Warm & Ready at t=+5s!\nZero SLO Violations (Latency <10ms)", xy=(5, 135), xytext=(12, 142),
                 arrowprops=dict(arrowstyle="->", color="#10b981"), color="#047857", weight="bold")

    ax2.set_xlabel("Elapsed Time (seconds)")
    ax2.set_ylabel("Workload / Capacity (RPS)")
    ax2.set_title("Our Multi-Step Horizon PPO Autoscaler — Proactive Pre-Warming", fontsize=10.5, weight="bold", color="#047857")
    ax2.legend(loc="upper left", fontsize=7.5)
    ax2.grid(True, alpha=0.3)
    ax2.set_ylim(20, 160)

    plt.tight_layout()
    plt.savefig(output_path, bbox_inches="tight", dpi=200)
    plt.close()
    print(f"Generated {output_path}")

def generate_trajectory_cone(output_path="/tmp/fig3_trajectory.png"):
    fig, ax = plt.subplots(figsize=(8, 3.8), dpi=200)

    hist_t = np.array([-6, -5, -4, -3, -2, -1, 0]) * 5
    hist_y = np.array([38.5, 40.2, 42.1, 45.0, 49.2, 54.8, 62.0])

    fut_t = np.array([0, 1, 2, 3]) * 5
    fut_y = np.array([62.0, 74.5, 88.0, 102.5])
    upper = fut_y + np.array([0, 6.2, 9.8, 13.5])
    lower = np.maximum(0, fut_y - np.array([0, 6.2, 9.8, 13.5]))

    ax.plot(hist_t, hist_y, "o-", color="#0284c7", lw=2.2, label="Observed History (t-6 to t0)")
    ax.plot(fut_t, fut_y, "s--", color="#a855f7", lw=2.5, label="Multi-Step Ridge Projection (H=3)")
    ax.fill_between(fut_t, lower, upper, color="#c084fc", alpha=0.25, label="95% Confidence Interval (Uncertainty Cone)")

    ax.axvline(0, color="#64748b", ls=":", lw=1.5)
    ax.text(0.5, 30, "Current Time (t0)", color="#64748b", fontsize=8, rotation=90, va="bottom")

    ax.axhline(45, color="#f59e0b", ls="--", lw=1.5, label="1-Replica Safe Capacity (45 RPS)")
    ax.axhline(90, color="#ef4444", ls="--", lw=1.5, label="2-Replica Safe Capacity (90 RPS)")

    ax.annotate("Pre-warm condition triggered:\nt+3 forecast (102.5 RPS) > 2-pod limit\nScale to 3 pods NOW!",
                xy=(15, 102.5), xytext=(2, 115),
                arrowprops=dict(arrowstyle="->", color="#9333ea"), color="#7e22ce", weight="bold", fontsize=8.5)

    ax.set_xlabel("Time Horizon (seconds relative to now)")
    ax.set_ylabel("Request Rate (RPS)")
    ax.set_title("Multi-Step Prediction Horizon (H=3) with Uncertainty Cone", fontsize=10.5, weight="bold")
    ax.legend(loc="upper left", fontsize=7.5)
    ax.grid(True, alpha=0.3)
    ax.set_ylim(20, 135)

    plt.tight_layout()
    plt.savefig(output_path, bbox_inches="tight", dpi=200)
    plt.close()
    print(f"Generated {output_path}")

if __name__ == "__main__":
    generate_architecture_diagram()
    generate_horizon_comparison()
    generate_trajectory_cone()
