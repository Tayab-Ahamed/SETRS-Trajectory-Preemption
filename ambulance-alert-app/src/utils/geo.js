import booleanPointInPolygon from "@turf/boolean-point-in-polygon";
import { point, polygon } from "@turf/helpers";

export function getDistance(a, b) {
  const earthRadius = 6371e3;
  const lat1 = (a.lat * Math.PI) / 180;
  const lat2 = (b.lat * Math.PI) / 180;
  const deltaLat = ((b.lat - a.lat) * Math.PI) / 180;
  const deltaLng = ((b.lng - a.lng) * Math.PI) / 180;

  const haversine =
    Math.sin(deltaLat / 2) ** 2 +
    Math.cos(lat1) * Math.cos(lat2) * Math.sin(deltaLng / 2) ** 2;

  return earthRadius * (2 * Math.atan2(Math.sqrt(haversine), Math.sqrt(1 - haversine)));
}

function closePolygon(coords) {
  if (!coords?.length) {
    return [];
  }

  const first = coords[0];
  const last = coords[coords.length - 1];
  if (first[0] === last[0] && first[1] === last[1]) {
    return coords;
  }

  return [...coords, first];
}

export function isInsideCorridor(user, coords) {
  if (!coords || coords.length < 3 || !user) {
    return false;
  }

  const poly = polygon([closePolygon(coords)]);
  const pt = point([user.lng, user.lat]);

  return booleanPointInPolygon(pt, poly);
}

export function toMapCoordinate(value) {
  if (!value) {
    return null;
  }

  return {
    latitude: value.lat,
    longitude: value.lng,
  };
}

export function routeToMapCoordinates(route = []) {
  return route.map(([lng, lat]) => ({
    latitude: lat,
    longitude: lng,
  }));
}
