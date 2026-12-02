# SAMANVAYA · समन्वय

**One City. One Connected Intelligence.**

SAMANVAYA is a municipal coordination platform. It connects citizens, field employees, departments, contractors,
external authorities and infrastructure through one shared, audited intelligence layer built on Google Gemini.
A problem reported once reaches every team that has to act on it, and everyone can watch it get fixed.

> Everything in this repository describes the fictional demo city **Navapur**. All people, places, phone numbers,
> documents, sensor readings and records are invented, and the UI marks them as demo or simulated.

## Quick start (no Docker, no Gemini key needed)

Prerequisites: Python 3.11+, Node 20+, and optionally [uv](https://docs.astral.sh/uv/).

```powershell
scripts\setup.ps1
```
```powershell
scripts\start.ps1
```

Then open **http://localhost:5173** and click any demo user. Every demo account uses the password `demo1234`.
On macOS or Linux, use `scripts/setup.sh`.

To use real Gemini, set `GEMINI_API_KEY` (in `.env`, or as an environment variable) and restart the backend. If the default model is overloaded or retired for your key, it falls back through `GEMINI_FALLBACK_MODELS`. The header bar and
every assistant reply show which engine produced the answer: Gemini, or the deterministic demo mode.

Full stack with PostgreSQL + PostGIS: `docker compose up --build`, then open http://localhost:8080.

## The 5-minute judge walkthrough

| # | Sign in as | Do this |
|---|---|---|
| 1 | **Asha Reddy** (citizen) | Assistant → *"There is heavy waterlogging near my street. The drainage is blocked and the streetlight is not working."* (type it, or tap the mic). Review what was understood, then **Submit report**. |
| 2 | **Meena Joshi** (drainage supervisor) | The new work order appears under *Incoming*. Open it → **Assign team** → Ravi Kumar. |
| 3 | **Arjun Nair** (street-lighting supervisor) | Do the same for the streetlight work order → Imran Khan. Note the cross-department dependency: electrical work should follow drain clearing. |
| 4 | **Ravi Kumar / Imran Khan** (field) | My tasks → Accept → Start work → Upload photo (samples are in `docs/demo-assets/`) → Request verification. |
| 5 | **Meena / Arjun** | Approvals → check the photo → **Verify and close**. When both are verified, the parent incident resolves and Asha gets one consolidated update. |
| 6 | **Farah Ali** (command centre) | See the lifecycle, workload, alerts, map and dependencies. Click **Situation summary**. Try **Simulate sensor**. |
| 7 | **Asha** | Ask *"What is the status of INC-2026-00021?"* The answer is grounded in the incident timeline (open "how I got this" to see the tool calls). Rate the service. |

Also worth a look: **Vikram Rao / Neha Kulkarni** → Administration (permission matrix, approval rules, audit log,
AI tool-call log, integrations). **Kiran Patel** → contractor portal.

## What's inside

```
backend/     FastAPI · SQLAlchemy 2 · Alembic · Pydantic   (app/ai, app/routes, app/services, app/models, tests/)
frontend/    React 19 · TypeScript · Vite · Tailwind v4 · TanStack Query · React Router · Leaflet  (e2e/ = Playwright)
database/    knowledge/ — the fictional municipal documents indexed for RAG
docs/        IMPLEMENTATION_PLAN · ARCHITECTURE · PROJECT_STATUS · DEPLOYMENT · demo-assets/
scripts/     setup / start / reset-demo
tests/       index of all test suites
```

* **Six directions** of interaction: citizen ↔ municipality, employee ↔ municipality, department ↔ department,
  contractor ↔ municipality, municipality ↔ external authorities (simulated), infrastructure ↔ operations (assets, sensors).
* **Eight roles**, each with its own navigation, dashboard, permissions and notifications, all enforced server side.
* **Gemini as an operational layer**: multilingual intent and issue extraction, priority with reasons, tool calling over
  13 controlled backend functions, grounded Q&A with citations, and situation summaries. It cannot run SQL, bypass
  permissions, or approve anything. Records are created only after a human confirms.
* **Realtime**: WebSocket push, so each role's screens update as the work moves.
* **All everyday municipal issues** — 29 types across drains, lights, roads, water, sewers, waste, health and animals,
  parks, buildings and encroachment — routed to 9 departments; traffic signals and power cuts are forwarded to the
  right authority and tracked. 11 citizen services (certificates, property tax, licences, connections…).
* **23 languages** (English + all 22 scheduled languages of India).
* **Real-time voice assistant on Gemini Live** (native audio both ways): tap the waveform button in the chat or "Talk on
  a call", speak naturally, interrupt it any time, confirm a report by saying yes. It looks things up and drafts
  reports while you talk, uses your phone's location when you say "here" (you can switch it off), the cards appear in the
  chat, and it tells you mid-call when your report changes. Staff get a role-aware assistant that reads out their own work.
  Needs a Gemini key; without one a basic browser-speech mode is used (labelled).

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the design, [docs/PROJECT_STATUS.md](docs/PROJECT_STATUS.md)
for what is done and the known limitations, and [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for free-first hosting options.

## Tests

```powershell
cd backend; .\.venv\Scripts\python -m pytest -q
```
```powershell
cd frontend; npx vitest run
```
```powershell
cd frontend; npx playwright test --config e2e/playwright.config.ts
```

The Playwright suite drives the full judge flow through the real UI. It needs both servers running on a freshly reset
seed (`scripts\reset-demo.ps1`), and uses your locally installed Chrome.
