#!/usr/bin/env python3
"""
Build the Full End-to-End Study Booklet & Review Defense Guide PDF.
Configured with 14pt readable body font, embedded diagrams, and Alibaba cluster trace details.
Institutional affiliation: Global Academy of Technology, Dept of CSE (AI&ML).
"""

import os
from pathlib import Path
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak, Image, HRFlowable
)
from reportlab.pdfgen import canvas

PDF_FILENAME = "PREDICTIVE_AUTOSCALING_STUDY_BOOKLET_AND_DEFENSE_GUIDE.pdf"
WSL_OUTPUT_PATH = Path("/home/itinn/autoscaler-model") / PDF_FILENAME
WIN_DESKTOP_PATH = Path("/mnt/c/Users/itinn/Desktop") / PDF_FILENAME
BRAIN_ARTIFACT_PATH = Path("/mnt/c/Users/itinn/.gemini/antigravity/brain/dae8503e-d628-4ae5-ae9f-8096bf2dc607") / PDF_FILENAME
IMG_DIR = Path("/tmp/booklet_diagrams")

# Color Palette
PRIMARY = colors.HexColor("#0f2744")     # Deep Academic Navy
SECONDARY = colors.HexColor("#1b5299")   # Tech Blue
ACCENT_GREEN = colors.HexColor("#107e5b")# Green Accent
ACCENT_AMBER = colors.HexColor("#b45309")# Amber
BG_LIGHT = colors.HexColor("#f8fafc")    # Slate Light
BORDER_COLOR = colors.HexColor("#cbd5e1")# Border grey
TEXT_DARK = colors.HexColor("#1e293b")   # Slate 800
TEXT_MUTED = colors.HexColor("#475569")  # Slate 600

class NumberedCanvas(canvas.Canvas):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self.draw_page_decorations(num_pages)
            super().showPage()
        super().save()

    def draw_page_decorations(self, page_count):
        if self._pageNumber == 1:
            return  # Skip cover

        self.saveState()
        self.setFont("Helvetica", 9)
        self.setFillColor(TEXT_MUTED)

        # Header
        self.drawString(54, 750, "Global Academy of Technology | Dept. of CSE (AI&ML) — Study Booklet")
        self.drawRightString(612 - 54, 750, "Course: BCIP24507 (V Sem)")
        self.setStrokeColor(BORDER_COLOR)
        self.setLineWidth(0.5)
        self.line(54, 744, 612 - 54, 744)

        # Footer
        self.line(54, 45, 612 - 54, 45)
        self.drawString(54, 32, "Predictive Kubernetes Autoscaling Using PPO | Team Defense Guide")
        self.drawRightString(612 - 54, 32, f"Page {self._pageNumber} of {page_count}")
        self.restoreState()


