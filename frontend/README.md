# IMedora Frontend

Web application for the IMedora platform. Built with React, TypeScript, Vite and Tailwind CSS. Arabic (right to left) and English.

## Structure

```
src/
├── components/   # Shared, reusable UI components (buttons, tables, modals, etc.)
├── pages/        # Top-level routed views
├── layouts/      # Page shells / layout wrappers (e.g. dashboard layout, auth layout)
├── features/     # Business features, one folder per domain (see below)
├── services/     # API client(s) and integration logic
├── hooks/        # Shared custom hooks
├── utils/        # Generic helper functions
├── types/        # Shared type definitions
├── assets/       # Static assets (images, icons, fonts)
└── config/       # App-level configuration (env access, constants)
public/           # Static public files served as-is
```

## Feature Modules

Each business domain lives in its own folder under `src/features/` so teams can work in parallel with minimal conflicts:

- `auth/` — authentication & authorization
- `devices/` — medical device management
- `maintenance/` — preventive & corrective maintenance
- `tickets/` — maintenance ticketing system
- `analytics/` — analytics & reporting dashboards
- `risk-management/` — device risk identification & assessment
- `quality-assurance/` — QA compliance & KPI tracking
- `ai-assistant/` — AI chatbot / agent UI

Each feature folder is expected to contain its own components, hooks, and services scoped to that domain.

Other domains follow the same layout: `inventory/`, `attachments/`, `notifications/`, `dashboard/`, `technicians/`, `users/`, `settings/`.

## Run locally

Needs Node 22 or later and the backend on `http://127.0.0.1:8000`.

```
npm ci --ignore-scripts
npm run dev        # http://127.0.0.1:5173
```

`npm run build` writes the production app to `dist/`; `npm run preview` serves it on the same address. Both servers forward `/api` to the backend, so the browser sees one origin. See `.env.example` for the two optional settings. A production host must do the same forwarding, and must return `index.html` for unknown paths.

## How it talks to the backend

- `src/services/apiClient.ts` sends every request, adds the access token and reads the backend's error format. `src/services/*.service.ts` hold the endpoints. There is no mock data in the app.
- The token is kept in `sessionStorage`. The backend has no refresh token or logout endpoint: signing out, or a 401, discards the token.
- Roles only decide what is shown. The backend decides what is allowed.
- The AI assistant calls the backend's `/ai/chat` only, never the AI service. Each answer shows its source and the result of the automatic check. Conversations stay in the browser tab and are removed at sign-out.

## Checks

```
npm run typecheck
npm run lint
npm test           # offline tests of the services
```

`tests-live/services.live.mjs` is a read-only check against a running local backend with the demo accounts (credentials come from environment variables, never from a file here).
