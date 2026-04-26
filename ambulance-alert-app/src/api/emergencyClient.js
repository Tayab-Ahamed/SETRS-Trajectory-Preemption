const BASE_URL = (process.env.EXPO_PUBLIC_API_BASE_URL ?? "http://127.0.0.1:8000").replace(/\/$/, "");

export async function fetchActiveEmergency() {
  try {
    const response = await fetch(`${BASE_URL}/active-emergency`);
    if (!response.ok) {
      throw new Error(`Request failed with status ${response.status}`);
    }
    return await response.json();
  } catch (error) {
    console.log("active-emergency fetch failed", error);
    return null;
  }
}
