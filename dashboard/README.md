# SETRS Dashboard

Control-room dashboard for the SETRS emergency corridor demo.

## Local Development

```bash
npm install
npm run dev
```

Local development uses the Vite proxy in `vite.config.js`, so the backend should be running on:

```text
http://127.0.0.1:8000
```

## Production Hosting

The dashboard is prepared for static hosting on Netlify.

### Required Environment Variable

Create `.env` from `.env.example` and point it at the hosted backend:

```bash
VITE_API_BASE_URL=https://your-backend-production-url.up.railway.app
```

When `VITE_API_BASE_URL` is set:
- the dashboard calls the backend directly
- the local `/api` Vite proxy is bypassed

When `VITE_API_BASE_URL` is not set:
- the dashboard falls back to local `/api/...` requests

## Netlify Deploy

This folder includes `netlify.toml` with:
- build command: `npm run build`
- publish directory: `dist`
- SPA redirect to `index.html`

Netlify setup:

1. Import the `dashboard` folder as a site
2. Build command: `npm run build`
3. Publish directory: `dist`
4. Add environment variable:

```text
VITE_API_BASE_URL=https://your-backend-production-url.up.railway.app
```

## Verify After Deploy

The dashboard should:
- load the map
- fetch `/route`, `/route/progress`, and `/route/traffic` from the Railway backend
- show hospitals, signals, and corridor data without relying on local proxying