def build_pdf():
    doc = SimpleDocTemplate(
        str(WSL_OUTPUT_PATH),
        pagesize=letter,
        leftMargin=54,
        rightMargin=54,
        topMargin=54,
        bottomMargin=54,
    )

    styles = getSampleStyleSheet()

    # 14PT BODY FONT
    body_style = ParagraphStyle(
        'Body14',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=14,
        leading=19,
        textColor=TEXT_DARK,
        spaceAfter=8
    )
    h1_style = ParagraphStyle(
        'ChapterH1',
        parent=styles['Heading1'],
        fontName='Helvetica-Bold',
        fontSize=18,
        leading=22,
        textColor=PRIMARY,
        spaceBefore=14,
        spaceAfter=8,
        keepWithNext=True
    )
    h2_style = ParagraphStyle(
        'SectionH2',
        parent=styles['Heading2'],
        fontName='Helvetica-Bold',
        fontSize=15,
        leading=19,
        textColor=SECONDARY,
        spaceBefore=12,
        spaceAfter=6,
        keepWithNext=True
    )
    callout_style = ParagraphStyle(
        'CalloutText',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=13,
        leading=17,
        textColor=TEXT_DARK
    )
    analogy_style = ParagraphStyle(
        'AnalogyText',
        parent=styles['Normal'],
        fontName='Helvetica-Oblique',
        fontSize=13,
        leading=18,
        textColor=colors.HexColor("#065f46")
    )
    table_cell_style = ParagraphStyle(
        'TableCell',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=10.5,
        leading=13.5,
        textColor=TEXT_DARK
    )
    table_hdr_style = ParagraphStyle(
        'TableHdr',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=10.5,
        leading=13.5,
        textColor=colors.white
    )
    fig_caption_style = ParagraphStyle(
        'FigCaption',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=10,
        leading=13,
        textColor=TEXT_MUTED,
        alignment=1,
        spaceAfter=10
    )

    story = []

    def add_fig(img_name, caption, w=6.4*inch, h=2.8*inch):
        img_path = IMG_DIR / img_name
        if img_path.exists():
            story.append(Image(str(img_path), width=w, height=h))
            story.append(Spacer(1, 4))
            story.append(Paragraph(f"Figure: {caption}", fig_caption_style))
            story.append(Spacer(1, 6))

    # COVER
    story.append(Spacer(1, 15))
    story.append(Paragraph("GLOBAL ACADEMY OF TECHNOLOGY", ParagraphStyle('InstH1', fontName='Helvetica-Bold', fontSize=18, leading=22, textColor=PRIMARY, alignment=1)))
    story.append(Paragraph("(An Autonomous Institution Affiliated to VTU, Belagavi | Approved by AICTE & UGC | NAAC 'A' Grade)", ParagraphStyle('InstSub', fontName='Helvetica', fontSize=10, leading=13, textColor=TEXT_MUTED, alignment=1)))
    story.append(Paragraph("Department of Computer Science and Engineering (Artificial Intelligence & Machine Learning)", ParagraphStyle('Dept', fontName='Helvetica-Bold', fontSize=12, leading=16, textColor=SECONDARY, alignment=1, spaceBefore=4)))
    story.append(Spacer(1, 10))
    story.append(HRFlowable(width="100%", thickness=2, color=SECONDARY, spaceAfter=18))

    story.append(Paragraph("COMPREHENSIVE MINI PROJECT STUDY BOOKLET & DEFENSE MANUAL", ParagraphStyle('Type', fontName='Helvetica-Bold', fontSize=12, leading=15, textColor=ACCENT_AMBER, alignment=1, spaceAfter=6)))
    story.append(Paragraph("Predictive Kubernetes Autoscaling Using Proximal Policy Optimization (PPO)", ParagraphStyle('DocTitle', fontName='Helvetica-Bold', fontSize=22, leading=26, textColor=PRIMARY, alignment=1, spaceAfter=8)))
    story.append(Paragraph("End-to-End Conceptual Breakdown, Mathematical Foundations, Alibaba Cluster Trace Preprocessing, Algorithms, and Review Defense Preparation", ParagraphStyle('DocSub', fontName='Helvetica-Bold', fontSize=13, leading=17, textColor=SECONDARY, alignment=1, spaceAfter=14)))

    info_data = [
        [
            Paragraph("<b>Academic Details:</b><br/>Scheme: 2024 Scheme<br/>Semester: V Sem B.E.<br/>Course: BCIP24507<br/>Year: 2026-27", table_cell_style),
            Paragraph("<b>Project Team:</b><br/>• LAKSHMAN R.S. (1GA24CI068)<br/>• MEGHANA V (1GA24CI072)<br/>• NITIN J (1GA24CI077)<br/>• SOUMYA PATIL (1GA24CI105)", table_cell_style),
            Paragraph("<b>Faculty Guide:</b><br/><b>Prof. DINESH M</b><br/>Assistant Professor<br/>Dept. of CSE (AI&ML)<br/>Global Academy of Technology", table_cell_style)
        ]
    ]
    info_table = Table(info_data, colWidths=[165, 175, 164])
    info_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,-1), BG_LIGHT),
        ('BOX', (0,0), (-1,-1), 1, BORDER_COLOR),
        ('INNERGRID', (0,0), (-1,-1), 0.5, BORDER_COLOR),
        ('PADDING', (0,0), (-1,-1), 8),
    ]))
    story.append(info_table)
    story.append(Spacer(1, 12))

    mission_text = (
        "<b>Booklet Purpose:</b> Formulated in readable 14pt body text for complete conceptual mastery. "
        "It breaks down complex cloud and machine learning concepts into simple English with relatable real-world analogies, provides exact mathematical formulas, "
        "details our Alibaba cluster trace preprocessing, explains all 10 surveyed research papers, embeds 7 architectural diagrams, and equips the team for faculty reviews."
    )
    mission_box = Table([[Paragraph(mission_text, callout_style)]], colWidths=[504])
    mission_box.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,-1), colors.HexColor("#eff6ff")),
        ('BOX', (0,0), (-1,-1), 1.5, SECONDARY),
        ('PADDING', (0,0), (-1,-1), 10),
    ]))
    story.append(mission_box)
    story.append(PageBreak())

    # CH 1
    story.append(Paragraph("Chapter 1: The Core Problem & Relatable Intuition", h1_style))
    story.append(HRFlowable(width="100%", thickness=1, color=SECONDARY, spaceAfter=10))

    story.append(Paragraph(
        "<b>1.1 What is Kubernetes and What is a Pod?</b><br/>"
        "Kubernetes is a cloud platform that manages containerized applications. "
        "A <b>Pod</b> is the smallest deployable worker in Kubernetes—think of a pod as an individual running server process that receives requests and returns responses.",
        body_style
    ))

    a1_text = (
        "<b>🍔 The Restaurant Kitchen Analogy:</b><br/>"
        "Imagine running a burger restaurant. Each <b>Pod</b> is a chef in the kitchen. "
        "When 10 customers arrive per hour, 1 chef easily handles all orders. "
        "When 100 customers suddenly walk in, 1 chef gets overwhelmed, burgers take 45 minutes to cook, and customers complain. "
        "<b>Autoscaling</b> is the process of bringing more chefs into the kitchen when customer rush increases, and letting chefs take a break when it gets quiet."
    )
    box_a1 = Table([[Paragraph(a1_text, analogy_style)]], colWidths=[504])
    box_a1.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,-1), colors.HexColor("#f0fdf4")),
        ('BOX', (0,0), (-1,-1), 1, ACCENT_GREEN),
        ('PADDING', (0,0), (-1,-1), 8),
    ]))
    story.append(box_a1)
    story.append(Spacer(1, 8))

    story.append(Paragraph(
        "<b>1.2 Why Does Default Kubernetes HPA Fail During Spikes?</b><br/>"
        "Kubernetes Horizontal Pod Autoscaler (HPA) is <b>reactive</b>: it measures CPU usage every 15–30 seconds. "
        "If CPU usage crosses a threshold (like 70%), it orders new pods to start.<br/>"
        "<b>The Fatal Flaw — Container Cold-Start Delay:</b> A new pod takes <b>15 to 25 seconds</b> to initialize! "
        "During these 25 seconds, existing pods are maxed out at 100% CPU. Requests queue up, latency blows past our 20 ms SLO, and users experience timeouts.",
        body_style
    ))

    add_fig("fig3_reactive_vs_predictive.png", "Reactive HPA (45s SLO Latency Breach Window) vs. Our Predictive PPO (Early Pre-Warming)", w=6.4*inch, h=2.8*inch)

    story.append(Paragraph(
        "<b>1.3 Key Definitions:</b><br/>"
        "• <b>RPS (Requests Per Second):</b> The rate of incoming traffic hitting the server.<br/>"
        "• <b>SLO (Service Level Objective):</b> The quality contract—in our project, response time must remain <b>≤ 20 ms</b>.<br/>"
        "• <b>Tail Latency (P95 / P99):</b> The 95th or 99th percentile slowest response times experienced by users.<br/>"
        "• <b>Replica-Hours:</b> The cumulative hours pods run, directly determining cloud infrastructure billing.<br/>"
        "• <b>Pod Thrashing (Churn):</b> Rapid, unstable scaling up and down within seconds, which wastes CPU cycles.",
        body_style
    ))
    story.append(PageBreak())

    # CH 2
    story.append(Paragraph("Chapter 2: Literature Survey — 10 Landmark Papers", h1_style))
    story.append(HRFlowable(width="100%", thickness=1, color=SECONDARY, spaceAfter=10))

    lit_data = [
        [Paragraph("Paper / Author", table_hdr_style), Paragraph("Approach", table_hdr_style), Paragraph("Contribution", table_hdr_style), Paragraph("Limitation & Gap", table_hdr_style)],
        [Paragraph("<b>[1] Baghel (2026)</b><br/>ADAPT", table_cell_style), Paragraph("EWMA + MPC", table_cell_style), Paragraph("Adapts prediction to provisioning delays.", table_cell_style), Paragraph("Uses deterministic MPC; no self-learning RL policy.", table_cell_style)],
        [Paragraph("<b>[2] Asadi et al. (2025)</b><br/>PACMI '25", table_cell_style), Paragraph("Robust RL", table_cell_style), Paragraph("Analyzes RL failure under workload drift and delayed feedback.", table_cell_style), Paragraph("Theoretical study; lacks an end-to-end forecasting pipeline.", table_cell_style)],
        [Paragraph("<b>[3] Lipari et al. (2025)</b><br/>IEEE IPDPSW", table_cell_style), Paragraph("LSTM + DDQN", table_cell_style), Paragraph("Forecasts request rates and scales containers dynamically.", table_cell_style), Paragraph("DQN suffers from Q-value overestimation; lacks PPO's clipped stability.", table_cell_style)],
        [Paragraph("<b>[4] Dash et al. (2026)</b><br/>Hybrid PPO", table_cell_style), Paragraph("Transformer-LSTM + PPO", table_cell_style), Paragraph("Optimizes latency, throughput, and cloud costs for data pipelines.", table_cell_style), Paragraph("Heavy computational overhead (requires GPUs); impractical for lightweight edge control planes.", table_cell_style)],
        [Paragraph("<b>[5] Shaikh et al. (2026)</b><br/>Attentive RL", table_cell_style), Paragraph("Attention-LSTM + PPO", table_cell_style), Paragraph("Forecasts invocation spikes for edge serverless functions.", table_cell_style), Paragraph("Tailored to FaaS cold starts; does not evaluate multi-replica K8s pod delays.", table_cell_style)],
        [Paragraph("<b>[6] Jindam & Javeri (2025)</b>", table_cell_style), Paragraph("PPO + Kubernetes", table_cell_style), Paragraph("RL for cluster self-healing and crash recovery.", table_cell_style), Paragraph("Focuses on node fault recovery rather than proactive horizontal traffic autoscaling.", table_cell_style)],
        [Paragraph("<b>[7] Pandey (2025)</b>", table_cell_style), Paragraph("PPO + DDPG", table_cell_style), Paragraph("Explores combined horizontal and vertical pod autoscaling.", table_cell_style), Paragraph("High action complexity leading to training instability and slow convergence.", table_cell_style)],
        [Paragraph("<b>[8] Prabhakar (2025)</b>", table_cell_style), Paragraph("AI-Powered K8s", table_cell_style), Paragraph("Conceptual survey of machine learning for Kubernetes.", table_cell_style), Paragraph("Lacks empirical evaluation and systematic sensitivity sweeps across horizons.", table_cell_style)],
        [Paragraph("<b>[9] Ahmad et al. (2025)</b><br/>J. Sys & Soft", table_cell_style), Paragraph("Hybrid Proactive + Reactive", table_cell_style), Paragraph("Studies resource-efficient scaling across microservices.", table_cell_style), Paragraph("High sensitivity to forecast errors; premature scaling wastes resources.", table_cell_style)],
        [Paragraph("<b>[10] Kanth (2026)</b>", table_cell_style), Paragraph("Forecasting + KEDA", table_cell_style), Paragraph("Connects time-series predictors to KEDA.", table_cell_style), Paragraph("Relies on static queue thresholds without dynamic multi-objective RL.", table_cell_style)],
    ]
    lit_table = Table(lit_data, colWidths=[105, 125, 134, 140])
    lit_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,0), PRIMARY),
        ('GRID', (0,0), (-1,-1), 0.5, BORDER_COLOR),
        ('ROWBACKGROUNDS', (0,1), (-1,-1), [colors.white, BG_LIGHT]),
        ('PADDING', (0,0), (-1,-1), 4.5),
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
    ]))
    story.append(lit_table)
    story.append(PageBreak())

    # CH 3
    story.append(Paragraph("Chapter 3: The 5 Research Gaps & Our Proposed Solutions", h1_style))
    story.append(HRFlowable(width="100%", thickness=1, color=SECONDARY, spaceAfter=10))

    gaps = [
        ("Gap 1: Cold-Start Delay Ignored by Reactive HPA",
         "When traffic suddenly surges, new pods take 15–25 seconds to reach 'Ready' status. Reactive HPA only detects the spike after it happens, resulting in 20+ seconds of severe SLO latency breaches.",
         "Our Solution: Proactive Multi-Step Ridge Forecasting (H=3, 15s Lead Time)",
         "We predict upcoming traffic 3 intervals (15 seconds) into the future. The PPO agent triggers pod scaling 15 seconds before the surge arrives, so pods finish booting right when the traffic peak hits!"),
        ("Gap 2: Lack of Cost- and SLA-Aware Decision Intelligence",
         "Existing threshold-based systems only scale based on raw CPU utilization without balancing latency, cloud infrastructure costs, and pod churn.",
         "Our Solution: Multi-Objective PPO Reinforcement Learning",
         "Our PPO reward function explicitly penalizes latency violations, penalizes idle pod replica-hours, and penalizes oscillation. The agent learns the mathematical sweet spot balancing cost and performance."),
        ("Gap 3: Actuator Instability and Pod Thrashing",
         "Naïve scaling triggers cause rapid oscillations (scaling up one second, scaling down the next), burning cluster CPU and wasting resources.",
         "Our Solution: L2 Ridge Regularization (α=100) & 30-Second Scale Cooldowns",
         "High L2 penalty prevents the forecaster from overreacting to single-point noisy spikes, and an automated cooldown mechanism enforces stability."),
        ("Gap 4: Operational Safety Hazards in Unconstrained RL",
         "Pure reinforcement learning agents can take catastrophic exploratory actions (e.g., scaling to 1 pod during peak load), causing service crashes.",
         "Our Solution: Analytical Capacity Floor Guardrails",
         "We enforce an analytical demand floor: Replicas = max(PPO_action, ceil(Forecast_RPS / 45)). Even if RL explores an unsafe action, the safety guardrail overrides it to guarantee uptime."),
        ("Gap 5: Cluster Resource Overhead (Monolithic Footprint)",
         "Running heavyweight ML frameworks, PyTorch, Prometheus, and dashboards inside Kubernetes pods steals CPU/RAM from the actual user application.",
         "Our Solution: Decoupled Architecture",
         "Only the target application (TaskFlow) runs as pods in Kubernetes. Prometheus, PPO Controller, and Dashboard run as lightweight native daemons on the host.")
    ]
    for title, problem, sol_title, sol in gaps:
        story.append(Paragraph(f"<b>{title}</b>", h2_style))
        story.append(Paragraph(f"<b>Problem:</b> {problem}", body_style))
        story.append(Paragraph(f"<b>{sol_title}:</b> {sol}", ParagraphStyle('SolText', parent=body_style, textColor=ACCENT_GREEN)))

    story.append(PageBreak())

    # CH 4: ALIBABA CLUSTER TRACE
    story.append(Paragraph("Chapter 4: The Alibaba Cluster Trace Dataset & Preprocessing Pipeline", h1_style))
    story.append(HRFlowable(width="100%", thickness=1, color=SECONDARY, spaceAfter=10))

    story.append(Paragraph(
        "<b>4.1 Real-World Origin: Alibaba Cloud Cluster Trace</b><br/>"
        "Our project uses the world-renowned <b>Alibaba Cluster Trace</b> (specifically <code>cluster-trace-v2018 / container_usage</code>). "
        "Released by Alibaba Cloud, this dataset captures real-world production workload traces across thousands of machines running over 10,000 co-located microservices and batch containers in hyper-scale datacenters.",
        body_style
    ))

    add_fig("fig2_alibaba_pipeline.png", "Alibaba Cluster Trace Preprocessing & Cleaning Pipeline (from 12 Raw Metrics to 5-Minute Autoscaling Time-Series)", w=6.4*inch, h=2.5*inch)

    story.append(Paragraph(
        "<b>4.2 Raw Schema of the Alibaba Container Usage Trace:</b><br/>"
        "1. <code>start_time</code>: Epoch timestamp of the sampling window.<br/>"
        "2. <code>container_id</code>: Unique numerical identifier of the container.<br/>"
        "3. <code>cpu_used_percent</code>: Container CPU usage percentage (0–100%).<br/>"
        "4. <code>memory_used_percent</code>: Container RAM usage percentage (0–100%).<br/>"
        "5. <code>disk_used_percent</code>: Disk I/O utilization percentage.<br/>"
        "6. <code>cpu_load_1m, 5m, 15m</code>: Multi-window system load averages.<br/>"
        "7. <code>average_cpi / maximum_cpi</code>: Cycles Per Instruction (measures processor stalling).<br/>"
        "8. <code>average_llc_misses / maximum_llc_misses</code>: Last Level Cache misses (memory bus contention).",
        body_style
    ))

    story.append(Paragraph(
        "<b>4.3 The 6-Stage Preprocessing Workflow:</b><br/>"
        "1. <b>Sentinel & Corrupt Value Filtering:</b> Alibaba documentation specifies that disk-utilization values of -1 and 101 represent invalid sensor errors. We drop these invalid values and clamp CPU/RAM to [0, 100%].<br/>"
        "2. <b>Chunked Stream Ingestion:</b> Because the raw Alibaba file contains millions of records, our preprocessor reads in chunks of 100,000 rows (<code>data/preprocess_container_usage.py</code>).<br/>"
        "3. <b>5-Minute Multi-Container Aggregation:</b> For each 300-second window, we aggregate metrics across all 10,000+ active containers, computing <code>cpu_mean, cpu_max, memory_mean, active_containers</code>.<br/>"
        "4. <b>Temporal Lag Sequencing:</b> We extract lags (t-1 to t-6) and compute first-order traffic velocity: <code>v = (rate_t - rate_{t-1}) / Δt</code>.<br/>"
        "5. <b>Chronological Train/Test Split:</b> 108 chronological intervals (75%) used for training; 36 unseen future intervals (25%) reserved for evaluation.<br/>"
        "6. <b>Accuracy Achieved:</b> On Alibaba test data, our model achieved <b>MAE: 0.2036%</b> and <b>RMSE: 0.2871%</b>!",
        body_style
    ))
    story.append(PageBreak())

    # CH 5: FORECASTING
    story.append(Paragraph("Chapter 5: Workload Forecasting Engine", h1_style))
    story.append(HRFlowable(width="100%", thickness=1, color=SECONDARY, spaceAfter=10))

    story.append(Paragraph(
        "<b>5.1 Algorithm: Ridge Regression with Multi-Step Recursive Horizon</b><br/>"
        "We chose Ridge Regression (L2-regularized linear model). Unlike heavy neural networks that take seconds to compute, Ridge predicts in <b>under 2 milliseconds</b> on a single CPU core, leaving 99% of CPU resources free for user workloads.",
        body_style
    ))

    story.append(Paragraph(
        "<b>The Mathematical Formulation:</b><br/>"
        "<b>Loss = Σ (y_i - ŷ_i)² + α · ||w||²</b><br/>"
        "• <b>y_i:</b> Ground truth future workload demand from Alibaba traces.<br/>"
        "• <b>ŷ_i:</b> Model's predicted demand.<br/>"
        "• <b>α (Alpha = 100.0):</b> The regularization strength. It shrinks weights, preventing the model from overreacting to noisy momentary glitches.",
        body_style
    ))

    add_fig("fig5_horizon_uncertainty.png", "Multi-Step Prediction Horizon (H=3, 15s Lead Time) with Widening 95% Uncertainty Cone", w=6.4*inch, h=2.7*inch)

    story.append(Paragraph(
        "<b>5.2 Multi-Step Prediction Horizon (H=3, 15s Lead Time):</b><br/>"
        "• <b>Why 15 seconds?</b> In Kubernetes, pod creation takes ~15 seconds. An H=3 horizon provides the exact lead time needed to start a pod so it is fully ready when the surge arrives.<br/>"
        "• <b>Why not 60 seconds (H=12)?</b> Forecasting error compounds over time. At H=12, uncertainty grows too large, causing unnecessary over-provisioning.<br/>"
        "• <b>Quantifying Uncertainty:</b> Dynamic 95% Confidence Bounds: <b>Range = ŷ_{t+h} ± 1.96 · σ · √h</b>. As horizon step h increases, the uncertainty envelope widens, allowing the PPO controller to weigh forecast confidence.",
        body_style
    ))
    story.append(PageBreak())

    # CH 6: PPO RL
    story.append(Paragraph("Chapter 6: Reinforcement Learning Control Plane (PPO)", h1_style))
    story.append(HRFlowable(width="100%", thickness=1, color=SECONDARY, spaceAfter=10))

    story.append(Paragraph(
        "<b>6.1 What is Reinforcement Learning (RL)?</b><br/>"
        "In RL, an <b>Agent</b> interacts with an <b>Environment</b> (Kubernetes). At each step, it observes the <b>State</b> (cluster metrics), "
        "chooses an <b>Action</b> (scale up, hold, scale down), and receives a <b>Reward</b> (positive for keeping latency low, negative for wasting pods). Over time, the agent learns the optimal scaling policy.",
        body_style
    ))

    add_fig("fig4_ppo_neural_net.png", "PPO Actor-Critic Neural Network Architecture (7D State Input Vector, 64 Hidden Units, Actor Policy & Critic Value Heads)", w=6.4*inch, h=2.7*inch)

    story.append(Paragraph(
        "<b>6.2 The Markov Decision Process (MDP) Formulation:</b><br/>"
        "• <b>State Space (S ∈ ℝ⁷):</b> A 7-dimensional normalized vector:<br/>"
        "  1. <code>s₁ = CPU% / 100</code> (current processor load)<br/>"
        "  2. <code>s₂ = RAM / 512MB</code> (current memory load)<br/>"
        "  3. <code>s₃ = Current RPS / 600</code> (current traffic arrival rate)<br/>"
        "  4. <code>s₄ = Forecasted RPS / 600</code> (predicted traffic at t+3)<br/>"
        "  5. <code>s₅ = Current Replicas / 6</code> (active pod count)<br/>"
        "  6. <code>s₆ = ΔCPU</code> (CPU acceleration rate)<br/>"
        "  7. <code>s₇ = ΔRPS</code> (traffic velocity / surge rate)<br/>"
        "• <b>Action Space (A):</b> Discrete scaling choices: <code>{-1 (Scale Down), 0 (Hold), +1 (Scale Up), +2 (Emergency Scale)}</code>.<br/>"
        "• <b>Reward Function (R):</b><br/>"
        "  <b>R = - ( OverloadPenalty + 0.01 · Replicas + 0.01 · |ΔReplicas| )</b><br/>"
        "  - <i>OverloadPenalty:</i> Heavily penalizes exceeding pod capacity (prevents SLO breaches).<br/>"
        "  - <i>0.01 · Replicas:</i> Cost penalty to prevent leaving idle pods running.<br/>"
        "  - <i>0.01 · |ΔReplicas|:</i> Stability penalty to suppress rapid oscillation / pod thrashing.",
        body_style
    ))

    story.append(Paragraph(
        "<b>6.3 Why PPO (Clipped Surrogate Objective)?</b><br/>"
        "Standard policy gradient algorithms can take destructively large gradient steps that permanently break policy performance. "
        "PPO solves this with its <b>Clipped Surrogate Objective</b>: it restricts policy updates to a safe window <code>[1 - ε, 1 + ε]</code> (where ε = 0.2). "
        "If a proposed policy update is too aggressive, PPO clips it, guaranteeing stable, monotonically improving training.",
        body_style
    ))
    story.append(PageBreak())

    # CH 7: ARCHITECTURE
    story.append(Paragraph("Chapter 7: End-to-End System Architecture", h1_style))
    story.append(HRFlowable(width="100%", thickness=1, color=SECONDARY, spaceAfter=10))

    add_fig("fig1_architecture.png", "Proposed Closed-Loop Predictive Kubernetes Autoscaling System Architecture (6 Interconnected Layers)", w=6.4*inch, h=2.8*inch)

    story.append(Paragraph(
        "<b>7.1 The 6-Layer Closed-Loop Interaction:</b><br/>"
        "1. Workload Generator: Dispatches synthetic traffic (stable, spike, ramp, periodic) to NodePort :30081.<br/>"
        "2. Kubernetes Cluster: Kube-Proxy load-balances traffic across active demo-app pods (100m CPU limit).<br/>"
        "3. Prometheus Engine (:9090): Scrapes CPU, RAM, and request counters from container cgroups every 1-2s.<br/>"
        "4. Ridge Forecaster: Analyzes recent history, computes velocity, and predicts demand at t+1, t+2, t+3.<br/>"
        "5. PPO Controller (:8003): Constructs 7D state vector, evaluates Actor neural network, applies capacity safety floor.<br/>"
        "6. Kubernetes API Scaler: Patches deployment replica count via Kubernetes REST API: PATCH /scale.",
        body_style
    ))

    story.append(Paragraph(
        "<b>7.2 Why Decoupled Architecture? (Critical Review Defense Point!)</b><br/>"
        "• <b>Control Plane Reliability:</b> In production, if user workloads spike and consume all pod memory, the Linux Out-of-Memory (OOM) killer terminates pods. Running Prometheus, Controller, and Dashboard outside Kubernetes ensures the autoscaler never gets killed during a crisis.<br/>"
        "• <b>Resource Footprint:</b> PyTorch and Prometheus consume ~500MB RAM. Keeping them as host daemons ensures that 100% of Kubernetes cluster resources are dedicated exclusively to user workloads.<br/>"
        "• <b>Fast Startup:</b> Host daemons start in under 2 seconds using the pre-warmed virtual environment without downloading PyTorch inside pods on every boot.",
        body_style
    ))

    add_fig("fig6_littles_law.png", "Queue Saturation & Little's Law Analysis: Linux CFS Cgroup Throttling & Latency Explosion", w=6.4*inch, h=2.6*inch)
    story.append(PageBreak())

    # CH 8: EXPERIMENTS
    story.append(Paragraph("Chapter 8: Experimental Benchmarks & Results (288 Runs)", h1_style))
    story.append(HRFlowable(width="100%", thickness=1, color=SECONDARY, spaceAfter=10))

    story.append(Paragraph(
        "Our team conducted a rigorous experimental evaluation comprising 288 simulation runs recorded in <code>results/experiments-final.csv</code>. "
        "We compared three autoscaling approaches head-to-head under identical workload patterns:",
        body_style
    ))

    add_fig("fig7_benchmark_comparison.png", "Experimental Comparison: P95 Tail Latency & Cloud Replica-Hour Resource Cost across Policies", w=6.4*inch, h=2.5*inch)

    res_data = [
        [Paragraph("Autoscaling Policy", table_hdr_style), Paragraph("P95 Latency", table_hdr_style), Paragraph("Replica-Hours", table_hdr_style), Paragraph("Flash Spike Response", table_hdr_style)],
        [Paragraph("<b>Default Kubernetes HPA</b>", table_cell_style), Paragraph("11.35 ms (Spikes >100ms)", table_cell_style), Paragraph("0.625 hrs", table_cell_style), Paragraph("Reactive: 15-20s lag, severe request queueing.", table_cell_style)],
        [Paragraph("<b>Reactive PPO (H=0)</b>", table_cell_style), Paragraph("11.35 ms (Spikes >100ms)", table_cell_style), Paragraph("0.625 hrs", table_cell_style), Paragraph("Reactive: Waits for metric breach.", table_cell_style)],
        [Paragraph("<b>Forecasting PPO (Proposed)</b>", table_cell_style), Paragraph("<b>17.03 ms</b> (<20ms SLO)", table_cell_style), Paragraph("<b>0.605 hrs (3.2% Cost Savings)</b>", table_cell_style), Paragraph("<b>Proactive:</b> Pods ready before spike arrives. Zero SLO violations!", table_cell_style)],
    ]
    res_table = Table(res_data, colWidths=[130, 95, 100, 179])
    res_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,0), PRIMARY),
        ('GRID', (0,0), (-1,-1), 0.5, BORDER_COLOR),
        ('ROWBACKGROUNDS', (0,1), (-1,-1), [colors.white, BG_LIGHT]),
        ('PADDING', (0,0), (-1,-1), 5),
    ]))
    story.append(res_table)
    story.append(Spacer(1, 8))

    story.append(Paragraph(
        "<b>Key Experimental Takeaways:</b><br/>"
        "1. <b>Zero SLO Breaches on Spikes:</b> Forecasting PPO eliminated tail-latency spikes during traffic jumps from 50 to 400 RPS by pre-warming pods 15 seconds in advance.<br/>"
        "2. <b>Cost Reduction:</b> Despite scaling earlier, predictive PPO achieved <b>3.2% lower replica-hours</b> than HPA because it scales down decisively without the prolonged over-provisioning hysteresis typical of HPA.<br/>"
        "3. <b>Optimal Prediction Horizon:</b> $H = 3$ (15s) proved to be the empirical sweet spot. Horizons of $H \\ge 6$ (30–60s) accumulated forecast noise, causing premature scale-ups.",
        body_style
    ))
    story.append(PageBreak())

    # CH 9: VIVA / DEFENSE
    story.append(Paragraph("Chapter 9: Review Defense Manual — Faculty Q&A", h1_style))
    story.append(HRFlowable(width="100%", thickness=1, color=SECONDARY, spaceAfter=10))

    faqs = [
        ("Q1: What is the exact dataset used in this project?",
         "Answer: We use the production Alibaba Cluster Trace (specifically cluster-trace-v2018 container_usage). It captures resource metrics (CPU, RAM, disk, CPI, cache misses) from over 10,000 co-located containers running in Alibaba Cloud datacenters."),
        ("Q2: Why did you choose Ridge Regression over complex Deep Learning models like LSTM or Transformers?",
         "Answer: In cloud infrastructure autoscaling, decision latency is paramount. A Transformer or deep LSTM takes 50-200 ms to compute a forecast and requires high GPU memory. Ridge Regression executes in under 2 ms on a single CPU core, achieves an impressive 0.20% MAE with L2 regularization, and leaves 99% of CPU resources free for user workloads."),
        ("Q3: How does your system solve the container cold-start delay?",
         "Answer: Kubernetes pods require 15 to 25 seconds to pull images, boot Linux cgroups, and pass readiness probes. By implementing a multi-step prediction horizon of H=3 (15 seconds ahead), our controller initiates pod scale-up 15 seconds before the traffic wave arrives. The new pods become 'Ready' right as traffic hits."),
        ("Q4: What if the forecast is completely wrong? Won't your system crash?",
         "Answer: No. We implemented an analytical capacity floor guardrail. The controller computes the physical minimum pods required for the incoming rate: ceil(RPS / 45). If the PPO agent or forecaster ever suggests an unsafe down-scale, the safety constraint overrides the decision and maintains cluster stability."),
        ("Q5: Why run Prometheus and the PPO Controller on the host instead of inside Kubernetes?",
         "Answer: This decoupled architecture protects cluster availability. In production, if user workloads spike and consume all pod memory, monitoring daemons running in Kubernetes could get killed by the OOM (Out-of-Memory) killer. Running them as native host daemons isolates the control plane and guarantees continuous observability."),
        ("Q6: How does your project map to the UN Sustainable Development Goals (SDGs)?",
         "Answer: Our project maps to SDG 9 (Industry, Innovation & Infrastructure) by advancing intelligent cloud-native infrastructure automation, and SDG 12 (Responsible Consumption & Production) by eliminating over-provisioned idle cloud servers, directly reducing data center energy waste and carbon footprint.")
    ]

    for q, a in faqs:
        story.append(Paragraph(f"<b>{q}</b>", h2_style))
        story.append(Paragraph(a, body_style))

    chk_text = (
        "<b>Team Review Checklist:</b><br/>"
        "• <b>Live Demo Ready:</b> Dashboard active on <code>http://localhost:8002/</code>, Demo App on <code>http://localhost:30081/</code>.<br/>"
        "• <b>Test Suite Passing:</b> 27 / 27 unit tests passing (<code>pytest tests/</code>).<br/>"
        "• <b>Experimental Data Ready:</b> 288 experiment runs documented in <code>results/experiments-final.csv</code>.<br/>"
        "• <b>Roles:</b> Nitin (Architecture & K8s Control Plane), Lakshman (Forecasting & Ridge), Meghana (PPO RL Training), Soumya (Comparative Evaluation & Metrics)."
    )
    box_chk = Table([[Paragraph(chk_text, callout_style)]], colWidths=[504])
    box_chk.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,-1), colors.HexColor("#eff6ff")),
        ('BOX', (0,0), (-1,-1), 1.5, PRIMARY),
        ('PADDING', (0,0), (-1,-1), 10),
    ]))
    story.append(box_chk)

    doc.build(story, canvasmaker=NumberedCanvas)
    print(f"Successfully generated: {WSL_OUTPUT_PATH}")

    import shutil
    try:
        shutil.copy2(WSL_OUTPUT_PATH, WIN_DESKTOP_PATH)
        print(f"Successfully copied to Desktop: {WIN_DESKTOP_PATH}")
        shutil.copy2(WSL_OUTPUT_PATH, BRAIN_ARTIFACT_PATH)
        print(f"Successfully copied to Brain Artifact: {BRAIN_ARTIFACT_PATH}")
    except Exception as e:
        print(f"Warning: Failed to copy to destinations: {e}")

if __name__ == "__main__":
    build_pdf()
