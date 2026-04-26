import json
import os
import urllib.error
import urllib.parse
import urllib.request

from corridor_engine import (
    build_corridor_polygon,
    build_segments,
    compute_total_length,
    interpolate_route_position,
)
from signal_catalog import signals_along_route
from hospital_catalog import build_hospital_allocation
from utils import haversine_distance
from route_data import AMBULANCE_SPEED_MPS


MAPBOX_BASE_URL = "https://api.mapbox.com/directions/v5/mapbox/driving-traffic"
AUTO_DESTINATIONS = {"auto", "assigned", "hospital"}


class MapboxDirectionsError(RuntimeError):
    pass


def _fallback_geometry(
    o_lat: float,
    o_lng: float,
    d_lat: float,
    d_lng: float,
    railway_blocked: bool,
) -> list[list[float]]:
    """Create a deterministic road-like route when live routing is unavailable."""
    offsets = [0.0, -0.0028, -0.0046, -0.0035, 0.0018, 0.0036, 0.0024, 0.0]
    if railway_blocked:
        offsets = [0.0, 0.0032, 0.0058, 0.0064, 0.0042, 0.0018, -0.0008, 0.0]

    geometry = []
    for ratio, offset in zip([0.0, 0.12, 0.27, 0.42, 0.58, 0.72, 0.86, 1.0], offsets):
        lng = o_lng + (d_lng - o_lng) * ratio + offset
        lat = o_lat + (d_lat - o_lat) * ratio
        geometry.append([round(lng, 6), round(lat, 6)])

    return geometry


def parse_lat_lng(value: str) -> tuple[float, float]:
    try:
        lat_text, lng_text = [part.strip() for part in value.split(",", 1)]
        return float(lat_text), float(lng_text)
    except (ValueError, AttributeError) as exc:
        raise MapboxDirectionsError("Coordinates must be in 'lat,lng' format.") from exc


def resolve_destination(origin_lat: float, origin_lng: float, destination: str) -> tuple[float, float]:
    if destination.strip().lower() not in AUTO_DESTINATIONS:
        return parse_lat_lng(destination)

    allocation = build_hospital_allocation(
        patient_lat=origin_lat,
        patient_lng=origin_lng,
        destination_lat=origin_lat,
        destination_lng=origin_lng,
        average_speed_mps=AMBULANCE_SPEED_MPS,
    )
    assigned = allocation["assigned"]
    return assigned["lat"], assigned["lng"]


def _step_junctions(route: dict) -> list[dict]:
    junctions = []
    eta_accum = 0.0

    for leg in route.get("legs", []):
        for index, step in enumerate(leg.get("steps", []), start=1):
            eta_accum += float(step.get("duration", 0.0))
            maneuver = step.get("maneuver", {})
            location = maneuver.get("location") or []
            if len(location) != 2:
                continue

            instruction = maneuver.get("instruction") or step.get("name") or f"Step {index}"
            junctions.append({
                "id": f"J{len(junctions) + 1}",
                "label": instruction,
                "type": maneuver.get("type", "continue"),
                "modifier": maneuver.get("modifier"),
                "distance_m": round(float(step.get("distance", 0.0)), 1),
                "eta_sec": round(eta_accum, 1),
                "lat": round(float(location[1]), 6),
                "lng": round(float(location[0]), 6),
            })

    return junctions


def _build_fallback_route(
    o_lat: float,
    o_lng: float,
    d_lat: float,
    d_lng: float,
    buffer_m: float,
    reason: str,
    railway_blocked: bool,
) -> dict:
    geometry = _fallback_geometry(o_lat, o_lng, d_lat, d_lng, railway_blocked)
    segments = build_segments(geometry)
    total_length = compute_total_length(segments)
    duration_s = round(total_length / max(AMBULANCE_SPEED_MPS, 0.1), 1)
    junctions = signals_along_route(geometry=geometry, duration_s=duration_s, buffer_m=max(buffer_m, 90.0))

    if not junctions:
        checkpoints = [0.3, 0.6, 0.85]
        for index, ratio in enumerate(checkpoints, start=1):
            position = interpolate_route_position(ratio, segments)
            lng, lat = position["point"]
            junctions.append({
                "id": f"F{index}",
                "infra_id": None,
                "label": f"Signal checkpoint {index}",
                "type": "fallback",
                "modifier": None,
                "distance_m": round(total_length * ratio, 1),
                "eta_sec": round(duration_s * ratio, 1),
                "lat": round(lat, 6),
                "lng": round(lng, 6),
            })

    hospital_allocation = build_hospital_allocation(
        patient_lat=o_lat,
        patient_lng=o_lng,
        destination_lat=d_lat,
        destination_lng=d_lng,
        average_speed_mps=AMBULANCE_SPEED_MPS,
    )

    return {
        "provider": "fallback",
        "profile": "local-road-replay",
        "live_routing": False,
        "degradation_reason": reason,
        "origin": {"lat": round(o_lat, 6), "lng": round(o_lng, 6)},
        "destination": {"lat": round(d_lat, 6), "lng": round(d_lng, 6)},
        "distance_m": round(total_length or haversine_distance(o_lat, o_lng, d_lat, d_lng), 1),
        "duration_s": duration_s,
        "buffer_m": round(buffer_m, 1),
        "railway_constraint": {
            "blocked": railway_blocked,
            "status": "unavailable",
            "blocked_point": None,
            "detail": "Railway reroute unavailable in fallback mode.",
        },
        "geometry": geometry,
        "segments": [
            {
                "index": segment["index"],
                "start": segment["start"],
                "end": segment["end"],
                "length_m": segment["length_m"],
                "bearing_deg": segment["bearing_deg"],
                "cumulative_start_m": segment["cumulative_start_m"],
                "cumulative_end_m": segment["cumulative_end_m"],
            }
            for segment in segments
        ],
        "total_length_m": total_length,
        "corridor_polygon": build_corridor_polygon(geometry, buffer_m),
        "junctions": junctions,
        "hospital_allocation": hospital_allocation,
        "hospitals": [
            hospital_allocation["assigned"],
            *hospital_allocation["alternatives"],
        ],
        "legs": [],
    }


