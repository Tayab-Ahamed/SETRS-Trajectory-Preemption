"""
main.py — FastAPI entry point
SETRS: Smart Emergency Traffic Response System
Routes:
  POST /route        → returns route + ETA
  POST /corridor     → returns corridor plan with junction green windows
  POST /start        → starts simulation loop (async background task)
  POST /stop         → stops simulation
  GET  /comparison   → returns Baseline vs Smart time comparison
  WS   /ws/live      → real-time ambulance position, signals, alerts
"""

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, BackgroundTasks, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import asyncio
import time

from corridor import build_corridor
from simulation import (
    interpolate_position,
    compute_signal_states,
    compute_alerts,
    run_comparison,
    dict_list_copy,
)
from ws import manager
from utils import cumulative_distances
from route_data import ROUTE_POINTS, AMBULANCE_SPEED_MPS
from mapbox_directions import fetch_route, MapboxDirectionsError
from corridor_engine import compute_progress, interpolate_route_position, build_segments, is_inside_corridor
from simulated_traffic import generate_simulated_vehicles

app = FastAPI(title="SETRS API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Global simulation state ──────────────────────────────────
sim_state = {
    "running": False,
    "mode": "smart",        # "smart" | "baseline"
    "corridor": None,       # built corridor dict
    "elapsed": 0.0,
    "position": None,
    "fired_alerts": set(),
    "alerts_log": [],
}
traffic_alert_state: dict[str, dict[str, dict]] = {}
ALERT_COOLDOWN_TICKS = 45
APP_EMERGENCY_SCENARIOS = [
    {"incident_id": "NAG1", "origin": "13.0589,77.6194"},
    {"incident_id": "C1", "origin": "12.9170,77.6229"},
    {"incident_id": "C2", "origin": "12.9224,77.6107"},
    {"incident_id": "C3", "origin": "12.9369,77.6127"},
    {"incident_id": "C4", "origin": "12.9304,77.5832"},
    {"incident_id": "C5", "origin": "12.9217,77.6179"},
    {"incident_id": "C6", "origin": "12.9288,77.5826"},
    {"incident_id": "C7", "origin": "12.9491,77.5848"},
    {"incident_id": "C8", "origin": "12.9341,77.6262"},
]
APP_ACTIVE_DURATION_SEC = 90
APP_CLEARED_DURATION_SEC = 15
APP_FORCED_SCENARIO_ID = "NAG1"
APP_FORCED_BUFFER_M = 240.0


def _active_emergency_phase(progress_ratio: float) -> str:
    if progress_ratio < 0.08:
        return "DISPATCHED"
    if progress_ratio < 0.82:
        return "EN_ROUTE"
    return "APPROACHING"


def _active_emergency_snapshot() -> dict:
    cycle_duration = APP_ACTIVE_DURATION_SEC + APP_CLEARED_DURATION_SEC
    now = time.time()
    cycle_index = int(now // cycle_duration)
    elapsed_in_cycle = now % cycle_duration
    scenario = APP_EMERGENCY_SCENARIOS[cycle_index % len(APP_EMERGENCY_SCENARIOS)]
    forced_mode = False
    if APP_FORCED_SCENARIO_ID:
        scenario = next(
            (
                item
                for item in APP_EMERGENCY_SCENARIOS
                if item["incident_id"] == APP_FORCED_SCENARIO_ID
            ),
            scenario,
        )
        forced_mode = True
    route = fetch_route(
        origin=scenario["origin"],
        destination="auto",
        buffer_m=APP_FORCED_BUFFER_M if forced_mode else 70.0,
        railway_blocked=False,
    )
    segments = build_segments(route["geometry"])
    assigned_hospital = route["hospital_allocation"]["assigned"]

    if not forced_mode and elapsed_in_cycle >= APP_ACTIVE_DURATION_SEC:
        return {
            "status": "CLEARED",
            "active": False,
            "incident_id": scenario["incident_id"],
            "phase": "COMPLETED",
            "corridor_polygon": route["corridor_polygon"],
            "ambulance_position": {
                "lat": route["destination"]["lat"],
                "lng": route["destination"]["lng"],
            },
            "route_geometry": route["geometry"],
            "route_progress": 1.0,
            "eta_sec": 0,
            "assigned_hospital": {
                "name": assigned_hospital["name"],
                "lat": assigned_hospital["lat"],
                "lng": assigned_hospital["lng"],
            },
        }

    if forced_mode:
        route_progress = 0.18
        remaining_eta_sec = max(0, int(route["duration_s"] * (1 - route_progress)))
    else:
        route_progress = round(min(0.985, elapsed_in_cycle / APP_ACTIVE_DURATION_SEC), 4)
        remaining_eta_sec = max(0, int(route["duration_s"] * (1 - route_progress)))
    ambulance_state = interpolate_route_position(route_progress, segments)

    return {
        "status": "ACTIVE",
        "active": True,
        "incident_id": scenario["incident_id"],
        "phase": _active_emergency_phase(route_progress),
        "corridor_polygon": route["corridor_polygon"],
        "ambulance_position": {
            "lat": ambulance_state["point"][1],
            "lng": ambulance_state["point"][0],
        },
        "route_geometry": route["geometry"],
        "route_progress": route_progress,
        "eta_sec": remaining_eta_sec,
        "assigned_hospital": {
            "name": assigned_hospital["name"],
            "lat": assigned_hospital["lat"],
            "lng": assigned_hospital["lng"],
        },
    }


# ── Request models ───────────────────────────────────────────
class StartRequest(BaseModel):
    mode: str = "smart"   # "smart" | "baseline"


# ── Endpoints ────────────────────────────────────────────────

@app.get("/")
def root():
    return {"status": "SETRS running", "version": "1.0.0"}


@app.get("/route")
def get_route(
    origin: str | None = Query(default=None, description="lat,lng"),
    destination: str | None = Query(default=None, description="lat,lng"),
    buffer_m: float = Query(default=70.0, ge=20.0, le=150.0),
    railway_blocked: bool = Query(default=False),
):
    """Return either the legacy demo route or a live Mapbox route."""
    if origin and destination:
        try:
            return fetch_route(
                origin=origin,
                destination=destination,
                buffer_m=buffer_m,
                railway_blocked=railway_blocked,
            )
        except MapboxDirectionsError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    """Return the hardcoded Bengaluru route."""
    from utils import total_route_distance, eta_seconds
    dist = total_route_distance(ROUTE_POINTS)
    eta = eta_seconds(dist, AMBULANCE_SPEED_MPS)
    return {
        "route": ROUTE_POINTS,
        "total_distance_m": round(dist, 1),
        "total_eta_sec": round(eta, 1),
        "from": ROUTE_POINTS[0]["name"],
        "to": ROUTE_POINTS[-1]["name"],
    }


@app.get("/active-emergency")
def get_active_emergency():
    try:
        return _active_emergency_snapshot()
    except MapboxDirectionsError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/route/progress")
def get_route_progress(
    origin: str = Query(..., description="lat,lng"),
    destination: str = Query(..., description="lat,lng"),
    point: str = Query(..., description="lat,lng"),
    ambulance_progress: float = Query(default=0.0, ge=0.0, le=1.0),
    buffer_m: float = Query(default=70.0, ge=20.0, le=150.0),
    railway_blocked: bool = Query(default=False),
):
    try:
        route = fetch_route(
            origin=origin,
            destination=destination,
            buffer_m=buffer_m,
            railway_blocked=railway_blocked,
        )
        click_lat, click_lng = [float(part.strip()) for part in point.split(",", 1)]
        click_point = [click_lng, click_lat]
        segments = build_segments(route["geometry"])
        point_progress = compute_progress(click_point, segments)
        ambulance_state = interpolate_route_position(ambulance_progress, segments)
    except (MapboxDirectionsError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {
        "point": {"lat": round(click_lat, 6), "lng": round(click_lng, 6)},
        "ambulance": ambulance_state,
        "projection": point_progress,
        "inside_corridor": is_inside_corridor(click_point, segments, buffer_m),
        "ahead_of_ambulance": point_progress["distance_along_route_m"] > ambulance_state["distance_along_route_m"],
        "buffer_m": round(buffer_m, 1),
    }


@app.get("/route/traffic")
def get_route_traffic(
    origin: str = Query(..., description="lat,lng"),
    destination: str = Query(..., description="lat,lng"),
    ambulance_progress: float = Query(default=0.38, ge=0.0, le=1.0),
    tick: int = Query(default=0, ge=0),
    buffer_m: float = Query(default=70.0, ge=20.0, le=150.0),
    railway_blocked: bool = Query(default=False),
):
    try:
        route = fetch_route(
            origin=origin,
            destination=destination,
            buffer_m=buffer_m,
            railway_blocked=railway_blocked,
        )
        segments = build_segments(route["geometry"])
        traffic = generate_simulated_vehicles(
            segments=segments,
            ambulance_progress=ambulance_progress,
            tick=tick,
            corridor_buffer_m=buffer_m,
        )
    except (MapboxDirectionsError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    route_key = f"{origin}->{destination}:{buffer_m}"
    route_state = traffic_alert_state.setdefault(route_key, {})
    current_ids = {vehicle["id"] for vehicle in traffic["vehicles"]}
    for vehicle_id in list(route_state):
        if vehicle_id not in current_ids:
            route_state.pop(vehicle_id, None)

    events = []
    for vehicle in traffic["vehicles"]:
        vehicle_state = route_state.setdefault(vehicle["id"], {
            "last_alert_tick": -ALERT_COOLDOWN_TICKS,
            "alert_active": False,
        })

        vehicle["last_alert_tick"] = vehicle_state["last_alert_tick"]
        vehicle["alert_active"] = vehicle_state["alert_active"]
        cooldown_elapsed = tick - vehicle_state["last_alert_tick"] >= ALERT_COOLDOWN_TICKS

        if vehicle["qualifies_for_alert"] and cooldown_elapsed:
            vehicle_state["last_alert_tick"] = tick
            vehicle_state["alert_active"] = True
            vehicle["last_alert_tick"] = tick
            vehicle["alert_active"] = True
            events.append({
                "vehicle_id": vehicle["id"],
                "event": "AMBULANCE_APPROACHING",
                "distance_m": vehicle["distance_ahead_m"],
                "eta_sec": vehicle["eta_to_ambulance_sec"],
                "tick": tick,
                "message": f"{vehicle['id']} ambulance approaching, keep left",
            })
        elif not vehicle["qualifies_for_alert"]:
            vehicle_state["alert_active"] = False
            vehicle["alert_active"] = False

    return {
        "buffer_m": round(buffer_m, 1),
        "route_length_m": route["total_length_m"],
        "cooldown_ticks": ALERT_COOLDOWN_TICKS,
        **traffic,
        "events": events,
    }


@app.get("/corridor")
def get_corridor():
    """Build corridor plan from Silk Board start position."""
    start = ROUTE_POINTS[0]
    corridor = build_corridor(start["lat"], start["lng"])
    return corridor


@app.get("/comparison")
def get_comparison():
    """Return Baseline vs Smart time comparison."""
    start = ROUTE_POINTS[0]
    corridor = build_corridor(start["lat"], start["lng"])
    result = run_comparison(corridor["junctions"], corridor["total_distance_m"])
    result["route"] = f"{ROUTE_POINTS[0]['name']} → {ROUTE_POINTS[-1]['name']}"
    return result


@app.post("/start")
async def start_simulation(req: StartRequest, background_tasks: BackgroundTasks):
    """Start the ambulance simulation in background."""
    if sim_state["running"]:
        return {"status": "already_running", "mode": sim_state["mode"]}

    # Build corridor fresh
    start = ROUTE_POINTS[0]
    corridor = build_corridor(start["lat"], start["lng"])

    sim_state["running"] = True
    sim_state["mode"] = req.mode
    sim_state["corridor"] = corridor
    sim_state["elapsed"] = 0.0
    sim_state["position"] = {"lat": start["lat"], "lng": start["lng"]}
    sim_state["fired_alerts"] = set()
    sim_state["alerts_log"] = []

    background_tasks.add_task(run_simulation_loop)
    return {"status": "started", "mode": req.mode, "corridor": corridor}


@app.post("/stop")
def stop_simulation():
    sim_state["running"] = False
    return {"status": "stopped"}


@app.get("/status")
def get_status():
    return {
        "running": sim_state["running"],
        "mode": sim_state["mode"],
        "elapsed_sec": round(sim_state["elapsed"], 1),
        "position": sim_state["position"],
    }


# ── WebSocket ────────────────────────────────────────────────

@app.websocket("/ws/live")
async def websocket_endpoint(websocket: WebSocket):
    await manager.connect(websocket)
    try:
        while True:
            # Non-blocking: wait briefly for a client message, then yield
            try:
                await asyncio.wait_for(websocket.receive_text(), timeout=2.0)
            except asyncio.TimeoutError:
                pass  # No message from client — that's fine, keep connection alive
    except WebSocketDisconnect:
        manager.disconnect(websocket)
    except Exception:
        manager.disconnect(websocket)


# ── Simulation loop (background task) ───────────────────────

async def run_simulation_loop():
    """
    Tick every 1 second:
    1. Advance ambulance position
    2. Update signal states
    3. Check and fire alerts
    4. Broadcast to all WS clients
    """
    corridor = sim_state["corridor"]
    cum_dists = cumulative_distances(ROUTE_POINTS)
    total_dist = cum_dists[-1]

    # In baseline mode add extra delay per junction (simulated as slower speed effect)
    from route_data import BASELINE_DELAY_PER_JUNCTION_SEC
    junctions = dict_list_copy(corridor["junctions"])

    tick_interval = 1.0   # seconds per tick
    speed = AMBULANCE_SPEED_MPS

    # Baseline mode: ambulance moves slower (effectively)
    if sim_state["mode"] == "baseline":
        # We reduce effective speed to simulate junction delays
        total_eta_baseline = corridor["total_eta_sec"] + len(junctions) * BASELINE_DELAY_PER_JUNCTION_SEC
        speed = total_dist / total_eta_baseline if total_eta_baseline > 0 else speed

    distance_covered = 0.0

    while sim_state["running"]:
        await asyncio.sleep(tick_interval)

        sim_state["elapsed"] += tick_interval
        elapsed = sim_state["elapsed"]
        distance_covered += speed * tick_interval

        # Clamp to end of route
        if distance_covered >= total_dist:
            distance_covered = total_dist
            sim_state["running"] = False

        # Position
        position = interpolate_position(cum_dists, distance_covered)
        sim_state["position"] = position

        # Signal states (only meaningful in smart mode)
        if sim_state["mode"] == "smart":
            updated_junctions = compute_signal_states(junctions, elapsed)
        else:
            # Baseline: all signals stay RED
            updated_junctions = [dict(j, state="RED") for j in junctions]

        # Alerts
        new_alerts = compute_alerts(
            position["lat"], position["lng"],
            updated_junctions,
            elapsed,
            sim_state["fired_alerts"],
        )
        sim_state["alerts_log"].extend(new_alerts)

        # Console proof (Phase 2 requirement)
        print(
            f"[t={elapsed:.0f}s] pos=({position['lat']:.5f},{position['lng']:.5f}) "
            f"dist={distance_covered:.0f}m "
            f"mode={sim_state['mode']} "
            f"alerts={len(new_alerts)}"
        )
        for a in new_alerts:
            print(f"  [ALERT] {a['message']}".encode('ascii', errors='replace').decode('ascii'))

        # Broadcast
        payload = {
            "type": "update",
            "elapsed_sec": round(elapsed, 1),
            "mode": sim_state["mode"],
            "position": position,
            "junctions": updated_junctions,
            "new_alerts": new_alerts,
            "distance_covered_m": round(distance_covered, 1),
            "total_distance_m": round(total_dist, 1),
            "done": not sim_state["running"],
        }
        await manager.broadcast(payload)

    # Final broadcast
    await manager.broadcast({"type": "done", "elapsed_sec": round(sim_state["elapsed"], 1)})
    print(f"[DONE] Simulation complete. Total time: {sim_state['elapsed']:.1f}s")
