import math


EARTH_RADIUS_M = 6371000.0


def _lon_lat_to_xy(lng: float, lat: float, ref_lng: float, ref_lat: float) -> tuple[float, float]:
    ref_lat_rad = math.radians(ref_lat)
    x = math.radians(lng - ref_lng) * EARTH_RADIUS_M * math.cos(ref_lat_rad)
    y = math.radians(lat - ref_lat) * EARTH_RADIUS_M
    return x, y


def _xy_to_lon_lat(x: float, y: float, ref_lng: float, ref_lat: float) -> tuple[float, float]:
    ref_lat_rad = math.radians(ref_lat)
    lat = ref_lat + math.degrees(y / EARTH_RADIUS_M)
    lng = ref_lng + math.degrees(x / (EARTH_RADIUS_M * math.cos(ref_lat_rad)))
    return lng, lat


def offset_point(point: list[float], bearing_deg: float, lateral_offset_m: float) -> list[float]:
    lng, lat = point
    ref_lng, ref_lat = point
    x, y = _lon_lat_to_xy(lng, lat, ref_lng, ref_lat)
    theta = math.radians((bearing_deg + 90.0) % 360.0)
    offset_x = x + math.sin(theta) * lateral_offset_m
    offset_y = y + math.cos(theta) * lateral_offset_m
    next_lng, next_lat = _xy_to_lon_lat(offset_x, offset_y, ref_lng, ref_lat)
    return [round(next_lng, 6), round(next_lat, 6)]


def _average_normal(prev_normal: tuple[float, float], next_normal: tuple[float, float]) -> tuple[float, float]:
    nx = prev_normal[0] + next_normal[0]
    ny = prev_normal[1] + next_normal[1]
    norm = math.hypot(nx, ny)
    if norm < 1e-6:
        return next_normal
    return nx / norm, ny / norm


def build_segments(polyline: list[list[float]]) -> list[dict]:
    if len(polyline) < 2:
        return []

    ref_lng, ref_lat = polyline[0]
    segments = []
    cumulative = 0.0

    for index in range(len(polyline) - 1):
        start_lng, start_lat = polyline[index]
        end_lng, end_lat = polyline[index + 1]
        start_x, start_y = _lon_lat_to_xy(start_lng, start_lat, ref_lng, ref_lat)
        end_x, end_y = _lon_lat_to_xy(end_lng, end_lat, ref_lng, ref_lat)
        dx = end_x - start_x
        dy = end_y - start_y
        length = math.hypot(dx, dy)
        if length < 1e-6:
            continue

        bearing = (math.degrees(math.atan2(dx, dy)) + 360.0) % 360.0
        segments.append({
            "index": len(segments),
            "start": [round(start_lng, 6), round(start_lat, 6)],
            "end": [round(end_lng, 6), round(end_lat, 6)],
            "start_xy": [start_x, start_y],
            "end_xy": [end_x, end_y],
            "length_m": round(length, 1),
            "bearing_deg": round(bearing, 1),
            "cumulative_start_m": round(cumulative, 1),
            "cumulative_end_m": round(cumulative + length, 1),
        })
        cumulative += length

    return segments


def compute_total_length(segments: list[dict]) -> float:
    if not segments:
        return 0.0
    return round(segments[-1]["cumulative_end_m"], 1)