def _request_mapbox_route(coordinates: str, token: str, exclude: str | None = None) -> dict:
    query = {
        "geometries": "geojson",
        "overview": "full",
        "steps": "true",
        "access_token": token,
    }
    if exclude:
        query["exclude"] = exclude

    params = urllib.parse.urlencode(query)
    url = f"{MAPBOX_BASE_URL}/{coordinates}?{params}"

    try:
        with urllib.request.urlopen(url, timeout=10) as response:
            payload = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise MapboxDirectionsError(f"Mapbox Directions API error {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise MapboxDirectionsError(f"Could not reach Mapbox Directions API: {exc.reason}") from exc

    data = json.loads(payload)
    routes = data.get("routes") or []
    if not routes:
        raise MapboxDirectionsError("No route returned by Mapbox.")

    route = routes[0]
    geometry = route.get("geometry", {}).get("coordinates") or []
    if not geometry:
        raise MapboxDirectionsError("Mapbox route response did not include geometry.")

    return route


def fetch_route(origin: str, destination: str, buffer_m: float = 70.0, railway_blocked: bool = False) -> dict:
    o_lat, o_lng = parse_lat_lng(origin)
    d_lat, d_lng = resolve_destination(o_lat, o_lng, destination)
    token = os.getenv("MAPBOX_TOKEN")
    if not token:
        return _build_fallback_route(
            o_lat=o_lat,
            o_lng=o_lng,
            d_lat=d_lat,
            d_lng=d_lng,
            buffer_m=buffer_m,
            reason="MAPBOX_TOKEN is not configured.",
            railway_blocked=railway_blocked,
        )

    coordinates = f"{o_lng},{o_lat};{d_lng},{d_lat}"
    try:
        route = _request_mapbox_route(coordinates, token)
    except MapboxDirectionsError as exc:
        return _build_fallback_route(
            o_lat=o_lat,
            o_lng=o_lng,
            d_lat=d_lat,
            d_lng=d_lng,
            buffer_m=buffer_m,
            reason=str(exc),
            railway_blocked=railway_blocked,
        )
    coordinates = route.get("geometry", {}).get("coordinates") or []
    railway_constraint = {
        "blocked": railway_blocked,
        "status": "clear",
        "blocked_point": None,
    }

    if railway_blocked and coordinates:
        midpoint = coordinates[len(coordinates) // 2]
        railway_constraint["blocked_point"] = midpoint
        exclude = f"point({midpoint[0]} {midpoint[1]})"
        try:
            rerouted = _request_mapbox_route(coordinates=f"{o_lng},{o_lat};{d_lng},{d_lat}", token=token, exclude=exclude)
            route = rerouted
            coordinates = route.get("geometry", {}).get("coordinates") or coordinates
            railway_constraint["status"] = "rerouted"
        except MapboxDirectionsError as exc:
            railway_constraint["status"] = "fallback_clear"
            railway_constraint["detail"] = str(exc)

    segments = build_segments(coordinates)
    duration_s = round(float(route.get("duration", 0.0)), 1)
    hospital_allocation = build_hospital_allocation(
        patient_lat=o_lat,
        patient_lng=o_lng,
        destination_lat=d_lat,
        destination_lng=d_lng,
        average_speed_mps=AMBULANCE_SPEED_MPS,
    )
    return {
        "provider": "mapbox",
        "profile": "mapbox/driving-traffic",
        "origin": {"lat": round(o_lat, 6), "lng": round(o_lng, 6)},
        "destination": {"lat": round(d_lat, 6), "lng": round(d_lng, 6)},
        "distance_m": round(float(route.get("distance", 0.0)), 1),
        "duration_s": duration_s,
        "buffer_m": round(buffer_m, 1),
        "railway_constraint": railway_constraint,
        "geometry": coordinates,
        "segments": [
            {
                "index": segment["index"],
                "start": segment["start"],
                "end": segment["end"],
                "length_m": segment["length_m"],
                "bearing_deg": segment["bearing_deg"],
                "cumulative_start_m": segment["cumulative_start_m"],
                "cumulative_end_m": segment["cumulative_end_m"],
            }
            for segment in segments
        ],
        "total_length_m": compute_total_length(segments),
        "corridor_polygon": build_corridor_polygon(coordinates, buffer_m),
        "junctions": signals_along_route(
            geometry=coordinates,
            duration_s=duration_s,
            buffer_m=max(buffer_m, 90.0),
        ) or _step_junctions(route),
        "hospital_allocation": hospital_allocation,
        "hospitals": [
            hospital_allocation["assigned"],
            *hospital_allocation["alternatives"],
        ],
        "legs": route.get("legs", []),
    }
