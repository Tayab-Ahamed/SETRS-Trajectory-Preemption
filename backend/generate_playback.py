"""
generate_playback.py
====================
Converts real SUMO simulation data into browser-ready playback.json
using the actual network geometry and route edges.

Run from: setrs/backend/
"""
import xml.etree.ElementTree as ET
import json, pathlib, math, sys

BASE  = pathlib.Path(__file__).parent.parent
SUMO  = BASE / "sumo"
NET   = SUMO / "network.net.xml"
CACHE = SUMO / "route_cache.json"

REACT_DATA = BASE / "dashboard" / "src" / "data"
REACT_DATA.mkdir(parents=True, exist_ok=True)
OUT = REACT_DATA / "playback.json"

print("[1/5] Parsing network …")
tree = ET.parse(NET)
root = tree.getroot()

# ── Coordinate transform ─────────────────────────────────────────────────────
location = root.find("location")
orig_boundary = location.get("origBoundary", "")
conv_boundary = location.get("convBoundary", "")

def xy_to_lnglat(x, y):
    """Linear interpolation using bounding boxes."""
    olng0, olat0, olng1, olat1 = map(float, orig_boundary.split(","))
    cx0,   cy0,   cx1,   cy1   = map(float, conv_boundary.split(","))
    lng = olng0 + (x - cx0) / (cx1 - cx0) * (olng1 - olng0)
    lat = olat0 + (y - cy0) / (cy1 - cy0) * (olat1 - olat0)
    return [round(lng, 7), round(lat, 7)]

# ── Build edge → (shape points, to_junction) map ─────────────────────────────
print("[2/5] Building edge map …")
edge_shapes: dict[str, list] = {}
edge_to_junc: dict[str, str] = {}

for edge in root.findall(".//edge"):
    eid   = edge.get("id", "")
    to_j  = edge.get("to", "")
    if eid.startswith(":"):
        continue
    edge_to_junc[eid] = to_j
    for lane in edge.findall("lane"):
        shape_str = lane.get("shape", "")
        if shape_str:
            pts = []
            for pair in shape_str.split():
                xx, yy = map(float, pair.split(","))
                pts.append(xy_to_lnglat(xx, yy))
            edge_shapes[eid] = pts
            break

# ── Build TLS junction position map ─────────────────────────────────────────
print("[3/5] Building TLS position map …")
tls_pos: dict[str, list] = {}
tls_ids_set: set[str] = set()

for junc in root.findall(".//junction"):
    if junc.get("type", "") == "traffic_light":
        jid = junc.get("id", "")
        x   = float(junc.get("x", 0))
        y   = float(junc.get("y", 0))
        tls_pos[jid] = xy_to_lnglat(x, y)
        tls_ids_set.add(jid)

# ── Load route ────────────────────────────────────────────────────────────────
print("[4/5] Building route and signal sequence …")
with open(CACHE) as f:
    cache = json.load(f)

edge_ids = cache.get("edges", [])

# Build route polyline + collect TLS junctions in route order
route_lnglat: list[list] = []
route_signals: list[dict] = []   # ordered TLS on this route
seen_signals: set[str] = set()

for eid in edge_ids:
    # Add shape points
    if eid in edge_shapes:
        route_lnglat.extend(edge_shapes[eid])
    
    # Check if this edge terminates at a TLS junction
    jid = edge_to_junc.get(eid, "")
    if jid in tls_ids_set and jid not in seen_signals:
        route_signals.append({
            "id": jid[:24],
            "pos": tls_pos[jid],
        })
        seen_signals.add(jid)

# Downsample route to ≤300 points for smooth browser animation
step = max(1, len(route_lnglat) // 300)
route_lnglat = route_lnglat[::step]

print(f"  Route points : {len(route_lnglat)}")
print(f"  TLS signals  : {len(route_signals)}")

if len(route_signals) == 0:
    print("WARNING: No signals matched. Using bounding-box proximity fallback …")
    # Fallback: pick TLS junctions whose position is near any route point
    route_set = set(tuple(p) for p in route_lnglat)
    def near_route(pos, threshold=0.001):
        for rp in route_lnglat:
            if abs(rp[0]-pos[0]) < threshold and abs(rp[1]-pos[1]) < threshold:
                return True
        return False
    for jid, pos in tls_pos.items():
        if near_route(pos) and jid not in seen_signals:
            route_signals.append({"id": jid[:24], "pos": pos})
            seen_signals.add(jid)
            if len(route_signals) >= 15:
                break
    print(f"  Fallback signals: {len(route_signals)}")

# ── Frame generation ──────────────────────────────────────────────────────────
print("[5/5] Generating frames …")
n_route = len(route_lnglat)
n_sig   = len(route_signals)

# Find the route-point index closest to each signal position
def closest_idx(pos):
    best, idx = float("inf"), 0
    for i, rp in enumerate(route_lnglat):
        d = (rp[0]-pos[0])**2 + (rp[1]-pos[1])**2
        if d < best:
            best, idx = d, i
    return idx

sig_route_idx = [closest_idx(s["pos"]) for s in route_signals]

frames = []
for fi in range(n_route):
    sig_states = []
    for si in sig_route_idx:
        dist = si - fi   # route steps ahead of ambulance
        if dist < -3:
            sig_states.append("RESTORED")
        elif dist < 3:
            sig_states.append("PREEMPT")
        elif dist < 15:
            sig_states.append("PREPARE")
        else:
            sig_states.append("NORMAL")
    frames.append({"ambulance": route_lnglat[fi], "signals": sig_states})

playback = {
    "corridor": "C1 — Silk Board → St John's Hospital",
    "length_km": 6.3,
    "tls_count": n_sig,
    "route": route_lnglat,
    "signals": route_signals,
    "frames": frames,
}

with open(OUT, "w") as f:
    json.dump(playback, f)

print(f"\n  Saved {len(frames)} frames, {n_sig} signals → {OUT}")
print("  Next: cd dashboard && npm install && npm run dev")
