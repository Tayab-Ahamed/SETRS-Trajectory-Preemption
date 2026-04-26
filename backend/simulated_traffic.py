from dataclasses import asdict, dataclass

from corridor_engine import (
    compute_progress,
    interpolate_route_position,
    is_inside_corridor,
    offset_point,
)


@dataclass
class SimulatedVehicle:
    id: str
    kind: str
    speed_mps: float
    heading_deg: float
    lat: float
    lng: float
    progress_ratio: float
    inside_corridor: bool
    ahead_of_ambulance: bool
    direction_ok: bool
    qualifies_for_alert: bool
    distance_to_route_m: float
    distance_ahead_m: float
    eta_to_ambulance_sec: float | None


def _angle_delta(left: float, right: float) -> float:
    delta = abs((left - right + 180.0) % 360.0 - 180.0)
    return round(delta, 1)


def _vehicle_seed() -> list[dict]:
    return [
        {"id": "V1", "kind": "same_lane", "base_progress": 0.58, "speed_mps": 11.0, "lateral_offset_m": 6.0, "heading_bias": 0.0},
        {"id": "V2", "kind": "same_lane", "base_progress": 0.66, "speed_mps": 10.2, "lateral_offset_m": -4.0, "heading_bias": 4.0},
        {"id": "V3", "kind": "same_lane", "base_progress": 0.74, "speed_mps": 9.8, "lateral_offset_m": 9.0, "heading_bias": -3.0},
        {"id": "V4", "kind": "same_lane", "base_progress": 0.47, "speed_mps": 8.6, "lateral_offset_m": -8.0, "heading_bias": 8.0},
        {"id": "V5", "kind": "same_lane", "base_progress": 0.32, "speed_mps": 8.4, "lateral_offset_m": 7.0, "heading_bias": -5.0},
        {"id": "V6", "kind": "same_lane", "base_progress": 0.83, "speed_mps": 10.5, "lateral_offset_m": 3.0, "heading_bias": 2.0},
        {"id": "V7", "kind": "opposite", "base_progress": 0.63, "speed_mps": 9.5, "lateral_offset_m": 4.0, "heading_bias": 180.0},
        {"id": "V8", "kind": "opposite", "base_progress": 0.41, "speed_mps": 8.8, "lateral_offset_m": -5.0, "heading_bias": 176.0},
        {"id": "V9", "kind": "opposite", "base_progress": 0.77, "speed_mps": 9.1, "lateral_offset_m": -7.0, "heading_bias": 184.0},
        {"id": "V10", "kind": "crossing", "base_progress": 0.54, "speed_mps": 7.0, "lateral_offset_m": 92.0, "heading_bias": 92.0},
        {"id": "V11", "kind": "crossing", "base_progress": 0.69, "speed_mps": 6.5, "lateral_offset_m": -86.0, "heading_bias": 88.0},
        {"id": "V12", "kind": "crossing", "base_progress": 0.28, "speed_mps": 6.2, "lateral_offset_m": 104.0, "heading_bias": -94.0},
    ]


def generate_simulated_vehicles(
    segments: list[dict],
    ambulance_progress: float,
    tick: int,
    corridor_buffer_m: float,
) -> dict:
    ambulance_state = interpolate_route_position(ambulance_progress, segments)
    vehicles: list[SimulatedVehicle] = []
    direction_threshold = 35.0

    for index, seed in enumerate(_vehicle_seed()):
        oscillation = (((tick + index * 3) % 12) - 6) / 300.0
        if seed["kind"] == "opposite":
            progress = max(0.02, min(0.98, seed["base_progress"] - oscillation))
        else:
            progress = max(0.02, min(0.98, seed["base_progress"] + oscillation))

        route_state = interpolate_route_position(progress, segments)
        heading = (route_state["bearing_deg"] + seed["heading_bias"]) % 360.0
        point = offset_point(route_state["point"], route_state["bearing_deg"], seed["lateral_offset_m"])
        projection = compute_progress(point, segments)
        inside_corridor = is_inside_corridor(point, segments, corridor_buffer_m)
        ahead_of_ambulance = projection["distance_along_route_m"] > ambulance_state["distance_along_route_m"]
        distance_ahead_m = max(0.0, projection["distance_along_route_m"] - ambulance_state["distance_along_route_m"])
        direction_ok = _angle_delta(heading, projection["bearing_deg"]) <= direction_threshold
        qualifies = inside_corridor and ahead_of_ambulance and direction_ok
        eta_to_ambulance_sec = (distance_ahead_m / max(seed["speed_mps"], 0.1)) if ahead_of_ambulance else None

        vehicles.append(SimulatedVehicle(
            id=seed["id"],
            kind=seed["kind"],
            speed_mps=seed["speed_mps"],
            heading_deg=round(heading, 1),
            lat=point[1],
            lng=point[0],
            progress_ratio=projection["progress_ratio"],
            inside_corridor=inside_corridor,
            ahead_of_ambulance=ahead_of_ambulance,
            direction_ok=direction_ok,
            qualifies_for_alert=qualifies,
            distance_to_route_m=projection["distance_to_route_m"],
            distance_ahead_m=round(distance_ahead_m, 1),
            eta_to_ambulance_sec=round(eta_to_ambulance_sec, 1) if eta_to_ambulance_sec is not None else None,
        ))

    return {
        "ambulance": ambulance_state,
        "tick": tick,
        "vehicles": [asdict(vehicle) for vehicle in vehicles],
        "summary": {
            "total": len(vehicles),
            "inside_corridor": sum(vehicle.inside_corridor for vehicle in vehicles),
            "ahead": sum(vehicle.ahead_of_ambulance for vehicle in vehicles),
            "direction_match": sum(vehicle.direction_ok for vehicle in vehicles),
            "alert_candidates": sum(vehicle.qualifies_for_alert for vehicle in vehicles),
        },
    }
