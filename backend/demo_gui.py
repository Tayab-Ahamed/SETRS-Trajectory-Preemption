"""
demo_gui.py — SETRS Live Demo Launcher
======================================
Runs the smart (adaptive) controller with SUMO GUI so you can WATCH
signals preempt in real time.

Usage:
    python demo_gui.py [vehicles] [mode]

    vehicles : background vehicle count  (default: 60)
    mode     : adaptive | aggressive     (default: adaptive)

Examples:
    python demo_gui.py            # 60 vehicles, adaptive
    python demo_gui.py 120        # 120 vehicles (heavy congestion)
    python demo_gui.py 120 aggressive
"""
import sys, os, json, pathlib

# ── SUMO setup ────────────────────────────────────────────────────────────────
if "SUMO_HOME" not in os.environ:
    try:
        import sumo as _s
        os.environ["SUMO_HOME"] = os.path.dirname(_s.__file__)
    except ImportError:
        pass
_tools = os.path.join(os.environ.get("SUMO_HOME", ""), "tools")
if _tools not in sys.path:
    sys.path.insert(0, _tools)

BASE     = pathlib.Path(__file__).parent.parent / "sumo"
RESULTS  = pathlib.Path(__file__).parent.parent / "results"
RESULTS.mkdir(exist_ok=True)

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from run_experiment import write_files, load_route
from traci_controller import TraCIController

# ── Args ──────────────────────────────────────────────────────────────────────
n_vehicles  = int(sys.argv[1])  if len(sys.argv) > 1 else 60
system_mode = sys.argv[2]       if len(sys.argv) > 2 else "adaptive"
corridor    = sys.argv[3]       if len(sys.argv) > 3 else "C1"

cache_map = {
    "C1": BASE / "route_cache.json",
    "C2": BASE / "route_cache_c2.json",
}
cache = cache_map.get(corridor.upper(), cache_map["C1"])

print("=" * 60)
print("  SETRS — LIVE DEMO")
print(f"  Corridor : {corridor.upper()}  ({cache.name})")
print(f"  Vehicles : {n_vehicles}")
print(f"  Mode     : {system_mode}")
print("=" * 60)
print()
print("  TIPS FOR THE DEMO:")
print("  • Slow the slider to 1–5% speed to see signals clearly")
print("  • Zoom into any red ambulance vehicle")
print("  • Watch upcoming junctions turn YELLOW then GREEN")
print("  • After ambulance passes, signal RESTORES to normal")
print()
print("  Starting SUMO GUI …")
print()

# ── Prepare files ─────────────────────────────────────────────────────────────
edge_ids = load_route(cache)
write_files(edge_ids, n_vehicles)

# ── Launch GUI ────────────────────────────────────────────────────────────────
import subprocess
subprocess.run(["taskkill", "/F", "/IM", "sumo-gui.exe"], capture_output=True)

ctrl = TraCIController(gui=True)
ctrl.start()

try:
    metrics = ctrl.run_loop(mode="smart", system_mode=system_mode)
finally:
    ctrl.close()

# ── Print quick summary ───────────────────────────────────────────────────────
print()
print("=" * 60)
print("  DEMO RUN COMPLETE")
print(f"  Travel time : {metrics.travel_time_sec} s")
print(f"  Avg speed   : {metrics.avg_speed_mps:.2f} m/s")
print(f"  Stops       : {metrics.stops}")
print("=" * 60)
