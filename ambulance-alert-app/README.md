# Ambulance Alert App

Citizen-side mobile client for the SETRS emergency corridor demo.

This app has one job only:

> alert only the users who are physically inside the active ambulance corridor.

It is intentionally thin. It does not try to be a navigation app, dispatch console, or social product.

## What It Does

The app polls the backend for the currently active emergency corridor, reads the user's location, checks whether the user is inside that corridor, and escalates the alert level based on straight-line distance to the ambulance.

Current behavior:

- stays silent when the user is outside the corridor
- shows a live alert when the user is inside the corridor
- escalates alerts as ambulance proximity increases
- shows a minimal map with user, ambulance, route, and corridor
- resets when the incident changes or clears

## Current Scope

This is a demo-safe MVP, not a production mobile deployment.

Included:

- Expo + React Native app scaffold
- foreground location
- polling-based live emergency feed
- corridor polygon membership check
- Haversine distance alert levels
- alert escalation state control
- simple live map

Not included yet:

- push notifications
- background tracking
- battery optimization
- authentication
- incident history
- multi-incident selection in the app

## How It Works

### App flow

1. Fetch `/active-emergency` from the backend
2. Read current device location
3. Check whether the user point falls inside `corridor_polygon`
4. If outside corridor:
   stay silent
5. If inside corridor:
   compute straight-line distance to `ambulance_position`
6. Convert distance into alert level:
   - `< 200m` -> `URGENT`
   - `< 500m` -> `WARNING`
   - otherwise -> `SOFT`
7. Trigger alert only when:
   - incident changed, or
   - alert level escalated

### Polling behavior

- default polling: every `5s`
- fast polling: every `2s` when the user is inside the corridor

This keeps the demo responsive without overcomplicating the first implementation.

## Backend Contract

The app expects:

- `GET /active-emergency`

Example response:

```json
{
  "status": "ACTIVE",
  "active": true,
  "incident_id": "C5",
  "phase": "EN_ROUTE",
  "corridor_polygon": [[77.6171, 12.9224], [77.6180, 12.9230]],
  "ambulance_position": { "lat": 12.9298, "lng": 77.6209 },
  "route_geometry": [[77.6171, 12.9224], [77.6204, 12.9265]],
  "route_progress": 0.5147,
  "eta_sec": 102,
  "assigned_hospital": {
    "name": "Manipal Hospital Koramangala Clinic",
    "lat": 12.9348,
    "lng": 77.6207
  }
}
```

Important:

- polygon and route coordinates are returned as `[lng, lat]`
- the mobile map converts them into `{ latitude, longitude }`
- `status` is the lifecycle field the app uses
- `eta_sec` is display-only
- distance thresholds drive alert level logic

## Folder Structure

```text
ambulance-alert-app/
  App.js
  app.json
  babel.config.js
  package.json
  src/
    api/
      emergencyClient.js
    components/
      AlertBanner.js
      MapViewComponent.js
    screens/
      HomeScreen.js
    services/
      alertManager.js
      locationService.js
    utils/
      geo.js
```

## File Responsibilities

### `src/api/emergencyClient.js`

- reads `EXPO_PUBLIC_API_BASE_URL`
- fetches `/active-emergency`
- returns parsed JSON or `null` on request failure

### `src/services/locationService.js`

- requests foreground location permission
- returns `{ lat, lng }`

### `src/services/alertManager.js`

- converts distance into alert level
- tracks:
  - `lastIncidentId`
  - `lastAlertLevel`
  - `lastAlertTime`
- prevents repeated alerts on the same level

### `src/utils/geo.js`

- Haversine distance calculation
- point-in-polygon corridor check using Turf
- map coordinate conversion helpers

### `src/components/MapViewComponent.js`

- renders:
  - user marker
  - ambulance marker
  - route polyline
  - corridor polygon

### `src/components/AlertBanner.js`

- renders:
  - `SOFT`
  - `WARNING`
  - `URGENT`
  - `CLEARED`

### `src/screens/HomeScreen.js`

- owns the app loop
- fetches backend state and device location
- decides whether to show alert state
- changes poll rate based on corridor membership

## Installation

From the app folder:

```powershell
cd setrs\ambulance-alert-app
npm install
```

## Configuration

The app reads the backend base URL from:

```powershell
EXPO_PUBLIC_API_BASE_URL
```

Set it before starting Expo:

```powershell
$env:EXPO_PUBLIC_API_BASE_URL="http://<your-lan-ip>:8000"
```

Examples:

```powershell
$env:EXPO_PUBLIC_API_BASE_URL="http://192.168.1.14:8000"
```

Use the same LAN IP that:

- your Android phone can reach, or
- your emulator can reach

Do not leave it as `127.0.0.1` unless you are running the app on the same machine path that can resolve localhost correctly.

## Running the App

```powershell
cd setrs\ambulance-alert-app
$env:EXPO_PUBLIC_API_BASE_URL="http://<your-lan-ip>:8000"
npm start
```

Other scripts:

```powershell
npm run android
npm run ios
npm run web
```

## Backend Requirement

The FastAPI backend must be running at port `8000` and expose `/active-emergency`.

Current backend implementation:

- rotates through curated Bengaluru incident scenarios
- assigns a hospital automatically
- computes route and corridor
- simulates active and cleared phases for app consumption

## Review Checklist

The app is behaving correctly when all of these are true:

- user outside corridor -> no alert
- user inside corridor -> alert appears
- alert escalates from `SOFT` to `WARNING` to `URGENT`
- app does not spam the same alert every poll cycle
- corridor and route draw on the map
- incident clears -> banner changes to `CLEARED`

## Known Limitations

Be explicit about these in review or demo:

- hospital data is simulated
- signal data is simulated
- mobile app uses polling, not FCM
- app uses foreground location, not true background tracking
- no silent-mode override yet
- no OS-level notification delivery yet

## Why The App Is Kept Thin

This project already has a control-room dashboard. The mobile app is the citizen impact layer, not another operations UI.

That is why it only includes:

- spatial filtering
- alert escalation
- visual trust layer

It does not include:

- login
- social features
- profile management
- navigation features
- extra dashboard views

## Next Upgrades

If this MVP is accepted, the next sensible upgrades are:

1. `expo-notifications` for real local/push alert delivery
2. background location updates
3. battery-aware polling/backoff
4. backend-triggered FCM targeting
5. stronger device testing on Android

## Notes For Demo

Best demo positioning:

> This app does not broadcast alerts to everyone. It consumes the live emergency corridor, checks whether the user is physically inside that path, and escalates urgency based on ambulance proximity.

That is the core product story. Keep it there.
