"""
generate_charts.py
Generates two presentation-ready charts:
  1. results/chart_improvement.png  — % improvement vs load for both corridors
  2. results/chart_timeline.png     — signal preemption timeline infographic
Run from: setrs/backend/
"""
import sys, pathlib
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import matplotlib.lines as mlines
import numpy as np

OUT = pathlib.Path(__file__).parent.parent / "results"
OUT.mkdir(exist_ok=True)

# ── Palette ───────────────────────────────────────────────────────────────────
BG      = "#0f0f1a"
PANEL   = "#1a1a2e"
C1_ADJ  = "#00d4ff"   # cyan    – C1 Adaptive
C1_AGG  = "#ff9900"   # orange  – C1 Aggressive
C2_ADJ  = "#bb86fc"   # purple  – C2 Adaptive
WHITE   = "#e0e0e0"
GRAY    = "#555577"

# ═══════════════════════════════════════════════════════════════════════════════
# CHART 1 — Improvement vs Load
# ═══════════════════════════════════════════════════════════════════════════════
loads     = [20, 60, 120]
c1_adapt  = [24.9, 25.4, 18.0]
c2_adapt  = [0.0, -7.1, 22.6]

fig, ax = plt.subplots(figsize=(9, 5.5), facecolor=BG)
ax.set_facecolor(PANEL)

# Zero line
ax.axhline(0, color=GRAY, linewidth=1.2, linestyle="--", zorder=1)
ax.text(21, 0.8, "No gain", color=GRAY, fontsize=8.5)

# C1 Adaptive — line + markers
ax.plot(loads, c1_adapt, color=C1_ADJ, linewidth=2.5, marker="o",
        markersize=8, zorder=3, label="C1 Adaptive (Silk Board→St Johns)")
for x, y in zip(loads, c1_adapt):
    ax.annotate(f"{y}%", (x, y), textcoords="offset points",
                xytext=(5, 6), color=C1_ADJ, fontsize=9, fontweight="bold")

# C1 Aggressive — single star
ax.scatter([120], [32.2], color=C1_AGG, marker="*", s=260, zorder=4,
           label="C1 Aggressive (Silk Board→St Johns, HIGH only)")
ax.annotate("32.2%", (120, 32.2), textcoords="offset points",
            xytext=(5, 6), color=C1_AGG, fontsize=9, fontweight="bold")

# C2 Adaptive — line + markers
ax.plot(loads, c2_adapt, color=C2_ADJ, linewidth=2.5, marker="s",
        markersize=7, zorder=3, linestyle="--",
        label="C2 Adaptive (Silk Board→HSR→Koramangala)")
for x, y in zip(loads, c2_adapt):
    ax.annotate(f"{y}%", (x, y), textcoords="offset points",
                xytext=(5, -14), color=C2_ADJ, fontsize=9, fontweight="bold")

# Axes
ax.set_xlim(10, 135)
ax.set_ylim(-14, 38)
ax.set_xticks(loads)
ax.set_xticklabels(["20\n(Low)", "60\n(Medium)", "120\n(High)"],
                   color=WHITE, fontsize=10)
ax.set_yticks(range(-10, 35, 5))
ax.set_yticklabels([f"{v}%" for v in range(-10, 35, 5)], color=WHITE, fontsize=9)
ax.set_xlabel("Background Vehicles", color=WHITE, fontsize=11, labelpad=8)
ax.set_ylabel("Travel Time Reduction", color=WHITE, fontsize=11, labelpad=8)
ax.set_title("SETRS — Signal Preemption Improvement vs Traffic Load\n"
             "Validated on OSM Bengaluru Network (Seed 42)",
             color=WHITE, fontsize=12, fontweight="bold", pad=14)

ax.tick_params(colors=WHITE)
for spine in ax.spines.values():
    spine.set_edgecolor(GRAY)
ax.grid(axis="y", color=GRAY, linewidth=0.5, alpha=0.5)

legend = ax.legend(loc="upper left", facecolor=PANEL, edgecolor=GRAY,
                   labelcolor=WHITE, fontsize=9, framealpha=0.9)

fig.tight_layout()
p1 = OUT / "chart_improvement.png"
fig.savefig(p1, dpi=150, bbox_inches="tight", facecolor=BG)
plt.close(fig)
print(f"Saved: {p1}")


# ═══════════════════════════════════════════════════════════════════════════════
# CHART 2 — Preemption Timeline infographic
# ═══════════════════════════════════════════════════════════════════════════════
GREEN_COL   = "#00ff88"
YELLOW_COL  = "#ffaa00"
RED_COL     = "#ff4455"
RESTORE_COL = "#44445a"
AMB_COL     = "#ff2244"

