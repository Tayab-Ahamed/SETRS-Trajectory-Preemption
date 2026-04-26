import { useEffect, useMemo, useRef, useState } from "react";
import maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/$/, "");

const DEFAULT_ROUTE = {
  origin: "12.9170,77.6229",
  destination: "12.9542,77.6130",
  railwayBlocked: false,
};

const INCIDENT_PRESETS = [
  {
    id: "C1",
    label: "Silk Board trauma",
    origin: "12.9170,77.6229",
    destination: "auto",
  },
  {
    id: "C2",
    label: "BTM cardiac call",
    origin: "12.9224,77.6107",
    destination: "auto",
  },
  {
    id: "C3",
    label: "Koramangala collision",
    origin: "12.9369,77.6127",
    destination: "auto",
  },
  {
    id: "C4",
    label: "Jayanagar neuro case",
    origin: "12.9304,77.5832",
    destination: "auto",
  },
  {
    id: "C5",
    label: "Madiwala market crash",
    origin: "12.9217,77.6179",
    destination: "auto",
  },
  {
    id: "C6",
    label: "Jayanagar 4th block fall",
    origin: "12.9288,77.5826",
    destination: "auto",
  },
  {
    id: "C7",
    label: "Lalbagh gate incident",
    origin: "12.9491,77.5848",
    destination: "auto",
  },
  {
    id: "C8",
    label: "Koramangala 5th block injury",
    origin: "12.9341,77.6262",
    destination: "auto",
  },
];

const mapStyle = {
  version: 8,
  sources: {
    base: {
      type: "raster",
      tiles: ["https://basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png"],
      tileSize: 256,
      attribution: "&copy; OpenStreetMap contributors &copy; CARTO",
    },
  },
  layers: [
    {
      id: "background",
      type: "background",
      paint: {
        "background-color": "#0c141b",
      },
    },
    {
      id: "base-tiles",
      type: "raster",
      source: "base",
      minzoom: 0,
      maxzoom: 20,
      paint: {
        "raster-saturation": -0.58,
        "raster-contrast": -0.08,
        "raster-brightness-min": 0.16,
        "raster-brightness-max": 0.9,
      },
    },
  ],
};

async function parseApiResponse(response) {
  const raw = await response.text();
  let payload = null;

  if (raw) {
    try {
      payload = JSON.parse(raw);
    } catch {
      payload = null;
    }
  }

  if (!response.ok) {
    const detail =
      payload?.detail ||
      payload?.message ||
      raw.trim() ||
      `Request failed with status ${response.status}`;
    throw new Error(detail);
  }

  if (!payload) {
    throw new Error("Backend returned an empty response.");
  }

  return payload;
}

function buildApiUrl(path, params) {
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  const basePath = API_BASE_URL ? `${API_BASE_URL}${normalizedPath}` : `/api${normalizedPath}`;
  if (!params) {
    return basePath;
  }

  const query = params.toString();
  return query ? `${basePath}?${query}` : basePath;
}

function formatEta(seconds) {
  const total = Math.round(seconds);
  const mins = Math.floor(total / 60);
  const secs = String(total % 60).padStart(2, "0");
  return `${String(mins).padStart(2, "0")}:${secs}`;
}

function formatEtaApprox(seconds) {
  const minutes = Math.max(1, Math.round(seconds / 60));
  return `~${minutes} min`;
}

function formatDistance(meters) {
  if (meters >= 1000) {
    return `${(meters / 1000).toFixed(1)} km`;
  }
  return `${Math.round(meters)} m`;
}

function parseLatLng(value) {
  const [lat, lng] = value.split(",").map((part) => Number(part.trim()));
  return [lng, lat];
}

function routeFeature(routeData) {
  return {
    type: "Feature",
    geometry: {
      type: "LineString",
      coordinates: routeData.geometry,
    },
  };
}

function corridorFeature(routeData) {
  return {
    type: "Feature",
    geometry: {
      type: "Polygon",
      coordinates: [routeData.corridor_polygon],
    },
  };
}

function junctionCollection(junctions) {
  return {
    type: "FeatureCollection",
    features: junctions.map((junction) => ({
      type: "Feature",
      properties: {
        id: junction.id,
        label: junction.label,
        eta: junction.statusLabel ?? junction.id,
        signalState: junction.signalState ?? "WAITING",
        rank: junction.flowRank ?? 3,
      },
      geometry: {
        type: "Point",
        coordinates: [junction.lng, junction.lat],
      },
    })),
  };
}

function allJunctionCollection(junctions) {
  return {
    type: "FeatureCollection",
    features: junctions.map((junction) => ({
      type: "Feature",
      properties: { id: junction.id },
      geometry: {
        type: "Point",
        coordinates: [junction.lng, junction.lat],
      },
    })),
  };
}

function hospitalCollection(routeData) {
  const hospitals = routeData?.hospitals ?? [];
  if (!hospitals.length) {
    return { type: "FeatureCollection", features: [] };
  }

  return {
    type: "FeatureCollection",
    features: hospitals.map((hospital) => ({
      type: "Feature",
      properties: {
        id: hospital.id,
        name: hospital.name,
        role: hospital.role === "assigned" ? "selected" : "candidate",
        eta: hospital.eta_sec,
        beds: hospital.beds_available,
        icu: hospital.icu_available,
      },
      geometry: {
        type: "Point",
        coordinates: [hospital.lng, hospital.lat],
      },
    })),
  };
}

