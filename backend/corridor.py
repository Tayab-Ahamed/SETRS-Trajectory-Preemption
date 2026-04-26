"""
corridor.py — Corridor builder: ETA per junction + green signal windows
"""
from utils import haversine_distance, eta_seconds, cumulative_distances
from route_data import (
    ROUTE_POINTS,
    JUNCTIONS,
    AMBULANCE_SPEED_MPS,
    GREEN_BUFFER_SEC,
    GREEN_CLEARANCE_SEC,
)


def build_corridor(start_lat: float, start_lng: float) -> dict:
    """
    Given ambulance start position, compute:
    - distance from start to each junction
    - ETA (seconds from now) to each junction
    - green_start and green_end for each signal

    Returns a dict with route info + junction corridor plan.
    """
    # Cumulative distances from route start
    cum_dists = cumulative_distances(ROUTE_POINTS)
    total_distance_m = cum_dists[-1]
    total_eta_sec = eta_seconds(total_distance_m, AMBULANCE_SPEED_MPS)

    junction_plan = []
    for junction in JUNCTIONS:
        ridx = junction["route_index"]
        # Distance from route start to this junction (use nearest route point)
        dist_to_junction_m = cum_dists[ridx]

        # Distance from ambulance start → route start → junction
        dist_start_to_route = haversine_distance(
            start_lat, start_lng,
            ROUTE_POINTS[0]["lat"], ROUTE_POINTS[0]["lng"]
        )
        dist_total_m = dist_start_to_route + dist_to_junction_m

        eta_sec = eta_seconds(dist_total_m, AMBULANCE_SPEED_MPS)
        green_start = max(0.0, eta_sec - GREEN_BUFFER_SEC)
        green_end = eta_sec + GREEN_CLEARANCE_SEC

        junction_plan.append({
            "id": junction["id"],
            "name": junction["name"],
            "lat": junction["lat"],
            "lng": junction["lng"],
            "distance_m": round(dist_total_m, 1),
            "eta_sec": round(eta_sec, 1),
            "green_start": round(green_start, 1),
            "green_end": round(green_end, 1),
            "state": "RED",   # initial state
        })

    return {
        "route": ROUTE_POINTS,
        "total_distance_m": round(total_distance_m, 1),
        "total_eta_sec": round(total_eta_sec, 1),
        "junctions": junction_plan,
    }
