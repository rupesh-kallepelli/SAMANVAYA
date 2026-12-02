# Architecture

```
 Browser (React, role-based UI) ──REST /api──►  FastAPI routes ──► services (business rules, RBAC, audit)
        ▲    ▲                                       │                     │
        │    └──── WebSocket /api/ws ◄── realtime hub ┘                     ▼
        │                                                         SQLAlchemy models ─► SQLite | PostgreSQL/PostGIS
        │                                                                 ▲
        └── assistant ──► ai/agent.py ──► ai/provider.py (Gemini | Demo)  │
                                   └────► ai/tools.py (13 tools) ──────────┘  (same services, same permission checks)
```

## Layers

| Layer | Location | Notes |
|---|---|---|
| Routes | `backend/app/routes/` | Thin. Pydantic input validation, `require(...)` permission dependencies. |
| Services | `backend/app/services/` | The only place state changes. `access.py` scopes every read; `work_orders.py` holds the lifecycle state machine; `incidents.py` handles duplicate detection, routing and status roll-up. |
| Models | `backend/app/models/` | 31 tables with FKs, indexes, CHECK constraints for every status/enum, and timestamps. Migration `alembic/versions/0001_initial_schema.py`. |
| AI provider | `backend/app/ai/provider.py` | `AIProvider` interface. `GeminiProvider` (google-genai SDK; model from `GEMINI_MODEL`, so no single model version is hard-coded) and `DemoProvider` (deterministic rules). Each call: 15 s timeout, one attempt per model, then the next model in `GEMINI_FALLBACK_MODELS` (failed models cool down for 5 min), then demo mode with a visible note. A server-side safety floor (`apply_safety_rules`) stops hazardous combinations being under-rated by any model. |
| AI tools | `backend/app/ai/tools.py` | Pydantic schema → role gate → validation → (pending confirmation for writes in chat) → savepoint → handler → `ai_tool_logs`. Tools call the same services as the REST API, so the AI has no extra powers. |
| Agent | `backend/app/ai/agent.py` | Report intents: extraction → `check_existing_incidents`, `get_nearby_assets`, `search_municipal_knowledge` → draft → human confirm → `create_incident` + `create_work_order` × N. Questions: function-calling loop with role-filtered tools. |
| Knowledge (RAG) | `backend/app/services/knowledge.py` | Upload (txt/md/pdf) → heading-aware chunking → BM25 retrieval filtered by visibility (public / staff / department). Answers cite the document and mark official vs guidance. |
| Frontend | `frontend/src/` | `components/ui.tsx` is a small accessible component kit (dialog with focus return and Esc, tabs, toasts, labelled fields). `pages/` is grouped by role. `lib/realtime.ts` invalidates TanStack Query caches on push events. |

## Real-time voice (Gemini Live)

```
Mic ─16 kHz PCM─► AudioWorklet ─► WS /api/voice/live ─► LiveVoiceSession ─► Gemini Live (gemini-3.8-live, v1beta)
Speaker ◄─24 kHz PCM── playback queue ◄──────────────────┘   │  tools: prepare/submit report, timeline, knowledge…
captions / interrupted / tool / turn_complete events ◄─────┘   └─► same services + audit; turns saved to the chat
```
`backend/app/ai/live_voice.py` holds the relay: three tasks (mic → Gemini, Gemini → browser, municipal updates →
Gemini as "[System notice]"). Barge-in is Gemini's server-side VAD (`interrupted`); the browser flushes playback.
Submitting a report is refused unless the caller spoke after the read-back (`heard_since_draft`, set only after the
assistant started speaking, so late captions of the original request can't unlock it). Frontend: `useLiveVoice.ts`.

## Primary workflow (spec Part 7)

1. Citizen speaks (Web Speech API, chosen language) or types.
2. `Provider.analyze` returns a `MessageAnalysis`: intent, every issue, location phrase, home-location flag, priority + reason, hazards.
3. Location is resolved from the device pin, a gazetteer landmark, or the profile address, and the citizen can move the pin.
4. Tools check for duplicates (overlapping category, under 300 m, under 72 h, still open) and nearby assets, and fetch the SLA text from the Citizen Charter.
5. `routing.plan_work_orders` groups categories by responsible department (from the `departments` table) and adds dependency rules (for example, electrical work should follow drain clearing).
6. The citizen confirms (or links to a suggested duplicate). Only then are the parent incident and linked work orders created.
7. Supervisors are notified → assign → workers accept, start, update progress, upload evidence (magic-byte checked, SHA-256 hashed) → request verification (needs evidence).
8. A supervisor approves (human only; no self-approval) → the work order completes → `recompute_incident_status` resolves the parent when all work orders are complete → the citizen gets one consolidated notification.
9. Every step writes a timeline event (public or internal) and an audit row, and pushes realtime events to the stakeholders.

## Security

* JWT bearer auth; PBKDF2-SHA256 passwords; tokens expire.
* RBAC: 28 permissions × 8 roles, editable only by system admins. Every query is record-scoped (`access.py`), so a
  forbidden record returns 404, not its data.
* Uploads: 8 MB cap, type sniffed from content, random storage names, served only through short-lived signed URLs.
* Rate limiting on login and assistant endpoints (in-memory; use a gateway or Redis in production).
* Security headers, sanitised error messages, and no secrets in the frontend. The Gemini key is read by the server only.
* AI guardrails: no SQL, role-filtered tools, human confirmation for every write, no approval or payment tool, and
  every call logged with its arguments, result and status.

## PostGIS

Geo queries use lat/lng columns, a bounding-box prefilter with a composite index, and a haversine refine, so the same
code runs on SQLite and PostgreSQL. With PostGIS enabled (docker-compose ships the `postgis/postgis` image), the next
step is a `geography(Point)` column with a GiST index, swapping `nearby_assets` / `find_duplicates` to `ST_DWithin`.