function trafficCollection(vehicles) {
  return {
    type: "FeatureCollection",
    features: vehicles.map((vehicle) => ({
      type: "Feature",
      properties: {
        id: vehicle.id,
        kind: vehicle.kind,
        qualifies: vehicle.qualifies_for_alert ? 1 : 0,
        inside: vehicle.inside_corridor ? 1 : 0,
        direction: vehicle.direction_ok ? 1 : 0,
        clearing: vehicle.qualifies_for_alert ? 1 : vehicle.inside_corridor ? 0.45 : 0,
      },
      geometry: {
        type: "Point",
        coordinates: [vehicle.lng, vehicle.lat],
      },
    })),
  };
}

function pointAlongRoute(routeData, progress) {
  const segments = routeData?.segments ?? [];
  if (!segments.length) {
    return routeData?.geometry?.[0] ?? [0, 0];
  }

  const total = routeData.total_length_m || segments[segments.length - 1]?.cumulative_end_m || 0;
  const target = Math.max(0, Math.min(1, progress)) * total;
  const segment =
    segments.find((item) => target <= item.cumulative_end_m) ?? segments[segments.length - 1];
  const length = Math.max(segment.length_m, 0.0001);
  const ratio = Math.max(0, Math.min(1, (target - segment.cumulative_start_m) / length));
  const [startLng, startLat] = segment.start;
  const [endLng, endLat] = segment.end;

  return [
    startLng + (endLng - startLng) * ratio,
    startLat + (endLat - startLat) * ratio,
  ];
}

