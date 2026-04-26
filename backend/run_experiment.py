"""
run_experiment.py — SETRS Multi-Scenario Experiment
=====================================================
Three controlled traffic scenarios:
  Low    →  20 veh  (near free-flow, minimal expected improvement)
  Medium →  60 veh  (moderate congestion, target: 10-20% improvement)
  High   → 120 veh  (heavy congestion, target: 15-25% improvement)

For each scenario: Baseline (no override) vs Smart (SETRS preemption)
Ambulance speed: 50 km/h (13.9 m/s) — urban realistic, forces signal interaction
"""

import os, sys, csv, json, subprocess
from pathlib import Path
from dataclasses import dataclass

# ── SUMO env ──────────────────────────────────────────────────────────────────
if "SUMO_HOME" not in os.environ:
    import sumo as _s
    os.environ["SUMO_HOME"] = os.path.dirname(_s.__file__)
_tools = os.path.join(os.environ["SUMO_HOME"], "tools")
if _tools not in sys.path:
    sys.path.insert(0, _tools)

import sumolib
from traci_controller import TraCIController, RunMetrics

# ── Paths ─────────────────────────────────────────────────────────────────────
BASE    = Path(__file__).parent.parent / "sumo"
OUT_DIR = Path(__file__).parent.parent / "results"
OUT_DIR.mkdir(exist_ok=True)

# ── Corridor registry ─────────────────────────────────────────────────────────
# C1: original validated corridor  (Silk Board -> St John's,  6.3 km, 15 TLS)
# C2: second distinct corridor     (Silk Board -> HSR -> Koramangala, 3.47 km, 9 TLS)
CORRIDORS = [
    {
        "key":   "C1",
        "label": "Silk Board -> St Johns (6.3 km, 15 TLS)",
        "cache": BASE / "route_cache.json",
    },
    {
        "key":   "C2",
        "label": "Silk Board -> HSR -> Koramangala (3.47 km, 9 TLS)",
        "cache": BASE / "route_cache_c2.json",
    },
]

STEP_LENGTH = 1.0

# ── Scenarios ─────────────────────────────────────────────────────────────────
SCENARIOS = [
    {"name": "low",    "vehicles": 20},
    {"name": "medium", "vehicles": 60},
    {"name": "high",   "vehicles": 120},
]


# ══════════════════════════════════════════════════════════════════════════════
# Route loader (cache-based — both corridors pre-computed by scan_corridors.py)
# ══════════════════════════════════════════════════════════════════════════════
def load_route(cache_path: Path) -> list:
    """Load pre-computed edge list from a route cache JSON file."""
    if not cache_path.exists():
        raise FileNotFoundError(
            f"Route cache not found: {cache_path}\n"
            "Run scan_corridors.py first to generate it."
        )
    data  = json.loads(cache_path.read_text())
    edges = data["edges"]
    dist  = data.get("dist_m") or (data.get("dist_km", 0) * 1000)
    tls   = data.get("tls_count", "?")
    print(f"[Route] {len(edges)} edges  {dist/1000:.2f} km  {tls} TLS  ({cache_path.name})")
    return edges


