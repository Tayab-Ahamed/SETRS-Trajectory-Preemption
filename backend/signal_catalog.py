import json
from functools import lru_cache
from pathlib import Path
import xml.etree.ElementTree as ET

from corridor_engine import build_segments, compute_progress


BASE_DIR = Path(__file__).resolve().parent.parent
NETWORK_PATH = BASE_DIR / "sumo" / "network.net.xml"
SIGNAL_CACHE_PATH = BASE_DIR / "backend" / "data" / "signals.json"


def _xy_to_lnglat(x: float, y: float, orig_boundary: str, conv_boundary: str) -> list[float]:
    olng0, olat0, olng1, olat1 = map(float, orig_boundary.split(","))
    cx0, cy0, cx1, cy1 = map(float, conv_boundary.split(","))
    lng = olng0 + (x - cx0) / (cx1 - cx0) * (olng1 - olng0)
    lat = olat0 + (y - cy0) / (cy1 - cy0) * (olat1 - olat0)
    return [round(lng, 7), round(lat, 7)]


@lru_cache(maxsize=1)
def load_signal_positions() -> list[dict]:
    if SIGNAL_CACHE_PATH.exists():
        with SIGNAL_CACHE_PATH.open(encoding="utf-8") as cache_file:
            return json.load(cache_file)

    if not NETWORK_PATH.exists():
        return []

    tree = ET.parse(NETWORK_PATH)
    root = tree.getroot()
    location = root.find("location")
    if location is None:
        return []

    orig_boundary = location.get("origBoundary", "")
    conv_boundary = location.get("convBoundary", "")
    if not orig_boundary or not conv_boundary:
        return []

    signals = []
    for junction in root.findall(".//junction"):
        if junction.get("type") != "traffic_light":
            continue

        signal_id = junction.get("id", "")
        if not signal_id:
            continue

        x = float(junction.get("x", "0"))
        y = float(junction.get("y", "0"))
        lng, lat = _xy_to_lnglat(x, y, orig_boundary, conv_boundary)
        signals.append({
            "infra_id": signal_id,
            "lng": lng,
            "lat": lat,
        })

    return signals


def signals_along_route(
    geometry: list[list[float]],
    duration_s: float,
    buffer_m: float,
    max_signals: int = 12,
) -> list[dict]:
    segments = build_segments(geometry)
    if not segments:
        return []

    candidates = []
    for signal in load_signal_positions():
        progress = compute_progress([signal["lng"], signal["lat"]], segments)
        if progress["distance_to_route_m"] > buffer_m:
            continue

        candidates.append({
            "infra_id": signal["infra_id"],
            "lng": round(signal["lng"], 6),
            "lat": round(signal["lat"], 6),
            "distance_along_route_m": progress["distance_along_route_m"],
            "distance_to_route_m": progress["distance_to_route_m"],
            "bearing_deg": progress["bearing_deg"],
        })

    candidates.sort(key=lambda item: item["distance_along_route_m"])

    deduped = []
    for candidate in candidates:
        if deduped and abs(candidate["distance_along_route_m"] - deduped[-1]["distance_along_route_m"]) < 35:
            continue
        deduped.append(candidate)
        if len(deduped) >= max_signals:
            break

    total_length = max(segments[-1]["cumulative_end_m"], 0.1)
    route_signals = []
    for index, signal in enumerate(deduped, start=1):
        ratio = signal["distance_along_route_m"] / total_length
        route_signals.append({
            "id": f"F{index}",
            "infra_id": signal["infra_id"],
            "label": f"Signal {index}",
            "type": "traffic_signal",
            "modifier": None,
            "distance_m": round(signal["distance_along_route_m"], 1),
            "eta_sec": round(duration_s * ratio, 1),
            "lat": signal["lat"],
            "lng": signal["lng"],
            "distance_to_route_m": signal["distance_to_route_m"],
        })

    return route_signals
