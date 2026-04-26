"""
scan_corridors.py
Tests multiple candidate start/end pairs and ranks by TLS junction count.
Run from: setrs/backend/
"""
import sys, os, pathlib, json
sys.path.insert(0, os.environ.get("SUMO_HOME", r"C:\Program Files (x86)\Eclipse\Sumo") + "/tools")
import sumolib

NET = pathlib.Path(__file__).parent.parent / "sumo" / "network.net.xml"
print("Loading network…")
net = sumolib.net.readNet(str(NET), withInternal=False)
print("Done.\n")


def nearest_edge(lon, lat, radius=800):
    x, y = net.convertLonLat2XY(lon, lat)
    cands = net.getNeighboringEdges(x, y, r=radius)
    cands = [(e, d) for e, d in cands
             if not e.getID().startswith(":") and e.allows("passenger")]
    if not cands:
        return None
    cands.sort(key=lambda t: t[1])
    return cands[0][0].getID()


def count_tls(route_edges):
    tls = set()
    for e in route_edges:
        for lane in e.getLanes():
            for conn in lane.getOutgoing():
                t = conn.getTLSID()
                if t:
                    tls.add(t)
    return len(tls)


# Candidate pairs (lon, lat) — pick ones far from C1 (Silk Board→St Johns)
# C1 is roughly the EAST side of the network
# These candidates explore the WEST / INNER corridors
candidates = [
    # label, start(lon,lat), end(lon,lat)
    ("Koramangala -> Indiranagar",
     (77.6272, 12.9352), (77.6411, 12.9719)),
    ("Madiwala -> Koramangala",
     (77.6214, 12.9140), (77.6272, 12.9500)),
    ("Silk Board -> Koramangala -> St Johns",
     (77.6228, 12.9171), (77.6411, 12.9719)),
    ("BTM Layout -> Jayanagar",
     (77.6101, 12.9166), (77.5829, 12.9299)),
    ("Jayadeva area -> Jayanagar",
     (77.5980, 12.9050), (77.5829, 12.9299)),
    ("BTM Layout -> Koramangala",
     (77.6101, 12.9166), (77.6272, 12.9352)),
    ("HSR Layout -> Koramangala",
     (77.6374, 12.9116), (77.6272, 12.9500)),
    ("Silk Board -> HSR -> Koramangala",
     (77.6228, 12.9171), (77.6272, 12.9500)),
]

results = []
for label, (s_lon, s_lat), (e_lon, e_lat) in candidates:
    s_id = nearest_edge(s_lon, s_lat)
    e_id = nearest_edge(e_lon, e_lat)
    if not s_id or not e_id:
        print(f"  SKIP  {label}  (no edge found)")
        continue
    try:
        route, cost = net.getShortestPath(net.getEdge(s_id), net.getEdge(e_id))
        if not route:
            print(f"  NONE  {label}")
            continue
        dist = sum(e.getLength() for e in route) / 1000
        tls  = count_tls(route)
        results.append((tls, dist, label, s_id, e_id, [e.getID() for e in route]))
        print(f"  OK    {label:<45}  {dist:.2f} km  {tls} TLS")
    except Exception as ex:
        print(f"  ERR   {label}: {ex}")

print()
print("=" * 70)
print("TOP CORRIDORS BY TLS COUNT:")
results.sort(reverse=True)
for tls, dist, label, s_id, e_id, edges in results[:5]:
    print(f"  {tls:>3} TLS  {dist:.2f} km  {label}")
    print(f"         start={s_id}  end={e_id}")

# Save the best candidate as corridor 2
if results:
    best = results[0]
    tls, dist, label, s_id, e_id, edges = best
    out = {
        "corridor": label,
        "start": s_id,
        "end": e_id,
        "edges": edges,
        "dist_km": round(dist, 2),
        "tls_count": tls
    }
    pth = pathlib.Path(__file__).parent.parent / "sumo" / "route_cache_c2.json"
    pth.write_text(json.dumps(out, indent=2))
    print(f"\nBest corridor saved -> {pth}")
