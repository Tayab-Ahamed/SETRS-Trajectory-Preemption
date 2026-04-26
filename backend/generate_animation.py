import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.animation as animation
import pathlib

OUT = pathlib.Path(__file__).parent.parent / "results"
OUT.mkdir(exist_ok=True)

# ── Colors ───────────────────────────────────────────────────────────────────
BG          = "#0f0f1a"
GREEN_COL   = "#00ff88"
YELLOW_COL  = "#ffaa00"
RED_COL     = "#ff4455"
RESTORE_COL = "#44445a"
AMB_COL     = "#ff2244"
GRAY        = "#555577"
WHITE       = "#e0e0e0"

# ── Setup Figure ─────────────────────────────────────────────────────────────
fig, ax = plt.subplots(figsize=(10, 3), facecolor=BG)
ax.set_facecolor(BG)
ax.set_xlim(0, 70)
ax.set_ylim(-1, 1.2)
ax.axis("off")

# Title
ax.text(35, 1.05, "SETRS Live Preemption Window (Conceptual)", 
        color=WHITE, fontsize=14, fontweight="bold", ha="center")

# Road line
ax.plot([0, 70], [0, 0], color=GRAY, linewidth=3, zorder=1)

# Junctions
junctions = [15, 25, 35, 45, 55]
signals = []
labels = []
for i, jx in enumerate(junctions):
    # Signal post
    ax.plot([jx, jx], [0, 0.4], color=GRAY, linewidth=2, zorder=2)
    # Signal head
    circle = plt.Circle((jx, 0.5), 1.2, color=RED_COL, zorder=3)
    ax.add_patch(circle)
    signals.append(circle)
    
    # Label above
    ax.text(jx, 0.8, f"J{i+1}", color=GRAY, fontsize=10, ha="center")
    
    # State text below
    lbl = ax.text(jx, -0.6, "Normal", color=RED_COL, fontsize=8, ha="center", fontweight="bold")
    labels.append(lbl)

# Ambulance Marker
amb_marker, = ax.plot([], [], marker="^", color=AMB_COL, markersize=18, zorder=4, linestyle="None")
amb_text = ax.text(0, -0.3, "AMB", color=AMB_COL, fontsize=9, ha="center", fontweight="bold")
time_text = ax.text(2, 0.8, "Time: 0.0 s", color=WHITE, fontsize=11, fontweight="bold")

def init():
    amb_marker.set_data([], [])
    amb_text.set_position((0, -0.3))
    time_text.set_text("Time: 0.0 s")
    for sig, lbl in zip(signals, labels):
        sig.set_color(RED_COL)
        lbl.set_text("Normal")
        lbl.set_color(RED_COL)
    return [amb_marker, amb_text, time_text] + signals + labels

def animate(frame):
    t = frame * 0.5         # 0.5 sec per frame
    amb_x = t * 1.6 - 5     # ambulance moves left to right
    
    # We only pass sequence as x and y to set_data to avoid the ValueError
    amb_marker.set_data([amb_x], [0])
    amb_text.set_position((amb_x, -0.3))
    time_text.set_text(f"Time: {t:.1f} s")
    
    for i, jx in enumerate(junctions):
        dist = jx - amb_x
        
        # Logic: 
        # dist > 18: Normal (Red)
        # 8 < dist <= 18: PREPARE (Yellow)
        # -2 < dist <= 8: PREEMPT (Green)
        # dist <= -2: RESTORED (Gray)
        
        if dist < -2:
            signals[i].set_color(RESTORE_COL)
            labels[i].set_text("RESTORED")
            labels[i].set_color(RESTORE_COL)
        elif dist < 8:
            signals[i].set_color(GREEN_COL)
            labels[i].set_text("PREEMPT")
            labels[i].set_color(GREEN_COL)
        elif dist < 18:
            signals[i].set_color(YELLOW_COL)
            labels[i].set_text("PREPARE")
            labels[i].set_color(YELLOW_COL)
        else:
            signals[i].set_color(RED_COL)
            labels[i].set_text("Normal")
            labels[i].set_color(RED_COL)
            
    return [amb_marker, amb_text, time_text] + signals + labels

# 90 frames = 45 seconds simulated time
ani = animation.FuncAnimation(fig, animate, frames=90, init_func=init, blit=True)

out_file = OUT / "preemption_demo.gif"
ani.save(out_file, writer="pillow", fps=15)
print(f"Saved animation to {out_file}")