export default function App() {
  const mapNodeRef = useRef(null);
  const mapRef = useRef(null);
  const originMarkerRef = useRef(null);
  const destinationMarkerRef = useRef(null);
  const lastFittedRouteRef = useRef("");
  const routeDataRef = useRef(null);
  const ambulanceProgressRef = useRef(0);
  const submittedRouteRef = useRef(DEFAULT_ROUTE);

  const [origin, setOrigin] = useState(DEFAULT_ROUTE.origin);
  const [destination, setDestination] = useState(DEFAULT_ROUTE.destination);
  const [incidentPresetIndex, setIncidentPresetIndex] = useState(0);
  const [railwayBlocked, setRailwayBlocked] = useState(DEFAULT_ROUTE.railwayBlocked);
  const [submittedRoute, setSubmittedRoute] = useState(DEFAULT_ROUTE);
  const [routeData, setRouteData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [mapReady, setMapReady] = useState(false);
  const [ambulanceProgress, setAmbulanceProgress] = useState(0);
  const [runStarted, setRunStarted] = useState(false);
  const [probe, setProbe] = useState(null);
  const [probeLoading, setProbeLoading] = useState(false);
  const [probeError, setProbeError] = useState("");
  const [trafficState, setTrafficState] = useState(null);
  const [trafficError, setTrafficError] = useState("");
  const [notificationLog, setNotificationLog] = useState([]);
  const [liveEvents, setLiveEvents] = useState([]);
  const [pulseTick, setPulseTick] = useState(0);
  const ambulanceMarkerRef = useRef(null);
  const probeMarkerRef = useRef(null);
  const trafficTickRef = useRef(0);
  const eventIdRef = useRef(0);
  const previousSignalStatesRef = useRef(new Map());
  const previousVehiclesClearedRef = useRef(0);
  const previousPhaseRef = useRef("IDLE");
  const eventCooldownRef = useRef(new Map());

  const pushLiveEvent = (message, tone = "neutral", key = message) => {
    const now = Date.now();
    const previousAt = eventCooldownRef.current.get(key) ?? 0;
    if (now - previousAt < 1400) {
      return;
    }
    eventCooldownRef.current.set(key, now);
    const id = eventIdRef.current + 1;
    eventIdRef.current = id;
    setLiveEvents((current) => [{ id, message, tone }, ...current].slice(0, 4));
    window.setTimeout(() => {
      setLiveEvents((current) => current.filter((eventItem) => eventItem.id !== id));
    }, 1800);
  };

  const trackedJunctions = useMemo(() => {
    if (!routeData?.junctions?.length) {
      return [];
    }

    const currentDistance = (routeData.total_length_m ?? 0) * ambulanceProgress;
    const aheadThreshold = runStarted ? currentDistance - 60 : currentDistance + 100;
    const upcoming = routeData.junctions
      .filter((junction) => junction.distance_m >= aheadThreshold)
      .slice(0, 3);

    return upcoming.map((junction, index) => {
      const delta = junction.distance_m - currentDistance;
      let signalState = "UPCOMING";
      let statusLabel = "UPCOMING";

      if (delta <= 70 && delta >= -55) {
        signalState = "GREEN_NOW";
        statusLabel = "GREEN NOW";
      } else if (delta <= 170) {
        signalState = "PREEMPT";
        statusLabel = `PREEMPT ${Math.max(1, Math.round(delta / 10) * 10)}m`;
      } else if (delta <= 420) {
        signalState = "PREPARE";
        statusLabel = `PREPARE ${Math.max(1, Math.round(delta / 10) * 10)}m`;
      }

      return {
        ...junction,
        flowRank: index + 1,
        signalState,
        statusLabel,
      };
    });
  }, [ambulanceProgress, routeData, runStarted]);
  const systemPhase = useMemo(() => {
    if (!routeData || !runStarted) return "IDLE";
    if (ambulanceProgress >= 0.98) return "COMPLETED";
    if (trafficState?.events?.length) return "PREEMPT_ACTIVE";
    if (ambulanceProgress > 0) return "EN_ROUTE";
    return "DISPATCHED";
  }, [ambulanceProgress, routeData, runStarted, trafficState]);

  useEffect(() => {
    routeDataRef.current = routeData;
  }, [routeData]);

  useEffect(() => {
    ambulanceProgressRef.current = ambulanceProgress;
  }, [ambulanceProgress]);

  useEffect(() => {
    submittedRouteRef.current = submittedRoute;
  }, [submittedRoute]);

  useEffect(() => {
    if (!runStarted || ambulanceProgress >= 1) {
      return undefined;
    }

    const timer = window.setInterval(() => {
      setAmbulanceProgress((current) => Math.min(1, current + 0.008));
    }, 500);

    return () => window.clearInterval(timer);
  }, [ambulanceProgress, runStarted]);

  useEffect(() => {
    if (!routeData || ambulanceProgress >= 1) {
      return undefined;
    }

    const timer = window.setInterval(() => {
      setPulseTick((current) => (current + 1) % 16);
    }, runStarted ? 180 : 420);

    return () => window.clearInterval(timer);
  }, [ambulanceProgress, routeData, runStarted]);

  useEffect(() => {
    if (mapRef.current) {
      return undefined;
    }

    const map = new maplibregl.Map({
      container: mapNodeRef.current,
      style: mapStyle,
      center: parseLatLng(DEFAULT_ROUTE.origin),
      zoom: 13.8,
      pitch: 0,
      bearing: 0,
      attributionControl: false,
    });

    map.addControl(new maplibregl.NavigationControl(), "top-right");
    mapRef.current = map;

    map.on("load", () => {
      map.addSource("route-line", {
        type: "geojson",
        lineMetrics: true,
        data: {
          type: "FeatureCollection",
          features: [],
        },
      });

      map.addSource("junctions", {
        type: "geojson",
        data: {
          type: "FeatureCollection",
          features: [],
        },
      });
      map.addSource("all-junctions", {
        type: "geojson",
        data: {
          type: "FeatureCollection",
          features: [],
        },
      });
      map.addSource("corridor-fill", {
        type: "geojson",
        data: {
          type: "FeatureCollection",
          features: [],
        },
      });
      map.addSource("hospitals", {
        type: "geojson",
        data: {
          type: "FeatureCollection",
          features: [],
        },
      });
      map.addSource("traffic-vehicles", {
        type: "geojson",
        data: {
          type: "FeatureCollection",
          features: [],
        },
      });

      map.addLayer({
        id: "corridor-fill",
        type: "fill",
        source: "corridor-fill",
        paint: {
          "fill-color": "#1d8f4b",
          "fill-opacity": 0.2,
        },
      });

      map.addLayer({
        id: "route-glow",
        type: "line",
        source: "route-line",
        paint: {
          "line-color": "#06110a",
          "line-width": 30,
          "line-opacity": 0.82,
        },
      });

      map.addLayer({
        id: "route-band",
        type: "line",
        source: "route-line",
        paint: {
          "line-color": "#28df70",
          "line-width": 13,
          "line-opacity": 0.95,
        },
      });

      map.addLayer({
        id: "route-core",
        type: "line",
        source: "route-line",
        paint: {
          "line-color": "#f4f8ef",
          "line-width": 3,
          "line-opacity": 0.9,
        },
      });

      map.addLayer({
        id: "junction-context",
        type: "circle",
        source: "all-junctions",
        paint: {
          "circle-radius": 3.4,
          "circle-color": "#8ea0ad",
          "circle-opacity": 0.34,
          "circle-stroke-width": 1,
          "circle-stroke-color": "#091017",
        },
      });

      map.addLayer({
        id: "junction-points",
        type: "circle",
        source: "junctions",
        paint: {
          "circle-radius": [
            "case",
            ["==", ["get", "signalState"], "GREEN_NOW"], 7,
            ["all", ["==", ["get", "signalState"], "UPCOMING"], ["==", ["get", "rank"], 1]], 6.4,
            ["all", ["==", ["get", "signalState"], "UPCOMING"], ["==", ["get", "rank"], 2]], 5.6,
            ["==", ["get", "signalState"], "PREPARE"], 6,
            5,
          ],
          "circle-color": [
            "case",
            ["==", ["get", "signalState"], "GREEN_NOW"], "#28df70",
            ["==", ["get", "signalState"], "PREEMPT"], "#80f0a1",
            ["==", ["get", "signalState"], "PREPARE"], "#d6a64b",
            ["all", ["==", ["get", "signalState"], "UPCOMING"], ["==", ["get", "rank"], 1]], "#d7e2ea",
            ["all", ["==", ["get", "signalState"], "UPCOMING"], ["==", ["get", "rank"], 2]], "#a7b6c2",
            "#7f909d",
          ],
          "circle-opacity": [
            "case",
            ["all", ["==", ["get", "signalState"], "UPCOMING"], ["==", ["get", "rank"], 1]], 0.96,
            ["all", ["==", ["get", "signalState"], "UPCOMING"], ["==", ["get", "rank"], 2]], 0.74,
            ["all", ["==", ["get", "signalState"], "UPCOMING"], ["==", ["get", "rank"], 3]], 0.52,
            1,
          ],
          "circle-stroke-width": 2,
          "circle-stroke-color": "#0f151c",
        },
      });
      map.addLayer({
        id: "hospital-points",
        type: "circle",
        source: "hospitals",
        paint: {
          "circle-radius": [
            "case",
            ["==", ["get", "role"], "selected"], 8,
            5.5,
          ],
          "circle-color": [
            "case",
            ["==", ["get", "role"], "selected"], "#d94d3f",
            "#cfd8df",
          ],
          "circle-opacity": [
            "case",
            ["==", ["get", "role"], "selected"], 0.96,
            0.72,
          ],
          "circle-stroke-width": 2,
          "circle-stroke-color": "#091017",
        },
      });
      map.addLayer({
        id: "hospital-labels",
        type: "symbol",
        source: "hospitals",
        layout: {
          "text-field": ["get", "name"],
          "text-size": 11,
          "text-offset": [0, 1.35],
          "text-font": ["Open Sans Bold", "Arial Unicode MS Bold"],
        },
        paint: {
          "text-color": [
            "case",
            ["==", ["get", "role"], "selected"], "#ffe1dd",
            "#d8e0e6",
          ],
          "text-halo-color": "#091017",
          "text-halo-width": 1.25,
          "text-opacity": [
            "case",
            ["==", ["get", "role"], "selected"], 0.95,
            0.72,
          ],
        },
      });
      map.addLayer({
        id: "traffic-halo",
        type: "circle",
        source: "traffic-vehicles",
        paint: {
          "circle-radius": [
            "case",
            ["==", ["get", "qualifies"], 1], 12,
            ["==", ["get", "inside"], 1], 8,
            0,
          ],
          "circle-color": [
            "case",
            ["==", ["get", "qualifies"], 1], "#4ab96f",
            ["==", ["get", "inside"], 1], "#d6a64b",
            "#6f7a85",
          ],
          "circle-opacity": [
            "case",
            ["==", ["get", "qualifies"], 1], 0.18,
            ["==", ["get", "inside"], 1], 0.12,
            0,
          ],
        },
      });
      map.addLayer({
        id: "traffic-points",
        type: "circle",
        source: "traffic-vehicles",
        paint: {
          "circle-radius": [
            "case",
            ["==", ["get", "qualifies"], 1], 4,
            ["==", ["get", "inside"], 1], 4,
            0,
          ],
          "circle-color": [
            "case",
            ["==", ["get", "qualifies"], 1], "#4ab96f",
            ["==", ["get", "inside"], 1], "#d6a64b",
            "#8a97a3",
          ],
          "circle-stroke-width": 1.5,
          "circle-stroke-color": "#0f151c",
          "circle-opacity": [
            "case",
            ["==", ["get", "qualifies"], 1], 0.42,
            ["==", ["get", "inside"], 1], 0.76,
            0,
          ],
        },
      });

      map.addLayer({
        id: "junction-labels",
        type: "symbol",
        source: "junctions",
        layout: {
          "text-field": ["get", "eta"],
          "text-size": 11,
          "text-offset": [0, 1.2],
          "text-font": ["Open Sans Bold", "Arial Unicode MS Bold"],
        },
        paint: {
          "text-color": [
            "case",
            ["==", ["get", "signalState"], "GREEN_NOW"], "#f2fff6",
            ["==", ["get", "signalState"], "PREEMPT"], "#d9ffe5",
            ["==", ["get", "signalState"], "PREPARE"], "#fff0cf",
            ["all", ["==", ["get", "signalState"], "UPCOMING"], ["==", ["get", "rank"], 1]], "#f3f6f8",
            ["all", ["==", ["get", "signalState"], "UPCOMING"], ["==", ["get", "rank"], 2]], "#b9c5cf",
            "#d2d8de",
          ],
          "text-halo-color": "#091017",
          "text-halo-width": 1.2,
        },
      });

      map.resize();
      setMapReady(true);

      map.on("click", async (event) => {
        const currentRoute = routeDataRef.current;
        const currentRequest = submittedRouteRef.current;
        const currentAmbulanceProgress = ambulanceProgressRef.current;

        if (!currentRoute) {
          return;
        }

        setProbeLoading(true);
        setProbeError("");

        try {
          const params = new URLSearchParams({
            origin: currentRequest.origin,
            destination: currentRequest.destination,
            point: `${event.lngLat.lat},${event.lngLat.lng}`,
            ambulance_progress: String(currentAmbulanceProgress),
            buffer_m: String(currentRoute.buffer_m ?? 70),
            railway_blocked: String(currentRequest.railwayBlocked ?? false),
          });
          const response = await fetch(buildApiUrl("/route/progress", params));
          const payload = await parseApiResponse(response);
          setProbe(payload);
        } catch (clickError) {
          setProbeError(clickError.message);
          setProbe(null);
        } finally {
          setProbeLoading(false);
        }
      });
    });

    return () => {
      map.remove();
      mapRef.current = null;
    };
  }, []);

  useEffect(() => {
    const controller = new AbortController();

    async function loadRoute() {
      setLoading(true);
      setError("");

      try {
        const params = new URLSearchParams({
          origin: submittedRoute.origin,
          destination: submittedRoute.destination,
          railway_blocked: String(submittedRoute.railwayBlocked ?? false),
        });
        const response = await fetch(buildApiUrl("/route", params), {
          signal: controller.signal,
        });
        const payload = await parseApiResponse(response);

        setRouteData(payload);
      } catch (fetchError) {
        if (fetchError.name !== "AbortError") {
          setRouteData(null);
          setError(fetchError.message);
        }
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      }
    }

    loadRoute();
    return () => controller.abort();
  }, [submittedRoute]);

  useEffect(() => {
    if (!runStarted) {
      previousSignalStatesRef.current = new Map();
      previousVehiclesClearedRef.current = 0;
      previousPhaseRef.current = "IDLE";
      return;
    }

    const previousSignals = previousSignalStatesRef.current;
    trackedJunctions.forEach((junction) => {
      const previousState = previousSignals.get(junction.id);
      if (previousState && previousState !== junction.signalState) {
        if (junction.signalState === "PREPARE") {
          pushLiveEvent(`${junction.id} preparing`, "prepare", `${junction.id}-prepare`);
        } else if (junction.signalState === "PREEMPT") {
          pushLiveEvent(`${junction.id} green wave armed`, "active", `${junction.id}-preempt`);
        } else if (junction.signalState === "GREEN_NOW") {
          pushLiveEvent(`${junction.id} preempted`, "success", `${junction.id}-green`);
        }
      }
      previousSignals.set(junction.id, junction.signalState);
    });

    const currentVehiclesCleared = trafficState?.summary?.alert_candidates ?? 0;
    if (currentVehiclesCleared >= previousVehiclesClearedRef.current + 2) {
      pushLiveEvent(`Vehicles cleared ahead: ${currentVehiclesCleared}`, "active", "vehicles-cleared");
    }
    previousVehiclesClearedRef.current = currentVehiclesCleared;

    const previousPhase = previousPhaseRef.current;
    if (previousPhase !== systemPhase) {
      if (systemPhase === "PREEMPT_ACTIVE") {
        pushLiveEvent("Green wave active", "success", "green-wave-active");
      } else if (systemPhase === "COMPLETED") {
        pushLiveEvent("Corridor restored", "restore", "corridor-restored");
      }
      previousPhaseRef.current = systemPhase;
    }
  }, [runStarted, systemPhase, trackedJunctions, trafficState]);

  useEffect(() => {
    if (!routeData) {
      return undefined;
    }

    let cancelled = false;

    async function loadTraffic() {
      const params = new URLSearchParams({
        origin: submittedRoute.origin,
        destination: submittedRoute.destination,
        ambulance_progress: String(ambulanceProgress),
        tick: String(trafficTickRef.current),
        buffer_m: String(routeData.buffer_m ?? 70),
        railway_blocked: String(submittedRoute.railwayBlocked ?? false),
      });

      try {
        const response = await fetch(buildApiUrl("/route/traffic", params));
        const payload = await parseApiResponse(response);
        if (!cancelled) {
          setTrafficError("");
          setTrafficState(payload);
          if (payload.events?.length) {
            setNotificationLog((current) => {
              const next = [
                ...payload.events.map((eventItem) => ({
                  ...eventItem,
                  id: `${eventItem.vehicle_id}-${eventItem.tick}`,
                })),
                ...current,
              ];
              return next.slice(0, 8);
            });
          }
        }
      } catch (trafficError) {
        if (!cancelled) {
          setTrafficState(null);
          setTrafficError(trafficError.message);
        }
      }
    }

    loadTraffic();
    const timer = window.setInterval(() => {
      trafficTickRef.current += 1;
      loadTraffic();
    }, 1500);

    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [ambulanceProgress, routeData, submittedRoute.destination, submittedRoute.origin, submittedRoute.railwayBlocked]);

  useEffect(() => {
    const map = mapRef.current;
    if (!mapReady || !map?.isStyleLoaded() || !routeData) {
      return;
    }

    const routeSource = map.getSource("route-line");
    const junctionSource = map.getSource("junctions");
    const allJunctionSource = map.getSource("all-junctions");
    const corridorSource = map.getSource("corridor-fill");
    const hospitalSource = map.getSource("hospitals");
    if (!routeSource || !junctionSource || !allJunctionSource || !corridorSource || !hospitalSource) {
      return;
    }

    routeSource.setData(routeFeature(routeData));
    junctionSource.setData(junctionCollection(trackedJunctions));
    allJunctionSource.setData(allJunctionCollection(routeData.junctions ?? []));
    corridorSource.setData(corridorFeature(routeData));
    hospitalSource.setData(hospitalCollection(routeData));

    const originCoordinates = [routeData.origin.lng, routeData.origin.lat];
    const destinationCoordinates = [routeData.destination.lng, routeData.destination.lat];

    if (!originMarkerRef.current) {
      const originElement = document.createElement("div");
      originElement.className = "terminal-marker terminal-origin";
      originMarkerRef.current = new maplibregl.Marker({ element: originElement, anchor: "center" })
        .setLngLat(originCoordinates)
        .addTo(map);
    } else {
      originMarkerRef.current.setLngLat(originCoordinates);
    }

    if (!destinationMarkerRef.current) {
      const destinationElement = document.createElement("div");
      destinationElement.className = "terminal-marker terminal-destination";
      destinationMarkerRef.current = new maplibregl.Marker({ element: destinationElement, anchor: "center" })
        .setLngLat(destinationCoordinates)
        .addTo(map);
    } else {
      destinationMarkerRef.current.setLngLat(destinationCoordinates);
    }

    const ambulancePoint = pointAlongRoute(routeData, ambulanceProgress);
    if (!ambulanceMarkerRef.current) {
      const ambulanceElement = document.createElement("div");
      ambulanceElement.className = "ambulance-marker";
      ambulanceMarkerRef.current = new maplibregl.Marker({ element: ambulanceElement, anchor: "center" })
        .setLngLat(ambulancePoint)
        .addTo(map);
    } else {
      ambulanceMarkerRef.current.setLngLat(ambulancePoint);
    }
    const nextSignalState = trackedJunctions[0]?.signalState;
    ambulanceMarkerRef.current.getElement().className = [
      "ambulance-marker",
      runStarted ? "is-live" : "is-idle",
      nextSignalState === "GREEN_NOW" || nextSignalState === "PREEMPT" ? "is-preempting" : "",
      systemPhase === "COMPLETED" ? "is-complete" : "",
    ].filter(Boolean).join(" ");

    if (probe?.projection?.projected_point) {
      if (!probeMarkerRef.current) {
        const probeElement = document.createElement("div");
        probeElement.className = "probe-marker";
        probeMarkerRef.current = new maplibregl.Marker({ element: probeElement, anchor: "center" })
          .setLngLat(probe.projection.projected_point)
          .addTo(map);
      } else {
        probeMarkerRef.current.setLngLat(probe.projection.projected_point);
      }
    } else if (probeMarkerRef.current) {
      probeMarkerRef.current.remove();
      probeMarkerRef.current = null;
    }

    const routeFitKey = [
      routeData.origin.lat,
      routeData.origin.lng,
      routeData.destination.lat,
      routeData.destination.lng,
      routeData.geometry.length,
      routeData.railway_constraint?.blocked ? 1 : 0,
    ].join(":");

    if (lastFittedRouteRef.current !== routeFitKey) {
      const bounds = routeData.geometry.reduce(
        (acc, coordinate) => acc.extend(coordinate),
        new maplibregl.LngLatBounds(routeData.geometry[0], routeData.geometry[0]),
      );

      map.fitBounds(bounds, {
        padding: { top: 110, right: 360, bottom: 140, left: 70 },
        duration: 900,
      });
      lastFittedRouteRef.current = routeFitKey;
    }
    if (map.getLayer("route-band")) {
      const head = Math.min(1, ambulanceProgress + 0.11 + pulseTick * 0.004);
      const tail = Math.max(0, ambulanceProgress - 0.025);
      const fadeEnd = Math.min(1, head + 0.12);
      const completed = systemPhase === "COMPLETED";
      const idleLead = Math.min(0.18, 0.02 + pulseTick * 0.006);
      const activeHead = runStarted ? head : idleLead;
      const activeTail = runStarted ? tail : 0;

      map.setPaintProperty("corridor-fill", "fill-opacity", completed ? 0.05 : 0.12 + ((pulseTick % 6) * 0.01));
      map.setPaintProperty("route-glow", "line-opacity", completed ? 0.32 : 0.78);
      map.setPaintProperty("route-band", "line-gradient", [
        "interpolate",
        ["linear"],
        ["line-progress"],
        0,
        "rgba(46, 103, 68, 0.22)",
        activeTail,
        "rgba(74, 185, 111, 0.28)",
        ambulanceProgress,
        completed ? "rgba(140, 156, 168, 0.65)" : "rgba(244, 248, 239, 0.98)",
        activeHead,
        completed ? "rgba(102, 118, 130, 0.52)" : "rgba(40, 223, 112, 0.95)",
        fadeEnd,
        completed ? "rgba(82, 97, 109, 0.26)" : "rgba(59, 166, 97, 0.32)",
        1,
        completed ? "rgba(82, 97, 109, 0.12)" : "rgba(31, 88, 54, 0.1)",
      ]);
    }
  }, [ambulanceProgress, mapReady, probe, pulseTick, routeData, runStarted, systemPhase, trackedJunctions]);

  useEffect(() => {
    const map = mapRef.current;
    if (!mapReady || !map?.isStyleLoaded()) {
      return;
    }

    const trafficSource = map.getSource("traffic-vehicles");
    if (!trafficSource) {
      return;
    }

    trafficSource.setData(trafficCollection(trafficState?.vehicles ?? []));

    if (trafficState?.ambulance?.point && ambulanceMarkerRef.current) {
      ambulanceMarkerRef.current.setLngLat(trafficState.ambulance.point);
    }
  }, [mapReady, trafficState]);

  useEffect(() => {
    const onResize = () => mapRef.current?.resize();
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);

  const onSubmit = (event) => {
    event.preventDefault();
    setProbe(null);
    setProbeError("");
    setTrafficError("");
    setNotificationLog([]);
    setLiveEvents([]);
    setTrafficState(null);
    setPulseTick(0);
    trafficTickRef.current = 0;
    setAmbulanceProgress(0);
    setRunStarted(true);
    setSubmittedRoute({ origin, destination, railwayBlocked });
  };

  const onNewIncident = () => {
    const availableIndexes = INCIDENT_PRESETS
      .map((_, index) => index)
      .filter((index) => index !== incidentPresetIndex);
    const nextIndex = availableIndexes[Math.floor(Math.random() * availableIndexes.length)] ?? 0;
    const nextIncident = INCIDENT_PRESETS[nextIndex];
    setIncidentPresetIndex(nextIndex);
    setOrigin(nextIncident.origin);
    setDestination(nextIncident.destination);
    setProbe(null);
    setProbeError("");
    setTrafficError("");
    setNotificationLog([]);
    setLiveEvents([]);
    setTrafficState(null);
    setPulseTick(0);
    trafficTickRef.current = 0;
    previousSignalStatesRef.current = new Map();
    previousVehiclesClearedRef.current = 0;
    previousPhaseRef.current = "IDLE";
    eventCooldownRef.current = new Map();
    setAmbulanceProgress(0);
    setRunStarted(false);
    setSubmittedRoute({
      origin: nextIncident.origin,
      destination: nextIncident.destination,
      railwayBlocked,
    });
  };

  const routeSummary = routeData && {
    distance: formatDistance(routeData.distance_m),
    eta: formatEta(routeData.duration_s),
    etaApprox: formatEtaApprox(routeData.duration_s),
    junctionCount: routeData.junctions.length,
    segments: routeData.segments.length,
  };
  const nextSignal = trackedJunctions[0];
  const vehiclesCleared = runStarted ? (trafficState?.summary?.alert_candidates ?? 0) : 0;
  const vehiclesClearedLabel = vehiclesCleared > 0 ? String(vehiclesCleared) : "—";
  const vehiclesClearedStatus = vehiclesCleared > 0 ? "selected by corridor rules" : "waiting for corridor reaction";
  const incidentSecond = runStarted ? Math.min(90, Math.round((trafficState?.tick ?? 0) * 1.5)) : 0;
  const activeIncident = INCIDENT_PRESETS[incidentPresetIndex];
  const assignedHospital = routeData?.hospital_allocation?.assigned;
  const hospitalPoolSize = routeData?.hospital_allocation?.pool_size ?? routeData?.hospitals?.length ?? 0;
  const visibleHospitalCount = routeData?.hospitals?.length ?? 0;

  return (
    <main className="route-shell">
      <div ref={mapNodeRef} className="map-surface" />
      <div className="map-scrim" />
      {!routeData && !loading ? (
        <div className="map-status">
          <span className="eyebrow">MAP ONLINE</span>
          <strong>Base map is live. Route API needs attention.</strong>
          <p>{error || "No route loaded yet."}</p>
        </div>
      ) : null}

      <section className="top-strip command-strip">
        <div className="operation-id">
          <span className="eyebrow">EMERGENCY CORRIDOR</span>
          <strong>ACTIVE</strong>
        </div>
        <div className="status-pill">
          <span>INCIDENT</span>
          <strong>T+{incidentSecond}s</strong>
        </div>
        <div className="status-pill">
          <span>PHASE</span>
          <strong>{loading ? "LOADING" : error ? "ATTENTION" : systemPhase}</strong>
        </div>
        <div className="status-pill">
          <span>SIGNALS</span>
          <strong>{routeData ? `${trackedJunctions.length} TRACKED` : "STANDBY"}</strong>
        </div>
        <div className="status-pill">
          <span>HOSPITALS</span>
          <strong>{routeData ? `${visibleHospitalCount} / ${hospitalPoolSize}` : "STANDBY"}</strong>
        </div>
        <div className="status-pill">
          <span>ROUTE</span>
          <strong>{routeData?.live_routing ? "TRAFFIC-AWARE" : "DEMO ROUTE"}</strong>
        </div>
        <div className="status-pill">
          <span>RAIL</span>
          <strong>{routeData?.railway_constraint?.blocked ? "BLOCKED" : "CLEAR"}</strong>
        </div>
      </section>

      <section className="left-rail">
        <form className="panel route-control" onSubmit={onSubmit}>
          <div className="panel-kicker">EMERGENCY RUN</div>
          <div className="incident-card">
            <strong>{activeIncident.id}</strong>
            <span>{activeIncident.label}</span>
          </div>
          <button type="submit" className="start-button">START EMERGENCY</button>
          <button type="button" className="secondary-button" onClick={onNewIncident}>
            NEW INCIDENT
          </button>
          <p className="panel-copy">Start emergency priority routing.</p>
          <label className="toggle-row">
            <input
              type="checkbox"
              checked={railwayBlocked}
              onChange={(event) => setRailwayBlocked(event.target.checked)}
            />
            <span>Simulate railway block</span>
          </label>
          <details className="route-details">
            <summary>Route setup</summary>
            <label className="field">
              <span>Origin `lat,lng`</span>
              <input value={origin} onChange={(event) => setOrigin(event.target.value)} />
            </label>
            <label className="field">
              <span>Destination `lat,lng`</span>
              <input value={destination} onChange={(event) => setDestination(event.target.value)} />
            </label>
          </details>
        </form>
      </section>

      <section className="right-dock">
        <div className="panel ops-panel">
          <div className="panel-kicker">LIVE OPERATION</div>
          <div className="slider-copy">
            <strong>{Math.round(ambulanceProgress * 100)}%</strong>
            <span>{routeData ? formatDistance(routeData.total_length_m * ambulanceProgress) : "0 m"} along route</span>
          </div>
          <input
            type="range"
            min="0"
            max="100"
            value={Math.round(ambulanceProgress * 100)}
            className="progress-slider"
            onChange={(event) => {
              setProbe(null);
              setProbeError("");
              setTrafficError("");
              setNotificationLog([]);
              setTrafficState(null);
              trafficTickRef.current = 0;
              setRunStarted(true);
              setAmbulanceProgress(Number(event.target.value) / 100);
            }}
          />
          <div className="impact-grid">
            <div>
              <span className="metric-label">NEXT SIGNAL</span>
              <strong>{nextSignal ? nextSignal.id : "STANDBY"}</strong>
              <small>{nextSignal ? nextSignal.statusLabel.toLowerCase() : "waiting"}</small>
            </div>
            <div>
              <span className="metric-label">VEHICLES CLEARED</span>
              <strong>{vehiclesClearedLabel}</strong>
              <small>{vehiclesClearedStatus}</small>
            </div>
            <div>
              <span className="metric-label">ROUTE LENGTH</span>
              <strong>{routeSummary?.distance ?? "--"}</strong>
              <small>{routeData ? `${routeData.junctions.length} signals · hospital context` : "active corridor"}</small>
            </div>
            <div>
              <span className="metric-label">ASSIGNED HOSPITAL</span>
              <strong>{assignedHospital?.name ?? "--"}</strong>
              <small>{assignedHospital ? `${Math.round(assignedHospital.eta_sec / 60)} min · ICU ${assignedHospital.icu_available}` : "waiting"}</small>
            </div>
          </div>
          {trafficError ? <p className="error-text">{trafficError}</p> : null}
        </div>
      </section>

      <section className="bottom-band hidden-engine-panel">
        <div>
          <span className="eyebrow">CORRIDOR ENGINE</span>
          <h2>Click any map point to see route progress, snap-to-route projection, and ahead-vs-behind status.</h2>
        </div>
        <div className="probe-panel">
          {probeLoading ? <p className="panel-copy">Projecting clicked point...</p> : null}
          {probeError ? <p className="error-text">{probeError}</p> : null}
          {probe ? (
            <div className="probe-grid">
              <div>
                <span className="metric-label">POINT PROGRESS</span>
                <strong>{probe.projection.progress_pct}%</strong>
              </div>
              <div>
                <span className="metric-label">DIST TO ROUTE</span>
                <strong>{formatDistance(probe.projection.distance_to_route_m)}</strong>
              </div>
              <div>
                <span className="metric-label">CORRIDOR</span>
                <strong>{probe.inside_corridor ? "inside" : "outside"}</strong>
              </div>
              <div>
                <span className="metric-label">RELATIVE</span>
                <strong>{probe.ahead_of_ambulance ? "ahead" : "behind"}</strong>
              </div>
              <div>
                <span className="metric-label">SEGMENT</span>
                <strong>{probe.projection.segment_index}</strong>
              </div>
              <div>
                <span className="metric-label">BEARING</span>
                <strong>{Math.round(probe.projection.bearing_deg)}°</strong>
              </div>
            </div>
          ) : (
            <ul className="proof-list">
              <li>Corridor polygon is generated from the live route.</li>
              <li>Segments include length, bearing, and cumulative distance.</li>
              <li>Point clicks are projected onto the route for operational progress logic.</li>
            </ul>
          )}
        </div>
        <div className="probe-panel">
          <span className="eyebrow">NOTIFICATION LOG</span>
          {notificationLog.length ? (
            <div className="event-list">
              {notificationLog.map((eventItem) => (
                <div key={eventItem.id} className="event-row">
                  <div>
                    <strong>{eventItem.vehicle_id}</strong>
                    <p>{eventItem.event}</p>
                  </div>
                  <span>{Math.round(eventItem.distance_m)}m</span>
                </div>
              ))}
            </div>
          ) : (
            <p className="panel-copy">Triggered alerts will accumulate here.</p>
          )}
        </div>
      </section>

      <section className="bottom-band signal-strip">
        <span className="eyebrow">SIGNAL TIMELINE</span>
        <div className="signal-steps">
          {trackedJunctions.length ? (
            trackedJunctions.map((junction, index) => (
              <div
                key={junction.id}
                className={`signal-step state-${junction.signalState.toLowerCase()} flow-rank-${index + 1}`}
              >
                <strong>{junction.id}</strong>
                <span>
                  {junction.signalState === "GREEN_NOW"
                    ? "GREEN"
                    : junction.signalState === "PREEMPT"
                      ? "GREEN WAVE"
                      : junction.signalState}
                </span>
                <em>
                  {junction.signalState === "GREEN_NOW"
                    ? "now"
                    : `${Math.max(0, Math.round(junction.distance_m - ((routeData?.total_length_m ?? 0) * ambulanceProgress)))}m`}
                </em>
              </div>
            ))
          ) : (
            <div className="signal-step">
              <strong>STANDBY</strong>
              <span>WAITING</span>
              <em>--</em>
            </div>
          )}
        </div>
      </section>

      <section className="live-event-stack" aria-live="polite">
        {liveEvents.map((eventItem) => (
          <div key={eventItem.id} className={`live-event tone-${eventItem.tone}`}>
            <span className="eyebrow">SYSTEM EVENT</span>
            <strong>{eventItem.message}</strong>
          </div>
        ))}
      </section>
    </main>
  );
}
