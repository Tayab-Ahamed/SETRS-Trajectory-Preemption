import { useEffect, useMemo, useState } from "react";
import { ActivityIndicator, SafeAreaView, StyleSheet, Text, View } from "react-native";

import { fetchActiveEmergency } from "../api/emergencyClient";
import AlertBanner from "../components/AlertBanner";
import MapViewComponent from "../components/MapViewComponent";
import { getAlertLevel, getAlertMeta, resetAlertState, shouldTriggerAlert } from "../services/alertManager";
import { getUserLocation } from "../services/locationService";
import { getDistance, isInsideCorridor } from "../utils/geo";

const FAST_POLL_MS = 2000;
const IDLE_POLL_MS = 5000;

function formatDistance(distanceMeters) {
  if (distanceMeters == null) {
    return "--";
  }
  if (distanceMeters >= 1000) {
    return `${(distanceMeters / 1000).toFixed(1)} km`;
  }
  return `${Math.round(distanceMeters)} m`;
}

export default function HomeScreen() {
  const [emergency, setEmergency] = useState(null);
  const [userLocation, setUserLocation] = useState(null);
  const [alertLevel, setAlertLevel] = useState(null);
  const [insideCorridor, setInsideCorridor] = useState(false);
  const [distanceToAmbulance, setDistanceToAmbulance] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    let timerId;

    const schedule = (delay) => {
      timerId = setTimeout(runCycle, delay);
    };

    const runCycle = async () => {
      try {
        const [nextEmergency, nextLocation] = await Promise.all([
          fetchActiveEmergency(),
          getUserLocation(),
        ]);

        if (cancelled) {
          return;
        }

        setEmergency(nextEmergency);
        setUserLocation(nextLocation);
        setError("");
        setLoading(false);

        if (!nextEmergency) {
          setAlertLevel(null);
          setInsideCorridor(false);
          setDistanceToAmbulance(null);
          resetAlertState();
          schedule(IDLE_POLL_MS);
          return;
        }

        if (nextEmergency.status !== "ACTIVE") {
          const previousAlert = getAlertMeta();
          const shouldShowCleared =
            previousAlert.incidentId === nextEmergency.incident_id && previousAlert.level;

          setAlertLevel(shouldShowCleared ? "CLEARED" : null);
          setInsideCorridor(false);
          setDistanceToAmbulance(null);
          resetAlertState();
          schedule(IDLE_POLL_MS);
          return;
        }

        if (!nextLocation) {
          setAlertLevel(null);
          setInsideCorridor(false);
          setDistanceToAmbulance(null);
          schedule(IDLE_POLL_MS);
          return;
        }

        const inside = isInsideCorridor(nextLocation, nextEmergency.corridor_polygon);
        setInsideCorridor(inside);

        if (!inside) {
          setAlertLevel(null);
          setDistanceToAmbulance(null);
          schedule(IDLE_POLL_MS);
          return;
        }

        const distance = getDistance(nextLocation, nextEmergency.ambulance_position);
        const nextLevel = getAlertLevel(distance);
        setDistanceToAmbulance(distance);
        setAlertLevel(nextLevel);

        if (shouldTriggerAlert(nextEmergency.incident_id, nextLevel)) {
          console.log("ALERT", {
            incidentId: nextEmergency.incident_id,
            level: nextLevel,
            distanceMeters: Math.round(distance),
            meta: getAlertMeta(),
          });
        }

        schedule(FAST_POLL_MS);
      } catch (cycleError) {
        if (cancelled) {
          return;
        }
        setError(cycleError instanceof Error ? cycleError.message : "Unknown app error");
        setLoading(false);
        schedule(IDLE_POLL_MS);
      }
    };

    runCycle();

    return () => {
      cancelled = true;
      clearTimeout(timerId);
    };
  }, []);

  const bannerMessage = useMemo(() => {
    if (alertLevel === "CLEARED") {
      return emergency?.incident_id ? `${emergency.incident_id} has completed. Resume normal travel.` : "Emergency corridor cleared.";
    }
    if (!alertLevel || !insideCorridor) {
      return null;
    }
    return `Move left and clear lane. Ambulance is ${formatDistance(distanceToAmbulance)} away. ETA ${emergency?.eta_sec ?? "--"}s.`;
  }, [alertLevel, distanceToAmbulance, emergency?.eta_sec, emergency?.incident_id, insideCorridor]);

  return (
    <SafeAreaView style={styles.screen}>
      <View style={styles.header}>
        <Text style={styles.kicker}>Citizen Alert Client</Text>
        <Text style={styles.title}>Ambulance Corridor Alert</Text>
        <Text style={styles.subtitle}>
          Notify only users who are physically inside the live emergency corridor.
        </Text>
      </View>

      <AlertBanner level={alertLevel} etaSec={emergency?.eta_sec} message={bannerMessage} />

      <View style={styles.summaryCard}>
        <View style={styles.summaryItem}>
          <Text style={styles.summaryLabel}>Status</Text>
          <Text style={styles.summaryValue}>{emergency?.status ?? "IDLE"}</Text>
        </View>
        <View style={styles.summaryItem}>
          <Text style={styles.summaryLabel}>Incident</Text>
          <Text style={styles.summaryValue}>{emergency?.incident_id ?? "--"}</Text>
        </View>
        <View style={styles.summaryItem}>
          <Text style={styles.summaryLabel}>Phase</Text>
          <Text style={styles.summaryValue}>{emergency?.phase ?? "--"}</Text>
        </View>
        <View style={styles.summaryItem}>
          <Text style={styles.summaryLabel}>Hospital</Text>
          <Text style={styles.summaryValue}>{emergency?.assigned_hospital?.name ?? "--"}</Text>
        </View>
        <View style={styles.summaryItem}>
          <Text style={styles.summaryLabel}>You</Text>
          <Text style={styles.summaryValue}>{insideCorridor ? "Inside corridor" : "Outside corridor"}</Text>
        </View>
        <View style={styles.summaryItem}>
          <Text style={styles.summaryLabel}>Distance</Text>
          <Text style={styles.summaryValue}>{formatDistance(distanceToAmbulance)}</Text>
        </View>
      </View>

      <View style={styles.mapPanel}>
        {loading ? (
          <View style={styles.centeredState}>
            <ActivityIndicator color="#62d58b" />
            <Text style={styles.stateText}>Loading live emergency feed...</Text>
          </View>
        ) : (
          <MapViewComponent
            user={userLocation}
            ambulance={emergency?.ambulance_position}
            route={emergency?.route_geometry}
            corridor={emergency?.corridor_polygon}
          />
        )}
      </View>

      {error ? <Text style={styles.errorText}>{error}</Text> : null}
      {!userLocation && !loading ? (
        <Text style={styles.stateText}>Location permission is required to evaluate corridor membership.</Text>
      ) : null}
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  screen: {
    flex: 1,
    backgroundColor: "#081017",
    paddingHorizontal: 16,
    paddingTop: 18,
    paddingBottom: 14,
  },
  header: {
    marginBottom: 16,
  },
  kicker: {
    color: "#78d59c",
    fontSize: 12,
    fontWeight: "700",
    letterSpacing: 1.5,
    textTransform: "uppercase",
  },
  title: {
    color: "#f5f7f8",
    fontSize: 30,
    fontWeight: "800",
    marginTop: 6,
  },
  subtitle: {
    color: "#a9b7c2",
    marginTop: 8,
    lineHeight: 20,
  },
  summaryCard: {
    backgroundColor: "#101922",
    borderRadius: 20,
    padding: 16,
    marginBottom: 14,
    flexDirection: "row",
    flexWrap: "wrap",
    gap: 12,
  },
  summaryItem: {
    width: "47%",
  },
  summaryLabel: {
    color: "#7d8b96",
    fontSize: 11,
    fontWeight: "700",
    letterSpacing: 1.1,
    textTransform: "uppercase",
  },
  summaryValue: {
    color: "#f5f7f8",
    fontSize: 15,
    fontWeight: "700",
    marginTop: 6,
  },
  mapPanel: {
    flex: 1,
    backgroundColor: "#101922",
    borderRadius: 22,
    padding: 10,
    minHeight: 320,
  },
  centeredState: {
    flex: 1,
    justifyContent: "center",
    alignItems: "center",
    gap: 12,
  },
  stateText: {
    color: "#a9b7c2",
    marginTop: 10,
  },
  errorText: {
    color: "#ff8b7a",
    marginTop: 12,
  },
});
