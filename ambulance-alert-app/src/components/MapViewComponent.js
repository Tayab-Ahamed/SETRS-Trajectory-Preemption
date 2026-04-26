import { useMemo } from "react";
import { StyleSheet, View } from "react-native";
import MapView, { Marker, Polyline, Polygon } from "react-native-maps";

import { routeToMapCoordinates, toMapCoordinate } from "../utils/geo";

const DEFAULT_REGION = {
  latitude: 12.934,
  longitude: 77.612,
  latitudeDelta: 0.035,
  longitudeDelta: 0.035,
};

function buildRegion(user, ambulance, route, corridor) {
  const points = [];

  if (user) {
    points.push([user.lng, user.lat]);
  }
  if (ambulance) {
    points.push([ambulance.lng, ambulance.lat]);
  }
  for (const item of route ?? []) {
    points.push(item);
  }
  for (const item of corridor ?? []) {
    points.push(item);
  }

  if (!points.length) {
    return DEFAULT_REGION;
  }

  const lats = points.map(([, lat]) => lat);
  const lngs = points.map(([lng]) => lng);
  const minLat = Math.min(...lats);
  const maxLat = Math.max(...lats);
  const minLng = Math.min(...lngs);
  const maxLng = Math.max(...lngs);
  const latDelta = Math.max(0.01, (maxLat - minLat) * 1.5);
  const lngDelta = Math.max(0.01, (maxLng - minLng) * 1.5);

  return {
    latitude: (minLat + maxLat) / 2,
    longitude: (minLng + maxLng) / 2,
    latitudeDelta: latDelta,
    longitudeDelta: lngDelta,
  };
}

export default function MapViewComponent({ user, ambulance, route, corridor }) {
  const region = useMemo(() => buildRegion(user, ambulance, route, corridor), [ambulance, corridor, route, user]);
  const routeCoordinates = useMemo(() => routeToMapCoordinates(route), [route]);
  const corridorCoordinates = useMemo(() => routeToMapCoordinates(corridor), [corridor]);

  return (
    <View style={styles.container}>
      <MapView style={styles.map} region={region}>
        {corridorCoordinates.length ? (
          <Polygon
            coordinates={corridorCoordinates}
            strokeColor="rgba(74, 185, 111, 0.85)"
            fillColor="rgba(74, 185, 111, 0.18)"
            strokeWidth={2}
          />
        ) : null}
        {routeCoordinates.length ? (
          <Polyline coordinates={routeCoordinates} strokeColor="#cdebd6" strokeWidth={4} />
        ) : null}
        {user ? <Marker coordinate={toMapCoordinate(user)} title="You" pinColor="#2e7cf6" /> : null}
        {ambulance ? <Marker coordinate={toMapCoordinate(ambulance)} title="Ambulance" pinColor="#e84f3c" /> : null}
      </MapView>
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    overflow: "hidden",
    borderRadius: 20,
  },
  map: {
    flex: 1,
  },
});
