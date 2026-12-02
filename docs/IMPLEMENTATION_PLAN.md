# SAMANVAYA — Implementation Plan

_Written 2026-11-19 after inspecting the development machine._

## Environment findings

| Tool | Found | Consequence |
|---|---|---|
| Node.js 24 / npm 11 / pnpm 10 | yes | Frontend: Vite + React + TypeScript + Tailwind v4 |
| Python 3.11 + uv | yes | Backend: FastAPI in `backend/.venv` managed by uv |
| Docker 29 | installed, daemon **not running** | Postgres/PostGIS offered through `docker-compose.yml`, but not required |
| PostgreSQL client | no | Local default database is SQLite (zero setup); same SQLAlchemy models + Alembic migrations run on Postgres |
| `GEMINI_API_KEY` | not set | App starts in **deterministic demo mode** (clearly labelled in the UI); real Gemini is used automatically when the key is present |

## Architecture decisions

1. **One schema, two databases.** SQLAlchemy 2.0 models + Alembic migrations. `DATABASE_URL` selects SQLite (default) or
   PostgreSQL. Geo queries use lat/lng columns with a haversine distance in the service layer so they work on both;
   PostGIS is documented as an upgrade path (a `geography` column + GiST index) rather than a hard dependency.
2. **AI provider abstraction** (`backend/app/ai/provider.py`). `GeminiProvider` (google-genai SDK, model from
   `GEMINI_MODEL`) and `DemoProvider` (rule-based, deterministic) implement the same interface: structured extraction,
   tool-calling chat, summarisation. The UI always shows which provider produced an answer.
3. **Controlled AI tools** (`backend/app/ai/tools.py`). The 13 named tools are the *only* way the AI touches data. Each
   has a Pydantic input schema, permission check against the calling user, structured result, error handling and a row
   in `ai_tool_logs`. No SQL from the model, no approvals/payments/penalties by the model.
4. **Human confirmation before records are created.** The assistant drafts a report (issues, location, urgency, likely
   duplicates, nearby assets); the citizen confirms; then the validated workflow creates the parent incident and one
   work order per responsible department. Duplicates are only merged after a human says so.
5. **Realtime** through a WebSocket hub that pushes `incident.updated`, `work_order.updated` and `notification.new` to
   the users who are allowed to see them; the frontend invalidates its TanStack Query caches.
6. **RAG** over municipal documents: upload → text extraction (txt/md/pdf) → chunking → BM25 index (pure Python, no
   external service) with visibility filtering (public / staff / department). Answers cite sources and mark
   "Official document" vs "Assistant guidance".
7. **Voice** through the browser Web Speech API (speech-to-text + read-aloud) in the citizen's chosen language, with a
   server transcription endpoint that uses Gemini audio understanding when a key is configured. Gemini Live is documented
   as a next step, not faked.

## Phases (each built, run and verified before the next)

1. Foundation: monorepo, env, design tokens, logo, component kit.
2. Database models + migrations, auth (JWT), roles/permissions, demo accounts, seed data.
3. Command centre + incident management APIs and screens.
4. Department workspace + field workforce flows (assign → accept → start → evidence → verification).
5. Gemini layer + citizen assistant (extraction, tool calls, grounded Q&A).
6. Cross-department orchestration (routing, dependencies, multi-department incidents).
7. Evidence, approvals, audit lifecycle.
8. Voice.
9. Maps, assets, simulated sensors and external-authority integrations.
10. Tests (pytest, vitest, Playwright), security hardening, deployment docs.

Progress is tracked in [PROJECT_STATUS.md](PROJECT_STATUS.md).
