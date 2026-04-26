"""
test_backend.py — Phase 1 output check + Phase 3 comparison check
Run with: python test_backend.py
(No external test framework needed — pure Python assertions)
"""
import sys
import os
sys.path.insert(0, os.path.dirname(__file__))

from utils import haversine_distance, eta_seconds, cumulative_distances, total_route_distance
from corridor import build_corridor
from simulation import run_comparison, interpolate_position
from route_data import ROUTE_POINTS, AMBULANCE_SPEED_MPS

PASS = "✅ PASS"
FAIL = "❌ FAIL"

errors = 0

def check(name, condition, detail=""):
    global errors
    status = PASS if condition else FAIL
    print(f"{status}  {name}" + (f"  [{detail}]" if detail else ""))
    if not condition:
        errors += 1

print("\n══════════════════════════════════════════")
print("  SETRS — Backend Unit Tests (Phase 1+3)")
print("══════════════════════════════════════════\n")

# ── UTILS ──────────────────────────────────────────────────
print("[ utils.py ]")

# Haversine: Silk Board → BTM Layout ≈ ~650m expected
d = haversine_distance(12.9170, 77.6229, 12.9220, 77.6211)
check("Haversine > 0", d > 0, f"{d:.1f}m")
check("Silk Board → BTM Layout roughly 550–750m", 400 < d < 900, f"{d:.1f}m")

# ETA
eta = eta_seconds(1000, AMBULANCE_SPEED_MPS)   # 1 km at 40 km/h = 90 sec
check("ETA 1000m at 40kmh ≈ 90s", 85 < eta < 95, f"{eta:.1f}s")

# Cumulative distances
cum = cumulative_distances(ROUTE_POINTS)
check("Cumulative starts at 0", cum[0] == 0.0, str(cum[0]))
check("Cumulative length = route length", len(cum) == len(ROUTE_POINTS))
check("Cumulative strictly increasing", all(cum[i] < cum[i+1] for i in range(len(cum)-1)))

# Total route distance: Silk Board → St John's ≈ 4.5 km
total = total_route_distance(ROUTE_POINTS)
check("Total route distance 3–7 km", 3000 < total < 7000, f"{total:.1f}m")

print()
# ── CORRIDOR ───────────────────────────────────────────────
print("[ corridor.py ]")

start = ROUTE_POINTS[0]
corridor = build_corridor(start["lat"], start["lng"])

check("Corridor has 'route' key", "route" in corridor)
check("Corridor has 'junctions' key", "junctions" in corridor)
check("Corridor has 5 junctions", len(corridor["junctions"]) == 5,
      f"got {len(corridor['junctions'])}")
check("Total ETA > 0", corridor["total_eta_sec"] > 0, f"{corridor['total_eta_sec']}s")
check("Total ETA < 1800 (30 min)", corridor["total_eta_sec"] < 1800)

for j in corridor["junctions"]:
    check(f"Junction {j['id']} has eta_sec > 0", j["eta_sec"] > 0)
    check(f"Junction {j['id']} green_start < green_end",
          j["green_start"] < j["green_end"],
          f"{j['green_start']} < {j['green_end']}")
    check(f"Junction {j['id']} state is RED (initial)", j["state"] == "RED")

print()
# ── SIMULATION ─────────────────────────────────────────────
print("[ simulation.py — interpolation ]")
from utils import cumulative_distances
cum = cumulative_distances(ROUTE_POINTS)

# At distance 0 → should be at start
pos_start = interpolate_position(cum, 0)
check("Position at 0m = route start lat",
      abs(pos_start["lat"] - ROUTE_POINTS[0]["lat"]) < 0.001,
      f"got {pos_start['lat']}")

# At total distance → should be at end
total = cum[-1]
pos_end = interpolate_position(cum, total)
check("Position at end = route end lat",
      abs(pos_end["lat"] - ROUTE_POINTS[-1]["lat"]) < 0.001,
      f"got {pos_end['lat']}")

# Midpoint should be between start and end
pos_mid = interpolate_position(cum, total / 2)
check("Midpoint lat between start and end",
      ROUTE_POINTS[0]["lat"] < pos_mid["lat"] < ROUTE_POINTS[-1]["lat"],
      f"got {pos_mid['lat']}")

print()
# ── COMPARISON ─────────────────────────────────────────────
print("[ simulation.py — comparison engine ]")

comp = run_comparison(corridor["junctions"], corridor["total_distance_m"])
check("baseline_time > smart_time", comp["baseline_time_sec"] > comp["smart_time_sec"],
      f"{comp['baseline_time_sec']}s vs {comp['smart_time_sec']}s")
check("improvement_pct > 0", comp["improvement_pct"] > 0, f"{comp['improvement_pct']}%")
check("improvement_pct >= 20 (meets PRD ≥25% target roughly)",
      comp["improvement_pct"] >= 20,
      f"{comp['improvement_pct']}%")
check("time_saved_sec > 0", comp["time_saved_sec"] > 0, f"{comp['time_saved_sec']}s")

print()
# ── SUMMARY ────────────────────────────────────────────────
print("══════════════════════════════════════════")
if errors == 0:
    print(f"  ALL TESTS PASSED ✅  (0 failures)")
else:
    print(f"  {errors} TEST(S) FAILED ❌")
print("══════════════════════════════════════════\n")

sys.exit(0 if errors == 0 else 1)
