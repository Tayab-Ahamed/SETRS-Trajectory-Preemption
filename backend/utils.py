"""
utils.py — Haversine distance and ETA calculation
"""
import math


def haversine_distance(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """
    Returns distance in metres between two lat/lng points.
    Uses Haversine formula.
    """
    R = 6_371_000  # Earth radius in metres

    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)

    a = (
        math.sin(dphi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    )
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))

    return R * c  # metres


def eta_seconds(distance_m: float, speed_mps: float) -> float:
    """Returns ETA in seconds given distance (metres) and speed (m/s)."""
    if speed_mps <= 0:
        return float("inf")
    return distance_m / speed_mps


def total_route_distance(route_points: list[dict]) -> float:
    """Sum of haversine distances along all route waypoints (metres)."""
    total = 0.0
    for i in range(len(route_points) - 1):
        p1 = route_points[i]
        p2 = route_points[i + 1]
        total += haversine_distance(p1["lat"], p1["lng"], p2["lat"], p2["lng"])
    return total


def cumulative_distances(route_points: list[dict]) -> list[float]:
    """
    Returns list of cumulative distances from start for each route point (metres).
    First element is always 0.
    """
    dists = [0.0]
    for i in range(len(route_points) - 1):
        p1 = route_points[i]
        p2 = route_points[i + 1]
        seg = haversine_distance(p1["lat"], p1["lng"], p2["lat"], p2["lng"])
        dists.append(dists[-1] + seg)
    return dists
