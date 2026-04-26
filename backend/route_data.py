"""
route_data.py — Hardcoded Bengaluru Route + Junction Dataset
Route: Silk Board Junction → St John's Hospital
"""

# Route: ~8 lat/lng waypoints along the corridor
ROUTE_POINTS = [
    {"lat": 12.9170, "lng": 77.6229, "name": "Silk Board Junction"},
    {"lat": 12.9220, "lng": 77.6211, "name": "BTM Layout 2nd Stage"},
    {"lat": 12.9280, "lng": 77.6195, "name": "Koramangala 4th Block"},
    {"lat": 12.9340, "lng": 77.6180, "name": "Koramangala 6th Block"},
    {"lat": 12.9390, "lng": 77.6166, "name": "Sony World Signal"},
    {"lat": 12.9440, "lng": 77.6153, "name": "Intermediate Ring Road"},
    {"lat": 12.9500, "lng": 77.6140, "name": "Langford Road"},
    {"lat": 12.9542, "lng": 77.6130, "name": "St John's Hospital"},
]

# Junctions with traffic signals along the route
JUNCTIONS = [
    {
        "id": "J1",
        "name": "BTM Layout Signal",
        "lat": 12.9220,
        "lng": 77.6211,
        "route_index": 1,   # which ROUTE_POINT this junction is near
    },
    {
        "id": "J2",
        "name": "Koramangala 4th Block Signal",
        "lat": 12.9280,
        "lng": 77.6195,
        "route_index": 2,
    },
    {
        "id": "J3",
        "name": "Sony World Signal",
        "lat": 12.9390,
        "lng": 77.6166,
        "route_index": 4,
    },
    {
        "id": "J4",
        "name": "Intermediate Ring Road Signal",
        "lat": 12.9440,
        "lng": 77.6153,
        "route_index": 5,
    },
    {
        "id": "J5",
        "name": "Langford Road Signal",
        "lat": 12.9500,
        "lng": 77.6140,
        "route_index": 6,
    },
]

# Simulation constants
AMBULANCE_SPEED_KMPH = 40
AMBULANCE_SPEED_MPS = AMBULANCE_SPEED_KMPH * 1000 / 3600   # ≈ 11.11 m/s

# Alert thresholds
DRIVER_ALERT_DISTANCE_M = 500    # metres
POLICE_ALERT_ETA_SEC = 30        # seconds

# Corridor buffer/clearance (seconds)
GREEN_BUFFER_SEC = 15    # go green this many seconds BEFORE ambulance arrives
GREEN_CLEARANCE_SEC = 10 # stay green this many seconds AFTER ambulance passes

# Baseline mode: delay added per junction (seconds)
BASELINE_DELAY_PER_JUNCTION_SEC = 25
