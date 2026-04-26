"""
simulation.py — Ambulance movement, signal state machine, alert logic, comparison engine
"""
import time
import math
from typing import Callable
from utils import haversine_distance, cumulative_distances
from route_data import (
    ROUTE_POINTS,
    AMBULANCE_SPEED_MPS,
    DRIVER_ALERT_DISTANCE_M,
    POLICE_ALERT_ETA_SEC,
    BASELINE_DELAY_PER_JUNCTION_SEC,
)


def interpolate_position(cum_dists: list[float], distance_m: float) -> dict:
    """
    Given how far the ambulance has travelled (distance_m),
    interpolate its exact lat/lng between route waypoints.
    """
    total = cum_dists[-1]
    distance_m = min(distance_m, total)  # clamp at end

    for i in range(len(cum_dists) - 1):
        if cum_dists[i] <= distance_m <= cum_dists[i + 1]:
            seg_len = cum_dists[i + 1] - cum_dists[i]
            if seg_len == 0:
                t = 0.0
            else:
                t = (distance_m - cum_dists[i]) / seg_len

            p1 = ROUTE_POINTS[i]
            p2 = ROUTE_POINTS[i + 1]
            lat = p1["lat"] + t * (p2["lat"] - p1["lat"])
            lng = p1["lng"] + t * (p2["lng"] - p1["lng"])
            return {"lat": round(lat, 6), "lng": round(lng, 6)}

    # At or past end
    last = ROUTE_POINTS[-1]
    return {"lat": last["lat"], "lng": last["lng"]}


def compute_signal_states(junctions: list[dict], elapsed_sec: float) -> list[dict]:
    """
    Compute RED/GREEN state for each junction based on elapsed time since sim start.
    """
    updated = []
    for j in dict_list_copy(junctions):
        if j["green_start"] <= elapsed_sec <= j["green_end"]:
            j["state"] = "GREEN"
        else:
            j["state"] = "RED"
        updated.append(j)
    return updated


def compute_alerts(
    amb_lat: float, amb_lng: float,
    junctions: list[dict],
    elapsed_sec: float,
    fired_alerts: set,
) -> list[dict]:
    """
    Returns new alerts to fire:
    - Driver alert: junction within DRIVER_ALERT_DISTANCE_M
    - Police alert: ETA to junction < POLICE_ALERT_ETA_SEC
    """
    alerts = []
    for j in junctions:
        dist = haversine_distance(amb_lat, amb_lng, j["lat"], j["lng"])
        remaining_eta = max(0.0, j["eta_sec"] - elapsed_sec)

        driver_key = f"driver_{j['id']}"
        police_key = f"police_{j['id']}"

        if dist < DRIVER_ALERT_DISTANCE_M and driver_key not in fired_alerts:
            fired_alerts.add(driver_key)
            alerts.append({
                "type": "driver",
                "junction": j["name"],
                "message": f"🚑 Ambulance approaching {j['name']}! Clear the way!",
                "distance_m": round(dist, 1),
            })

        if remaining_eta < POLICE_ALERT_ETA_SEC and police_key not in fired_alerts:
            fired_alerts.add(police_key)
            alerts.append({
                "type": "police",
                "junction": j["name"],
                "message": f"🚓 Ambulance arriving at {j['name']} in {int(remaining_eta)}s. Please assist!",
                "eta_sec": round(remaining_eta, 1),
            })

    return alerts


def dict_list_copy(lst: list[dict]) -> list[dict]:
    return [dict(d) for d in lst]


# ─────────────────────────────────────────────────────────────
# PHASE 3 — Comparison Engine
# ─────────────────────────────────────────────────────────────

def run_comparison(junctions: list[dict], total_distance_m: float) -> dict:
    """
    Compute travel time for:
    - Mode A (Baseline): no signal coordination, fixed delay per junction
    - Mode B (Smart): signal coordination, no junction delays

    Returns a comparison dict.
    """
    free_flow_sec = total_distance_m / AMBULANCE_SPEED_MPS

    # Baseline: add delay at each junction
    num_junctions = len(junctions)
    baseline_delay = num_junctions * BASELINE_DELAY_PER_JUNCTION_SEC
    baseline_time_sec = free_flow_sec + baseline_delay

    # Smart: only buffer time (ambulance still slows slightly at junction entry/exit)
    smart_buffer = num_junctions * 3  # 3 sec buffer per junction for approach
    smart_time_sec = free_flow_sec + smart_buffer

    time_saved_sec = baseline_time_sec - smart_time_sec
    improvement_pct = (time_saved_sec / baseline_time_sec) * 100 if baseline_time_sec > 0 else 0

    return {
        "baseline_time_sec": round(baseline_time_sec, 1),
        "smart_time_sec": round(smart_time_sec, 1),
        "time_saved_sec": round(time_saved_sec, 1),
        "improvement_pct": round(improvement_pct, 1),
        "num_junctions": num_junctions,
        "free_flow_sec": round(free_flow_sec, 1),
    }