def project_point_to_route(point: list[float], segments: list[dict]) -> dict:
    if not segments:
        raise ValueError("Cannot project onto an empty route.")

    ref_lng, ref_lat = segments[0]["start"]
    point_x, point_y = _lon_lat_to_xy(point[0], point[1], ref_lng, ref_lat)
    best = None

    for segment in segments:
        start_x, start_y = segment["start_xy"]
        end_x, end_y = segment["end_xy"]
        dx = end_x - start_x
        dy = end_y - start_y
        denom = dx * dx + dy * dy
        t = 0.0 if denom == 0 else ((point_x - start_x) * dx + (point_y - start_y) * dy) / denom
        t = max(0.0, min(1.0, t))
        proj_x = start_x + t * dx
        proj_y = start_y + t * dy
        offset = math.hypot(point_x - proj_x, point_y - proj_y)
        along_m = segment["cumulative_start_m"] + t * segment["length_m"]

        if best is None or offset < best["distance_to_route_m"]:
            proj_lng, proj_lat = _xy_to_lon_lat(proj_x, proj_y, ref_lng, ref_lat)
            best = {
                "segment_index": segment["index"],
                "distance_to_route_m": round(offset, 1),
                "distance_along_route_m": round(along_m, 1),
                "segment_fraction": round(t, 4),
                "projected_point": [round(proj_lng, 6), round(proj_lat, 6)],
                "bearing_deg": segment["bearing_deg"],
            }

    return best


def compute_progress(point: list[float], segments: list[dict]) -> dict:
    projection = project_point_to_route(point, segments)
    total_length = compute_total_length(segments)
    progress = 0.0 if total_length <= 0 else projection["distance_along_route_m"] / total_length
    projection["progress_ratio"] = round(progress, 4)
    projection["progress_pct"] = round(progress * 100.0, 1)
    return projection


def interpolate_route_position(progress_ratio: float, segments: list[dict]) -> dict:
    if not segments:
        raise ValueError("Cannot interpolate an empty route.")

    clamped = max(0.0, min(1.0, progress_ratio))
    total_length = compute_total_length(segments)
    target = clamped * total_length
    ref_lng, ref_lat = segments[0]["start"]

    for segment in segments:
        start_m = segment["cumulative_start_m"]
        end_m = segment["cumulative_end_m"]
        if target <= end_m or segment["index"] == len(segments) - 1:
            length = max(segment["length_m"], 1e-6)
            t = max(0.0, min(1.0, (target - start_m) / length))
            start_x, start_y = segment["start_xy"]
            end_x, end_y = segment["end_xy"]
            x = start_x + (end_x - start_x) * t
            y = start_y + (end_y - start_y) * t
            lng, lat = _xy_to_lon_lat(x, y, ref_lng, ref_lat)
            return {
                "progress_ratio": round(clamped, 4),
                "progress_pct": round(clamped * 100.0, 1),
                "point": [round(lng, 6), round(lat, 6)],
                "distance_along_route_m": round(target, 1),
                "segment_index": segment["index"],
                "bearing_deg": segment["bearing_deg"],
            }

    raise ValueError("Could not interpolate route position.")


def build_corridor_polygon(polyline: list[list[float]], buffer_m: float) -> list[list[float]]:
    segments = build_segments(polyline)
    if not segments:
        return []

    ref_lng, ref_lat = polyline[0]
    points_xy = [_lon_lat_to_xy(lng, lat, ref_lng, ref_lat) for lng, lat in polyline]
    normals = []

    for segment in segments:
        start_x, start_y = segment["start_xy"]
        end_x, end_y = segment["end_xy"]
        dx = end_x - start_x
        dy = end_y - start_y
        length = math.hypot(dx, dy)
        normals.append((-dy / length, dx / length))

    left = []
    right = []

    for index, (x, y) in enumerate(points_xy):
        if index == 0:
            nx, ny = normals[0]
        elif index == len(points_xy) - 1:
            nx, ny = normals[-1]
        else:
            nx, ny = _average_normal(normals[index - 1], normals[index])

        left.append((x + nx * buffer_m, y + ny * buffer_m))
        right.append((x - nx * buffer_m, y - ny * buffer_m))

    polygon_xy = left + list(reversed(right))
    polygon = []
    for x, y in polygon_xy:
        lng, lat = _xy_to_lon_lat(x, y, ref_lng, ref_lat)
        polygon.append([round(lng, 6), round(lat, 6)])

    if polygon and polygon[0] != polygon[-1]:
        polygon.append(polygon[0])

    return polygon


def is_inside_corridor(point: list[float], segments: list[dict], buffer_m: float) -> bool:
    projection = project_point_to_route(point, segments)
    return projection["distance_to_route_m"] <= buffer_m