# ══════════════════════════════════════════════════════════════════════════════
# Write simulation files for a given vehicle count
# ══════════════════════════════════════════════════════════════════════════════
def write_files(edge_ids: list, n_vehicles: int):
    route_str = " ".join(edge_ids)
    routes_file = BASE / "experiment.rou.xml"
    cfg_file    = BASE / "experiment.sumocfg"

    # Generous sim_end: heavy traffic can make ambulance take 3x longer
    sim_end = max(2000, 300 + n_vehicles * 3 + 800)

    lines = ["<routes>"]

    # Ambulance: 50 km/h urban realistic, NOT 80 km/h highway
    # NOTE: vClass=passenger (not emergency) — some OSM edges block emergency
    # class. Priority + speed difference is what matters for the experiment.
    lines.append(
        '  <vType id="ambulance" accel="2.0" decel="4.5" sigma="0.1" '
        'length="5.5" maxSpeed="13.9" color="1,0,0" guiShape="emergency" '
        'priority="10"/>'
    )
    # Background cars: realistic urban speed (40 km/h)
    lines.append(
        '  <vType id="car" accel="1.0" decel="4.5" sigma="0.5" '
        'length="4.5" maxSpeed="11.1" color="0.6,0.6,0.6"/>'
    )

    lines.append(f'  <route id="amb_route" edges="{route_str}"/>')

    # Collect all vehicles, then sort by departure time (SUMO requires sorted order)
    interval = max(1, 300 // n_vehicles)
    vehicles = []
    for i in range(n_vehicles):
        depart = i * interval
        vehicles.append((depart, f'  <vehicle id="car_{i}" type="car" route="amb_route" depart="{depart}" departSpeed="random"/>'))


    # Ambulance departs at t=90: after 6 cars have departed, queues are forming
    amb_depart = 90
    vehicles.append((amb_depart, '  <vehicle id="ambulance_0" type="ambulance" route="amb_route" depart="90" departSpeed="max"/>'))
    vehicles.sort(key=lambda v: v[0])
    for _, vxml in vehicles:
        lines.append(vxml)

    lines.append("</routes>")
    routes_file.write_text("\n".join(lines), newline="\n")


    cfg_file.write_text(f"""<configuration>
  <input>
    <net-file value="network.net.xml"/>
    <route-files value="experiment.rou.xml"/>
  </input>
  <time>
    <begin value="0"/>
    <end value="{sim_end}"/>
    <step-length value="{STEP_LENGTH}"/>
  </time>
</configuration>""", newline="\n")


    return routes_file, cfg_file


# ══════════════════════════════════════════════════════════════════════════════
# Run one scenario
# ══════════════════════════════════════════════════════════════════════════════
def run_scenario(
    mode: str,
    label: str,
    system_mode: str = "adaptive",
    corridor_key: str = "C1",
) -> RunMetrics:
    tag = f"{mode.upper()}" if mode == "baseline" else f"{mode.upper()}({system_mode})"
    print(f"\n  [{corridor_key} / {label.upper()} / {tag}]")
    subprocess.run(["taskkill", "/F", "/IM", "sumo.exe"], capture_output=True)
    ctrl = TraCIController(gui=False)
    ctrl.start()
    try:
        metrics = ctrl.run_loop(mode=mode, system_mode=system_mode)
    finally:
        ctrl.close()

    # Per-corridor, per-scenario CSV
    suffix   = f"{mode}_{system_mode}" if mode == "smart" else mode
    csv_path = OUT_DIR / f"{corridor_key}_{label}_{suffix}.csv"
    with open(csv_path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["time_s", "speed_mps", "waiting_s", "stop_event"])
        for s in metrics.series:
            writer.writerow([s.t, s.speed, s.waiting_time, int(s.stop_event)])

    return metrics


# ══════════════════════════════════════════════════════════════════════════════
# Print full comparison matrix
# ══════════════════════════════════════════════════════════════════════════════
def print_matrix(all_results: list, corridor_label: str = "", corridor_key: str = "C1"):
    """
    all_results: list of {"label", "vehicles", "baseline", "smart",
                          "smart_aggressive" (optional)} dicts
    """
    title = f"SETRS RESULTS — {corridor_label}"
    print(f"\n{'='*80}")
    print(f"  {title}")
    print(f"{'='*80}")

    # ── Adaptive mode table ────────────────────────────────────────────────────
    print("\n  [ADAPTIVE MODE — realistic per-step switching]")
    print(f"  {'Scenario':<10} {'Vehicles':>9} "
          f"{'Base TT(s)':>11} {'Smart TT(s)':>12} {'TT Saved':>9} {'TT Imp%':>8} "
          f"{'Base Stops':>11} {'Smart Stops':>12} {'Stop Imp%':>10}")
    print(f"  {'-'*78}")

    all_json = []
    for r in all_results:
        b   = r["baseline"]
        s   = r["smart"]
        lbl = r["label"]
        n   = r["vehicles"]

        tt_saved = (b.travel_time_sec or 0) - (s.travel_time_sec or 0)
        tt_imp   = (tt_saved / b.travel_time_sec * 100) if b.travel_time_sec else 0
        st_imp   = ((b.stops - s.stops) / b.stops * 100) if b.stops else 0

        print(
            f"  {lbl:<10} {n:>9} "
            f"{str(b.travel_time_sec):>11} {str(s.travel_time_sec):>12} "
            f"{tt_saved:>+9.0f}s {tt_imp:>7.1f}% "
            f"{b.stops:>11} {s.stops:>12} {st_imp:>9.0f}%"
        )
        entry = {
            "scenario": lbl, "vehicles": n,
            "baseline": {
                "travel_time_sec": b.travel_time_sec,
                "avg_speed_mps":   b.avg_speed_mps,
                "waiting_sec":     b.total_waiting_sec,
                "stops":           b.stops,
            },
            "smart_adaptive": {
                "travel_time_sec": s.travel_time_sec,
                "avg_speed_mps":   s.avg_speed_mps,
                "waiting_sec":     s.total_waiting_sec,
                "stops":           s.stops,
                "improvement_pct": round(tt_imp, 1),
            },
        }

        # ── Aggressive results (HIGH only) ─────────────────────────────────────
        if "smart_aggressive" in r:
            sa = r["smart_aggressive"]
            tt_saved_a = (b.travel_time_sec or 0) - (sa.travel_time_sec or 0)
            tt_imp_a   = (tt_saved_a / b.travel_time_sec * 100) if b.travel_time_sec else 0
            entry["smart_aggressive"] = {
                "travel_time_sec": sa.travel_time_sec,
                "avg_speed_mps":   sa.avg_speed_mps,
                "waiting_sec":     sa.total_waiting_sec,
                "stops":           sa.stops,
                "improvement_pct": round(tt_imp_a, 1),
            }

        all_json.append(entry)

    # ── Aggressive comparison block (if any) ───────────────────────────────────
    high_aggressive = [r for r in all_results if "smart_aggressive" in r]
    if high_aggressive:
        print("\n  [AGGRESSIVE MODE — fixed 30s prepare, 8-junction corridor]")
        print(f"  {'Scenario':<10} {'Vehicles':>9} "
              f"{'Base TT(s)':>11} {'Aggr TT(s)':>11} {'TT Saved':>9} {'TT Imp%':>8} "
              f"{'Base Stops':>11} {'Aggr Stops':>11} {'Stop Imp%':>10}")
        print(f"  {'-'*78}")
        for r in high_aggressive:
            b   = r["baseline"]
            sa  = r["smart_aggressive"]
            lbl = r["label"]
            n   = r["vehicles"]
            tt_saved = (b.travel_time_sec or 0) - (sa.travel_time_sec or 0)
            tt_imp   = (tt_saved / b.travel_time_sec * 100) if b.travel_time_sec else 0
            st_imp   = ((b.stops - sa.stops) / b.stops * 100) if b.stops else 0
            print(
                f"  {lbl:<10} {n:>9} "
                f"{str(b.travel_time_sec):>11} {str(sa.travel_time_sec):>11} "
                f"{tt_saved:>+9.0f}s {tt_imp:>7.1f}% "
                f"{b.stops:>11} {sa.stops:>11} {st_imp:>9.0f}%"
            )

    print(f"\n{'='*80}")
    print("\n  DUAL-STRATEGY SUMMARY (presentation table):")
    print(f"  {'Mode':<14} {'Low':>8} {'Medium':>9} {'High':>9}")
    print(f"  {'-'*44}")

    # Build improvement lookup
    imp = {r["label"]: {} for r in all_results}
    for r in all_results:
        b = r["baseline"]
        s = r["smart"]
        tt_saved = (b.travel_time_sec or 0) - (s.travel_time_sec or 0)
        imp[r["label"]]["adaptive"] = (tt_saved / b.travel_time_sec * 100) if b.travel_time_sec else 0
        if "smart_aggressive" in r:
            sa = r["smart_aggressive"]
            tt_saved_a = (b.travel_time_sec or 0) - (sa.travel_time_sec or 0)
            imp[r["label"]]["aggressive"] = (tt_saved_a / b.travel_time_sec * 100) if b.travel_time_sec else 0

    low_a  = imp.get("low",    {}).get("adaptive", 0)
    med_a  = imp.get("medium", {}).get("adaptive", 0)
    high_a = imp.get("high",   {}).get("adaptive", 0)
    high_g = imp.get("high",   {}).get("aggressive", None)

    print(f"  {'Adaptive':<14} {low_a:>7.1f}% {med_a:>8.1f}% {high_a:>8.1f}%")
    if high_g is not None:
        print(f"  {'Aggressive':<14} {'—':>7}  {'—':>8}  {high_g:>8.1f}%")

    print(f"  {'-'*44}")
    print("  Use adaptive for realistic LOW/MEDIUM evaluation.")
    print("  Use aggressive for HIGH gridlock / demo / extreme congestion.")

    # Save per-corridor JSON (prevents overwrite on second pass)
    out_path = OUT_DIR / f"results_{corridor_key}.json"
    out_path.write_text(json.dumps(all_json, indent=2))
    print(f"\n  [JSON] {out_path}")
    return all_json


# ══════════════════════════════════════════════════════════════════════════════
# Main
# ══════════════════════════════════════════════════════════════════════════════
if __name__ == "__main__":
    subprocess.run(["taskkill", "/F", "/IM", "sumo.exe"], capture_output=True)

    combined_json = []   # accumulates results across both corridors

    for corridor in CORRIDORS:
        c_key   = corridor["key"]
        c_label = corridor["label"]
        c_cache = corridor["cache"]

        print(f"\n{'#'*70}")
        print(f"  CORRIDOR: {c_label}")
        print(f"{'#'*70}")

        edge_ids    = load_route(c_cache)
        all_results = []

        for sc in SCENARIOS:
            label = sc["name"]
            n_veh = sc["vehicles"]

            print(f"\n{'='*60}")
            print(f"  SCENARIO: {label.upper()} ({n_veh} vehicles)")
            print(f"{'='*60}")

            write_files(edge_ids, n_veh)

            baseline = run_scenario("baseline", label, corridor_key=c_key)
            smart    = run_scenario("smart",    label,
                                    system_mode="adaptive", corridor_key=c_key)

            entry = {
                "corridor": c_key,
                "label":    label,
                "vehicles": n_veh,
                "baseline": baseline,
                "smart":    smart,
            }

            # HIGH: also run aggressive to demonstrate gridlock-escape capability
            if label == "high":
                print("\n  [Running aggressive mode for HIGH gridlock comparison]")
                smart_agg = run_scenario("smart", label,
                                         system_mode="aggressive", corridor_key=c_key)
                entry["smart_aggressive"] = smart_agg

            all_results.append(entry)

        result_json = print_matrix(all_results,
                                   corridor_label=c_label,
                                   corridor_key=c_key)
        combined_json.extend(result_json)

    # Write merged results from both corridors
    merged_path = OUT_DIR / "all_results.json"
    merged_path.write_text(json.dumps(combined_json, indent=2))
    print(f"\n[Done] All results -> {merged_path}")
