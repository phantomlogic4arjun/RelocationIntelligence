# Relocation Intelligence frontend

React + TypeScript + Vite frontend for the Relocation Intelligence project.

## Install and run

From the `frontend` directory:

```bash
npm install
cp .env.example .env
npm run dev
```

Open http://localhost:5173.

The API defaults to `http://localhost:8000`. Override it with `VITE_API_BASE_URL` in `.env`.

## Current backend integration

The location explorer calls the existing `GET /geographies` API. The client accepts either a plain array or common paginated response shapes (`items`, `geographies`, or `results`).

The frontend deliberately does not fabricate indicator values. The data panels are ready for the indicator, assessment, and agent APIs, but those backend endpoints still need to be implemented. Until then, the UI clearly labels those sections as awaiting live API integration.

## Build verification

```bash
npm run typecheck
npm run build
```
