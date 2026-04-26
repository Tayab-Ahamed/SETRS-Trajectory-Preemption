import * as Location from "expo-location";

let locationPermissionGranted = null;

export async function getUserLocation() {
  if (locationPermissionGranted === null) {
    const { status } = await Location.requestForegroundPermissionsAsync();
    locationPermissionGranted = status === "granted";
  }

  if (!locationPermissionGranted) {
    return null;
  }

  const lastKnown = await Location.getLastKnownPositionAsync();
  if (lastKnown?.coords) {
    return {
      lat: lastKnown.coords.latitude,
      lng: lastKnown.coords.longitude,
    };
  }

  const current = await Location.getCurrentPositionAsync({
    accuracy: Location.Accuracy.Balanced,
  });

  return {
    lat: current.coords.latitude,
    lng: current.coords.longitude,
  };
}
