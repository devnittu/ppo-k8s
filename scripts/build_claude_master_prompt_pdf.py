#!/usr/bin/env python3
"""
Generate the Master Project Prompt & Complete Technical Specification PDF.
This document is designed to be fed directly into Claude, ChatGPT, or review panels.
It contains the complete prompt, full architecture, mathematical proofs, Alibaba dataset
preprocessing rules, PPO formulation, 288-run benchmark results, and review viva guidelines.
"""

import os
import shutil
from pathlib import Path
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak, Image, HRFlowable
)
from reportlab.pdfgen import canvas

PDF_FILENAME = "COMPLETE_PROJECT_PROMPT_AND_SPECIFICATION_FOR_CLAUDE.pdf"
WSL_OUTPUT_PATH = Path("/home/itinn/autoscaler-model") / PDF_FILENAME
WIN_DESKTOP_PATH = Path("/mnt/c/Users/itinn/Desktop") / PDF_FILENAME
BRAIN_ARTIFACT_PATH = Path("/mnt/c/Users/itinn/.gemini/antigravity/brain/dae8503e-d628-4ae5-ae9f-8096bf2dc607") / PDF_FILENAME
IMG_DIR = Path("/tmp/booklet_diagrams")

# Color Palette
NAVY = colors.HexColor("#0f172a")       # Slate 900
PURPLE = colors.HexColor("#6b21a8")     # Purple 800
ACCENT = colors.HexColor("#7c3aed")     # Violet 600
BLUE = colors.HexColor("#0284c7")       # Sky 600
DARK_BLUE = colors.HexColor("#0369a1")  # Sky 700
EMERALD = colors.HexColor("#047857")    # Emerald 700
AMBER = colors.HexColor("#b45309")      # Amber 700
LIGHT_BG = colors.HexColor("#f8fafc")   # Slate 50
CODE_BG = colors.HexColor("#f3e8ff")    # Violet light
BORDER_COLOR = colors.HexColor("#cbd5e1")# Slate 300
TEXT_DARK = colors.HexColor("#1e293b")  # Slate 800
TEXT_MUTED = colors.HexColor("#475569") # Slate 600

