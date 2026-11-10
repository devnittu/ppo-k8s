"""Generate high-resolution diagram figures specifically for the Workload & SLO Diagnostic Guide."""

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as patches
import numpy as np

plt.rcParams["font.sans-serif"] = "DejaVu Sans"
plt.rcParams["font.size"] = 9

def generate_workload_queue_diagram(output_path="/tmp/fig_workload_queue.png"):
    fig, ax = plt.subplots(figsize=(10, 4.4), dpi=200)
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 50)
    ax.axis("off")

    def draw_box(x, y, w, h, text, color="#0f172a", edge="#38bdf8", text_color="#f8fafc", bold_title=""):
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
            ax.text((x1 + x2)/2, (y1 + y2)/2 + 2.0, label, color="#94a3b8",
                    fontsize=7, ha="center", weight="bold")

    # 1. Generator Box
    draw_box(2, 28, 22, 16, "500 RPS Requested\nWorker Pool (200 Threads)\nPoisson Dispatch Loop", "#0f172a", "#38bdf8", bold_title="1. Load Generator")

    # 2. Network / TCP Socket Backlog
    draw_box(28, 28, 22, 16, "Socket Buffer Overflow\nQueuing ~350 excess reqs/s\nLatency: 5ms -> 1200ms", "#451a03", "#f59e0b", bold_title="2. TCP Socket Queue")

    # 3. Pod CPU Saturation
    draw_box(54, 28, 22, 16, "Linux CFS Throttling\nLimit: 500m (0.5 core)\nMax: ~60 RPS per pod", "#7f1d1d", "#ef4444", bold_title="3. Pod CPU Quota")

    # 4. Resulting Dashboard Counter
    draw_box(80, 28, 18, 16, "latMs > 20ms on every tick\nTicks accumulate\nTotal: 300 Violations!", "#3b0764", "#c084fc", bold_title="4. SLO Counter")

    # Lower Box: The Math Theorem
    draw_box(15, 4, 70, 16,
             "Cluster Capacity = N_pods x (CPU_Limit_ms / CPU_Work_ms)\n"
             "3 Pods x (500ms / 8ms) = 187.5 RPS Absolute Physical Limit!\n"
             "Little's Law: Throughput = Concurrency / Latency = 200 workers / 1.3s = 153.8 RPS plateau!",
             "#1e1b4b", "#6366f1", bold_title="The Mathematical Saturation Law")

    draw_arrow(24, 36, 28, 36, "500 RPS push")
    draw_arrow(50, 36, 54, 36, "Overload")
    draw_arrow(76, 36, 80, 36, "Latency >20ms")
    draw_arrow(50, 28, 50, 20, "Enforced by CFS")

    plt.tight_layout()
    plt.savefig(output_path, bbox_inches="tight", dpi=200)
    plt.close()
    print(f"Generated {output_path}")

def generate_littles_law_curve(output_path="/tmp/fig_littles_law.png"):
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10, 4.2), dpi=200)

    # Left: Requested RPS vs Observed RPS
    requested = np.array([20, 50, 80, 120, 150, 200, 300, 400, 500])
    # Observed saturates at ~155 RPS due to 3 pods x 50 RPS
    observed = np.array([20, 50, 80, 120, 145, 155, 158, 160, 162])

    ax1.plot(requested, requested, "k--", alpha=0.5, label="Ideal 1:1 Target Line")
    ax1.plot(requested, observed, "o-", color="#0284c7", lw=2.4, label="Actual Observed RPS (3 Pods)")
    ax1.axhline(160, color="#ef4444", ls=":", lw=1.8, label="Physical Capacity Limit (~160 RPS)")
    ax1.fill_between(requested, observed, requested, where=(requested > observed),
                     color="#ef4444", alpha=0.15, label="Throttled Excess (Queued)")

    ax1.annotate("Capacity Plateau (~160 RPS)\nLimited by CPU cgroups",
                 xy=(350, 160), xytext=(220, 230),
                 arrowprops=dict(arrowstyle="->", color="#b91c1c"), color="#b91c1c", weight="bold")

    ax1.set_xlabel("Requested Load (RPS)")
    ax1.set_ylabel("Observed Throughput (RPS)")
    ax1.set_title("Workload Request vs Physical Throughput", fontsize=10, weight="bold")
    ax1.legend(loc="upper left", fontsize=7.5)
    ax1.grid(True, alpha=0.3)

    # Right: Latency Explosion vs SLO Threshold
    latency = np.array([4.2, 5.1, 7.8, 12.5, 18.2, 85.0, 320.0, 750.0, 1300.0])

    ax2.plot(requested, latency, "s-", color="#ef4444", lw=2.4, label="Measured Request Latency (ms)")
    ax2.axhline(20, color="#10b981", ls="--", lw=2, label="Configured SLO Threshold (20 ms)")
    ax2.fill_between(requested, 20, latency, where=(latency > 20),
                     color="#ef4444", alpha=0.2, label="SLO Violation Zone (lat > 20ms)")

    ax2.annotate("Sudden Queue Saturation:\nLatency jumps from 18ms to >1300ms!\nTriggers 300+ SLO Breaches",
                 xy=(200, 85), xytext=(80, 500),
                 arrowprops=dict(arrowstyle="->", color="#7f1d1d"), color="#7f1d1d", weight="bold")

    ax2.set_xlabel("Requested Load (RPS)")
    ax2.set_ylabel("Latency (milliseconds, log scale)")
    ax2.set_yscale("log")
    ax2.set_title("Queue Saturation & Latency Explosion", fontsize=10, weight="bold")
    ax2.legend(loc="upper left", fontsize=7.5)
    ax2.grid(True, alpha=0.3)

    plt.tight_layout()
    plt.savefig(output_path, bbox_inches="tight", dpi=200)
    plt.close()
    print(f"Generated {output_path}")

if __name__ == "__main__":
    generate_workload_queue_diagram()
    generate_littles_law_curve()