n_junctions = 5
jx = np.linspace(0.15, 0.95, n_junctions)   # x-positions (normalised)
panel_h = 0.22
panel_ys = [0.72, 0.42, 0.12]               # centres of 3 time panels
labels = ["t = 0 s\n(Ambulance departs)", "t = 30 s", "t = 60 s"]

# ambulance position index (0-based) at each time panel
amb_pos = [0, 1, 2]

# For each panel: list of (color, label) per junction
signal_states = [
    # t=0: all signals normal (red) except none preempted yet
    [("red",""), ("red",""), ("red",""), ("red",""), ("red","")],
    # t=30: j0 green PREEMPTED, j1 yellow PREPARE, j2-4 red
    [("green","PREEMPTED"), ("yellow","PREPARE"), ("red",""), ("red",""), ("red","")],
    # t=60: j0-1 restored, j2 green PREEMPTED, j3 yellow PREPARE, j4 red
    [("restore","RESTORED"), ("restore","RESTORED"), ("green","PREEMPTED"),
     ("yellow","PREPARE"), ("red","")],
]
color_map = {
    "green":   GREEN_COL,
    "yellow":  YELLOW_COL,
    "red":     RED_COL,
    "restore": RESTORE_COL,
}

fig2, ax2 = plt.subplots(figsize=(11, 4.5), facecolor=BG)
ax2.set_facecolor(BG)
ax2.set_xlim(0, 1)
ax2.set_ylim(0, 1)
ax2.axis("off")

fig2.suptitle("SETRS — Signal Preemption Corridor Timeline",
              color=WHITE, fontsize=13, fontweight="bold", y=0.98)

for pi, (cy, lbl, states, amb_idx) in enumerate(
        zip(panel_ys, labels, signal_states, amb_pos)):

    # Panel background
    rect = mpatches.FancyBboxPatch((0.02, cy - panel_h/2 + 0.01),
                                    0.96, panel_h - 0.02,
                                    boxstyle="round,pad=0.01",
                                    facecolor=PANEL, edgecolor=GRAY,
                                    linewidth=0.8, zorder=0)
    ax2.add_patch(rect)

    # Panel label
    ax2.text(0.04, cy, lbl, color=WHITE, fontsize=9, va="center",
             fontweight="bold")

    # Road line
    ax2.plot([0.14, 0.97], [cy, cy], color=GRAY, linewidth=2, zorder=1)

    # Junctions
    for ji, (jxi, (stype, slbl)) in enumerate(zip(jx, states)):
        col = color_map[stype]
        # Signal post
        ax2.plot([jxi, jxi], [cy, cy + 0.055], color=GRAY, linewidth=1.5, zorder=2)
        # Signal head
        circle = plt.Circle((jxi, cy + 0.07), 0.022,
                             color=col, zorder=3)
        ax2.add_patch(circle)
        # Label under
        if slbl:
            ax2.text(jxi, cy - 0.06, slbl,
                     color=col, fontsize=7, ha="center", fontweight="bold")
        # J number
        ax2.text(jxi, cy + 0.12, f"J{ji+1}",
                 color=GRAY, fontsize=7.5, ha="center")

    # Ambulance marker (red triangle + text — no emoji font needed)
    ax2.plot(jx[amb_idx] - 0.06, cy, marker="^", color=AMB_COL,
             markersize=14, zorder=4)
    ax2.text(jx[amb_idx] - 0.06, cy - 0.05, "AMB",
             color=AMB_COL, fontsize=7, ha="center", fontweight="bold")

# Legend row
for col, txt in [(GREEN_COL, "PREEMPTED (Green)"),
                  (YELLOW_COL, "PREPARE (Yellow)"),
                  (RED_COL, "Normal"),
                  (RESTORE_COL, "RESTORED")]:
    pass   # handled inline above

handles = [
    mpatches.Patch(color=GREEN_COL,   label="PREEMPTED"),
    mpatches.Patch(color=YELLOW_COL,  label="PREPARE"),
    mpatches.Patch(color=RED_COL,     label="Normal"),
    mpatches.Patch(color=RESTORE_COL, label="RESTORED"),
    mlines.Line2D([], [], marker="^", color=AMB_COL, markersize=9,
                  label="AMB = Ambulance position", linestyle="none"),
]
ax2.legend(handles=handles, loc="lower center", ncol=5,
           facecolor=PANEL, edgecolor=GRAY, labelcolor=WHITE,
           fontsize=8.5, framealpha=0.9,
           bbox_to_anchor=(0.5, -0.02))

p2 = OUT / "chart_timeline.png"
fig2.savefig(p2, dpi=150, bbox_inches="tight", facecolor=BG)
plt.close(fig2)
print(f"Saved: {p2}")