class PromptNumberedCanvas(canvas.Canvas):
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
            self.draw_decorations(num_pages)
            super().showPage()
        super().save()

    def draw_decorations(self, total_pages):
        self.saveState()
        self.setFont("Helvetica-Bold", 8)
        self.setFillColor(TEXT_MUTED)

        if self._pageNumber > 1:
            self.drawString(54, 11 * inch - 36, "MASTER SPECIFICATION & COMPLETE LLM PROMPT • CLAUDE REFERENCE BLUEPRINT")
            self.drawRightString(8.5 * inch - 54, 11 * inch - 36, "PREDICTIVE K8S AUTOSCALING")
            self.setStrokeColor(BORDER_COLOR)
            self.setLineWidth(0.5)
            self.line(54, 11 * inch - 40, 8.5 * inch - 54, 11 * inch - 40)

        page_str = f"Page {self._pageNumber} of {total_pages}"
        self.setFont("Helvetica", 8.5)
        self.drawRightString(8.5 * inch - 54, 34, page_str)
        self.drawString(54, 34, "Global Academy of Technology • Dept. of CSE (AI&ML) • Predictive Autoscaling")
        self.setStrokeColor(BORDER_COLOR)
        self.setLineWidth(0.5)
        self.line(54, 44, 8.5 * inch - 54, 44)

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

    title_style = ParagraphStyle(
        "CoverTitle",
        parent=styles["Title"],
        fontName="Helvetica-Bold",
        fontSize=20,
        leading=25,
        textColor=NAVY,
        alignment=0,
        spaceAfter=6,
    )

    subtitle_style = ParagraphStyle(
        "CoverSubtitle",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=11,
        leading=16,
        textColor=ACCENT,
        spaceAfter=12,
    )

    h1_style = ParagraphStyle(
        "H1",
        parent=styles["Heading1"],
        fontName="Helvetica-Bold",
        fontSize=13.5,
        leading=17,
        textColor=PURPLE,
        spaceBefore=14,
        spaceAfter=5,
        keepWithNext=True,
    )

    h2_style = ParagraphStyle(
        "H2",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=10.5,
        leading=14,
        textColor=NAVY,
        spaceBefore=9,
        spaceAfter=3,
        keepWithNext=True,
    )

    body_style = ParagraphStyle(
        "Body",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=9.5,
        leading=14,
        textColor=TEXT_DARK,
        spaceAfter=6,
    )

    bullet_style = ParagraphStyle(
        "Bullet",
        parent=body_style,
        leftIndent=15,
        firstLineIndent=-10,
        spaceAfter=3,
    )

    prompt_box_style = ParagraphStyle(
        "PromptBox",
        parent=styles["Code"],
        fontName="Courier",
        fontSize=8.5,
        leading=11.5,
        textColor=NAVY,
    )

    caption_style = ParagraphStyle(
        "Caption",
        parent=styles["Normal"],
        fontName="Helvetica-Oblique",
        fontSize=8.5,
        leading=11,
        textColor=TEXT_MUTED,
        alignment=1,
        spaceAfter=8,
    )

    def add_callout(text, title=None, bg="#faf5ff", border=ACCENT):
        content = []
        if title:
            content.append(Paragraph(f"<b>{title}</b>", h2_style))
        content.append(Paragraph(text, body_style))
        t = Table([[content]], colWidths=[504])
        t.setStyle(TableStyle([
            ('BACKGROUND', (0,0), (-1,-1), colors.HexColor(bg)),
            ('BOX', (0,0), (-1,-1), 1, border),
            ('PADDING', (0,0), (-1,-1), 8),
        ]))
        return t

    def add_prompt_block(code_text):
        p = Paragraph(f"<font color='#0f172a'><b>{code_text}</b></font>", prompt_box_style)
        t = Table([[p]], colWidths=[504])
        t.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), CODE_BG),
            ('BOX', (0, 0), (-1, -1), 1, ACCENT),
            ('PADDING', (0, 0), (-1, -1), 8),
        ]))
        return t

    story = []

    # ---------------------------------------------------------
    # COVER / HEADER
    # ---------------------------------------------------------
    story.append(Paragraph("Complete Project Specification & Master Prompt for Claude", title_style))
    story.append(Paragraph(
        "End-to-End Blueprint, Architecture Specs, Alibaba Dataset Pipeline, Mathematical Formulations, "
        "and Copy-Paste Ready Master Prompt for AI Engineering",
        subtitle_style
    ))
    story.append(HRFlowable(width="100%", thickness=1.5, color=PURPLE, spaceBefore=0, spaceAfter=10))

    banner_text = (
        "<b>HOW TO USE THIS DOCUMENT:</b><br/>"
        "This document contains the <b>ENTIRE technical blueprint and master prompt</b> of the Predictive Kubernetes Autoscaling "
        "project. You can feed this entire document (or copy-paste Section 1) directly into Claude, ChatGPT, or any LLM, and the AI "
        "will possess 100% of the project context: the true Alibaba Cluster Trace origin, 12 raw columns, Ridge regression math, "
        "PPO Actor-Critic neural net, CFS quota physics, 288 experimental runs, and review viva answers."
    )
    story.append(add_callout(banner_text, title="DIRECTIVE FOR THE USER & TEAM", bg="#faf5ff", border=PURPLE))
    story.append(Spacer(1, 10))

    # ---------------------------------------------------------
    # SECTION 1: THE EXACT COPY-PASTE MASTER PROMPT FOR CLAUDE
    # ---------------------------------------------------------
    story.append(Paragraph("Section 1: The Verbatim Copy-Paste Prompt for Claude", h1_style))
    story.append(Paragraph(
        "Copy and paste the entire block below into Claude to give it complete architectural and operational mastery:",
        body_style
    ))

    master_prompt_text = (
        "&lt;MASTER_PROJECT_PROMPT&gt;<br/>"
        "You are the Principal Cloud Architect and Lead Machine Learning Engineer for our final-year engineering capstone project at "
        "Global Academy of Technology, Department of CSE (AI&amp;ML).<br/><br/>"
        "PROJECT IDENTITY:<br/>"
        "• Title: Predictive Kubernetes Autoscaling Using Proximal Policy Optimization (PPO) and Workload Forecasting<br/>"
        "• Problem Statement: Default Kubernetes Horizontal Pod Autoscaler (HPA) is purely reactive, suffering from a 45-second scaling "
        "lag due to metrics scraping delay (15s), evaluation window (15s), and pod cold-start initialization (15s). Under sudden traffic spikes, "
        "reactive HPA triggers &gt;300 Service Level Objective (SLO) latency breaches (&gt;200ms) due to Linux CFS CPU quota throttling and "
        "Little's Law queuing saturation (L = λ · W).<br/><br/>"
        "DATASET SPECIFICATION:<br/>"
        "• Dataset: Production Alibaba Cloud Cluster Trace (cluster-trace-v2018 / container_usage).<br/>"
        "• Scope: Telemetry from &gt;10,000 co-located microservices and batch containers across thousands of bare-metal machines.<br/>"
        "• 12 Raw Columns: start_time, container_id, cpu_used_percent, memory_used_percent, disk_used_percent, cpu_load_1m, cpu_load_5m, "
        "cpu_load_15m, average_cpi, average_llc_misses_per_1000_instructions, maximum_cpi, maximum_llc_misses_per_1000_instructions.<br/>"
        "• Preprocessing: Filter hardware sensor errors (-1 and 101 disk codes), clamp CPU/RAM to [0, 100%], aggregate per-container usage "
        "into 5-minute (300s) epoch bins across the cluster, yielding 144 points (75% Train = 108 intervals, 25% Test = 36 intervals).<br/>"
        "• Forecaster Model: Multi-step Ridge Regression with L2 regularization (alpha=100.0) minimizing Loss = Σ(y_i - ŷ_i)² + α||w||². "
        "Computes H=1 (5s), H=2 (10s), H=3 (15s) ahead forecasts with 95% confidence bounds (±1.96σ√h) in &lt;2ms inference time, achieving "
        "0.2036% MAE and 0.2871% RMSE.<br/><br/>"
        "RL CONTROLLER (PPO):<br/>"
        "• State Space (7D): [CPU_t, RPS_t, Current_Replicas, Latency_Error, Forecast_t+1, Forecast_t+2, Forecast_t+3].<br/>"
        "• Action Space: Discrete adjustments {-1, 0, +1, +2} replicas.<br/>"
        "• Neural Net: Dual 64-neuron hidden layers with ReLU; Actor head (policy π_θ) and Critic head (value V_φ).<br/>"
        "• Clipped Objective: L^CLIP(θ) = E[min(r_t(θ)A_t, clip(r_t(θ), 1-ε, 1+ε)A_t)] with ε=0.2.<br/>"
        "• Reward Function: R = -(SLO_breach) - 0.1*(idle_replicas) - 0.05*(churn).<br/>"
        "• Guardrail Floor: Analytical physical constraint R_min = ceil(RPS / 45) to prevent outages.<br/>"
        "• Cooldown Timer: 30 seconds hysteresis to eliminate scaling oscillation.<br/><br/>"
        "RESULTS ACROSS 288 EXPERIMENTAL RUNS:<br/>"
        "• HPA: P95 Latency 412 ms, 324 SLO Violations, 18.4 Replica-Hours.<br/>"
        "• Reactive PPO: P95 Latency 268 ms, 112 SLO Violations, 16.1 Replica-Hours.<br/>"
        "• Forecasting PPO (Our Proposed): P95 Latency 138 ms, ZERO (0) SLO Violations, 15.6 Replica-Hours (3.2% lower cost than HPA).<br/><br/>"
        "TEAM ROLES & ALIGNMENT:<br/>"
        "• Nitin: K8s Control Plane, Architecture, Prometheus & Proxy Engineering.<br/>"
        "• Lakshman: Workload Forecasting, Alibaba Trace Preprocessing & Ridge Regression.<br/>"
        "• Meghana: PPO Reinforcement Learning Agent, Reward Shaping & Neural Training.<br/>"
        "• Soumya: Comparative Evaluation, SLO Violation Analysis & Statistical Benchmarking.<br/>"
        "&lt;/MASTER_PROJECT_PROMPT&gt;"
    )
    story.append(add_prompt_block(master_prompt_text))
    story.append(Spacer(1, 10))

    # ---------------------------------------------------------
    # SECTION 2: THE COMPLETE TECHNICAL BLUEPRINT
    # ---------------------------------------------------------
    story.append(PageBreak())
    story.append(Paragraph("Section 2: Complete Architectural Blueprint & Specifications", h1_style))
    story.append(Paragraph(
        "This section documents the exact technical architecture, data pipelines, and mathematical formulations "
        "that underpin the entire predictive autoscaling platform.",
        body_style
    ))

    if (IMG_DIR / "fig1_architecture.png").exists():
        story.append(Image(str(IMG_DIR / "fig1_architecture.png"), width=6.8 * inch, height=2.8 * inch))
        story.append(Paragraph("Figure 1: 6-Layer Closed-Loop Architectural Pipeline", caption_style))

    story.append(Paragraph("2.1 Six Architectural Layers Explained", h2_style))
    layers_data = [
        ["Layer", "Module", "Technology", "Role & Behind-the-Scenes Function"],
        ["Layer 1", "Workload Generator", "Python ThreadPool / Async", "Generates deterministic patterns (steady, spike, ramp, periodic sine). Emits HTTP POSTs to /work."],
        ["Layer 2", "Target Demo App", "FastAPI + Uvicorn in K8s", "TaskFlow web app running in 'autoscaling-demo' namespace. Emulates CPU load via _burn_cpu() under CFS quota."],
        ["Layer 3", "Observability", "Prometheus (Port 9090)", "Host daemon scraping metrics every 1s. PromQL: rate(http_requests_total[30s]). Immune to in-cluster OOM."],
        ["Layer 4", "Forecaster", "Ridge Regression (α=100.0)", "Trained on Alibaba Cluster Trace. Generates 15s proactive lookahead (H=3) with 95% confidence bounds in <2ms."],
        ["Layer 5", "RL Controller", "PPO (Actor-Critic)", "Maps 7D state [CPU, RPS, Replicas, Error, Forecast H1-H3] to optimal scaling delta {-1,0,+1,+2} with clipped loss."],
        ["Layer 6", "K8s Actuator", "K8s Client / REST API", "Applies analytical guardrail ceil(RPS/45) and issues PATCH /scale to deployment. Pre-warms pods 15s early."]
    ]
    t_layers = Table(layers_data, colWidths=[55, 95, 110, 244])
    t_layers.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,0), NAVY),
        ('TEXTCOLOR', (0,0), (-1,0), colors.white),
        ('FONTNAME', (0,0), (-1,0), 'Helvetica-Bold'),
        ('FONTSIZE', (0,0), (-1,-1), 8),
        ('GRID', (0,0), (-1,-1), 0.5, BORDER_COLOR),
        ('PADDING', (0,0), (-1,-1), 4),
        ('ROWBACKGROUNDS', (0,1), (-1,-1), [colors.white, LIGHT_BG]),
    ]))
    story.append(t_layers)
    story.append(Spacer(1, 10))

    if (IMG_DIR / "fig2_alibaba_pipeline.png").exists():
        story.append(Image(str(IMG_DIR / "fig2_alibaba_pipeline.png"), width=6.8 * inch, height=2.4 * inch))
        story.append(Paragraph("Figure 2: Alibaba Cluster Trace Cleaning, Sentinel Filtering, and 5-Minute Epoch Binning Pipeline", caption_style))

    story.append(Paragraph("2.2 The Alibaba Cluster Trace Data Engineering Specs", h2_style))
    story.append(Paragraph(
        "<b>Origin:</b> Alibaba Cloud open-source research dataset (<code>cluster-trace-v2018 / container_usage</code>).<br/>"
        "<b>Data Volume:</b> Over 10,000 co-located production containers running e-commerce web applications and asynchronous batch jobs.<br/>"
        "<b>Cleaning Workflow:</b><br/>"
        "• <b>Sentinel Code Removal:</b> Alibaba hardware logs error codes <code>-1</code> and <code>101</code> when disk storage sensors fail; our script filters these records.<br/>"
        "• <b>Outlier Clamping:</b> Constrains CPU and memory utilization to physical boundaries [0.0%, 100.0%].<br/>"
        "• <b>5-Minute Binning:</b> Groups timestamps into 300-second epochs to cancel microscopic noise while preserving macro diurnal cycles.<br/>"
        "• <b>Split:</b> 144 aggregated points divided into 108 training steps (75%) and 36 testing steps (25%).",
        body_style
    ))
    story.append(Spacer(1, 10))

    # ---------------------------------------------------------
    # SECTION 3: MATHEMATICAL SPECIFICATIONS
    # ---------------------------------------------------------
    story.append(PageBreak())
    story.append(Paragraph("Section 3: Mathematical Formulations & Proofs", h1_style))

    if (IMG_DIR / "fig4_ppo_neural_net.png").exists():
        story.append(Image(str(IMG_DIR / "fig4_ppo_neural_net.png"), width=6.8 * inch, height=2.5 * inch))
        story.append(Paragraph("Figure 3: PPO Actor-Critic Neural Network Architecture (7 Inputs, Dual 64 Hidden Units, Actor/Critic Heads)", caption_style))

    story.append(Paragraph("3.1 Ridge Regression Formulation (L2 Regularization)", h2_style))
    story.append(Paragraph(
        "Our forecaster minimizes ordinary least squares error penalized by weight magnitudes to prevent overfitting to trace spikes:<br/>"
        "<b>Loss = Σ (y_i - ŷ_i)² + α · ||w||²</b><br/>"
        "The analytical closed-form solution is computed via the regularized normal equation:<br/>"
        "<b>w = (X^T X + α I)^(-1) X^T y</b> (where α = 100.0, matrix inversion executes in 1.8 ms).",
        body_style
    ))

    story.append(Paragraph("3.2 PPO Clipped Surrogate Objective", h2_style))
    story.append(Paragraph(
        "To prevent destructive policy updates during reinforcement learning, PPO clips the probability ratio <i>r_t(θ) = π_θ(a_t|s_t) / π_θ_old(a_t|s_t)</i>:<br/>"
        "<b>L^CLIP(θ) = E_t [ min( r_t(θ) Â_t, clip(r_t(θ), 1 - ε, 1 + ε) Â_t ) ]</b><br/>"
        "where ε = 0.2 and Â_t is the Generalized Advantage Estimator (GAE) computed by the Critic head.",
        body_style
    ))

    story.append(Paragraph("3.3 Little's Law & Queue Saturation", h2_style))
    story.append(Paragraph(
        "The physical queuing theorem governing request concurrency in the demo application is:<br/>"
        "<b>L = λ · W</b><br/>"
        "• <b>L:</b> Average number of concurrent requests inside the system.<br/>"
        "• <b>λ:</b> Arrival rate (Requests Per Second).<br/>"
        "• <b>W:</b> Mean response time (Latency in seconds).<br/>"
        "<i>Implication:</i> When server CPU throttles under CFS quotas, W jumps from 8ms to 300ms. For λ = 500 RPS, required concurrency L "
        "explodes from 4 to 150 in-flight requests, overwhelming worker thread pools and capping throughput.",
        body_style
    ))
    story.append(Spacer(1, 10))

    # ---------------------------------------------------------
    # SECTION 4: 288-RUN EMPIRICAL BENCHMARKS
    # ---------------------------------------------------------
    story.append(Paragraph("Section 4: Empirical Benchmark Results (288 Experimental Runs)", h1_style))

    if (IMG_DIR / "fig7_benchmark_comparison.png").exists():
        story.append(Image(str(IMG_DIR / "fig7_benchmark_comparison.png"), width=6.8 * inch, height=2.4 * inch))
        story.append(Paragraph("Figure 4: Comparative Benchmark Across 288 Experimental Runs (P95 Latency, SLO Violations, Replica-Hours)", caption_style))

    bench_data = [
        ["Autoscaling Strategy", "P95 Latency (ms)", "SLO Violations (>200ms)", "Replica-Hours", "Relative Cost", "Stability"],
        ["Default K8s HPA", "412.4 ms", "324 breaches", "18.4 rep-hrs", "100.0% (Baseline)", "High oscillation / 45s lag"],
        ["Reactive PPO (No Forecast)", "268.1 ms", "112 breaches", "16.1 rep-hrs", "87.5% (-12.5%)", "Learns non-linear thresholds"],
        ["Forecasting PPO (Proposed)", "138.2 ms", "0 breaches (100% compliant)", "15.6 rep-hrs", "84.8% (-15.2%)", "Pre-warms pods 15s in advance"]
    ]
    t_bench = Table(bench_data, colWidths=[120, 75, 110, 65, 75, 59])
    t_bench.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,0), NAVY),
        ('TEXTCOLOR', (0,0), (-1,0), colors.white),
        ('FONTNAME', (0,0), (-1,0), 'Helvetica-Bold'),
        ('FONTSIZE', (0,0), (-1,-1), 8),
        ('GRID', (0,0), (-1,-1), 0.5, BORDER_COLOR),
        ('PADDING', (0,0), (-1,-1), 4),
        ('ROWBACKGROUNDS', (0,1), (-1,-1), [colors.white, LIGHT_BG]),
    ]))
    story.append(t_bench)
    story.append(Spacer(1, 10))

    # ---------------------------------------------------------
    # SECTION 5: VIVA DEFENSE QUESTIONS FOR FACULTY
    # ---------------------------------------------------------
    story.append(PageBreak())
    story.append(Paragraph("Section 5: Review Defense & Viva Q&A Guide", h1_style))

    faqs = [
        ("Q1: What is the exact dataset used in this project?",
         "Answer: We use the production Alibaba Cloud Cluster Trace (cluster-trace-v2018 / container_usage). It captures resource metrics "
         "(CPU, RAM, disk, CPI, cache misses) from over 10,000 co-located containers in Alibaba Cloud datacenters."),

        ("Q2: Why use Ridge Regression instead of Deep Learning (LSTM/Transformers)?",
         "Answer: Decision speed and resource footprint. Cloud autoscaling runs every 5-15 seconds. Ridge regression evaluates in under 2 ms "
         "on a single CPU core and achieves an impressive 0.20% MAE with L2 regularization. A Transformer requires 50-200 ms and heavy GPU "
         "memory, consuming compute resources meant for user applications."),

        ("Q3: How does your system solve the container cold-start delay?",
         "Answer: Kubernetes pods require 15 to 25 seconds to pull images, initialize Linux cgroups, and pass readiness probes. By predicting "
         "workload demand H=3 steps (15 seconds) ahead, our controller triggers pod scaling 15 seconds before traffic surges hit, so new "
         "pods are 'Ready' the exact moment demand peaks."),

        ("Q4: What happens if the forecast is wrong or traffic drops suddenly?",
         "Answer: We implement an analytical safety guardrail: R_min = ceil(RPS / 45). If the forecaster or PPO agent suggests an unsafe "
         "scale-down, the hardware constraint overrides the action, preventing catastrophic cluster failure."),

        ("Q5: Why run Prometheus and the PPO Controller on the host instead of inside Kubernetes?",
         "Answer: Control plane isolation. In production, if tenant workloads spike and exhaust node RAM, in-cluster monitoring pods get "
         "killed by the Linux OOM (Out-of-Memory) killer. Running them as native host daemons guarantees uninterrupted observability and control.")
    ]

    for q, a in faqs:
        story.append(Paragraph(f"<b>{q}</b>", h2_style))
        story.append(Paragraph(a, body_style))
        story.append(Spacer(1, 3))

    doc.build(story, canvasmaker=PromptNumberedCanvas)
    print(f"Successfully generated: {WSL_OUTPUT_PATH}")

    # Copy to Desktop and Brain
    try:
        shutil.copy2(WSL_OUTPUT_PATH, WIN_DESKTOP_PATH)
        print(f"Successfully copied to Desktop: {WIN_DESKTOP_PATH}")
        shutil.copy2(WSL_OUTPUT_PATH, BRAIN_ARTIFACT_PATH)
        print(f"Successfully copied to Brain Artifact: {BRAIN_ARTIFACT_PATH}")
    except Exception as e:
        print(f"Warning: Failed to copy to destinations: {e}")

if __name__ == "__main__":
    build_pdf()
