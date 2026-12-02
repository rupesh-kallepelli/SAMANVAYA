# Project status

_Last updated 2026-11-19._

## Completed modules
| Spec part | Status | Notes |
|---|---|---|
| Phase 1: foundation, design system, logo | Done | Warm civic palette from the spec, Source Sans/Serif + Noto Devanagari/Telugu, original "people in coordination" mark, accessible UI kit. |
| Phase 2: database, auth, roles | Done | 31 tables, Alembic migration, JWT, 8 roles × 28 permissions, one-click demo login, citizen self-registration. |
| Phase 3: command centre + incidents | Done | KPIs, workload, escalations, dependencies, alerts, map, activity, AI situation summary; filters for department, category, priority, location, status and date. Full incident lifecycle, duplicate merge, comments with visibility. |
| Phase 4: department + field workforce | Done | Department dashboard, incoming, escalations, team load, approvals, performance, service requests. Mobile-first task inbox; accept/start/pause/resume/obstacle/resources/progress/evidence/verification. |
| Module F: contractor portal | Done | Profile, work orders, milestones (submit → approval), progress, delays, approval history. |
| Phase 5: Gemini + citizen assistant | Done | Provider abstraction, structured extraction, function calling over 13 tools, grounded answers with sources, multilingual replies (en/hi/te templates; other languages through Gemini). |
| Phase 6: cross-department orchestration | Done | Category → department routing from the DB, one work order per department, dependency rules, external authorities modelled (simulated). |
| Phase 7: evidence, approvals, audit | Done | Evidence required for verification, configurable approval rules, no self-approval, full audit log + AI tool log. |
| Phase 8: voice | Done (browser) | Web Speech API speech-to-text in the chosen language + read-aloud; Gemini server transcription endpoint when a key is set. |
| Phase 9: maps, assets, simulated integrations | Done | Leaflet/OSM map, 87 assets, simulated water-level sensors that open or link incidents. |
| Phase 10: tests, security, deployment | Done | See test results; deployment documented, not deployed. |
| Part 6: knowledge system (RAG) | Done | Upload txt/md/pdf, chunk, BM25, permission filter, citations, official vs guidance. |
| Module G: administration | Done | Users, permission matrix, departments, approval rules, escalation policies, services, audit, AI logs, integrations. |

## Languages and two-way voice (added 2026-11-19)
* **23 languages**: English + all 22 languages of the Eighth Schedule (Assamese, Bengali, Bodo, Dogri, Gujarati,
  Hindi, Kannada, Kashmiri, Konkani, Maithili, Malayalam, Manipuri, Marathi, Nepali, Odia, Punjabi, Sanskrit,
  Santali, Sindhi, Tamil, Telugu, Urdu). Single source: `backend/app/i18n.py`. en/hi/te strings are hand-written; the
  other 20 were machine-translated with Gemini by `scripts/translate_locales.py`, validated for keys, placeholders,
  bold markers and script, and are labelled as machine-translated in the UI. Gemini understands and answers in any
  of them (also romanised, e.g. Hinglish); right-to-left scripts (Urdu, Kashmiri, Sindhi) render correctly.
* **Real-time voice assistant on Gemini Live** (`gemini-3.8-live`, native audio in and out, API v1beta): the browser
  streams 16 kHz microphone audio (echo cancellation on) over `/api/voice/live`; the backend relays it to Gemini Live
  (key stays server-side) and streams 24 kHz speech back. Gemini's own voice-activity detection handles barge-in;
  the browser drops queued audio on `interrupted`. The model calls the same audited tools mid-conversation
  (`prepare_report` → read back → `submit_report` only after the caller speaks again, enforced server-side;
  complaint status; official documents). Finished turns are saved into the chat thread, so draft cards appear while
  talking. Available in the chat (waveform button) and the full-screen call. The older browser-speech engine is
  kept only as a labelled fallback when Live is unavailable.
* **Measured (2026-11-19, real speech audio):** reply starts ~1.4 s after the caller stops; interruption detected in
  0.6–0.7 s; English and Hindi reports drafted, read back and filed by a spoken "yes"; a duplicate nearby made the
  assistant ask to join the existing report instead of filing again; a status question after an interruption was
  answered from `get_incident_timeline`; a proactive "work has started" update was spoken mid-call in Hindi.
  Real-browser test (Chrome, simulated microphone) passes: mic → Live → caption → draft card → spoken reply.
* **Agent follow-ups**: answers to "where is it?" and corrections ("no, near the temple") update the same draft;
  "yes"/"no" in any language confirms or cancels it; a server rule forbids claiming an action that no tool performed.
* **Proactive updates**: when a citizen's report starts or is resolved, or staff message them, the assistant posts
  (and in voice mode speaks) an update in the citizen's conversation, in their language, over the WebSocket.

## Municipal coverage, staff assistant and location (added 2026-11-19)
* **29 issue types in 9 areas** (was 11, demo was drainage-heavy): drains/flooding; streetlights and fallen poles; roads,
  footpaths, trees; water supply, contaminated water, sewers, open manholes; garbage, illegal dumping, open burning;
  mosquitoes, stray and dead animals, public toilets, noise, dust/smoke; parks; encroachment, unauthorised construction,
  dangerous buildings, footpath vending; and traffic signals / power cuts. New departments: **Parks & Gardens** and
  **Revenue & Licensing**. Each type has work instructions, a Citizen-Charter timeline and an SOP document
  (6 new official documents). Server safety floor raises open manholes, fallen poles, dangerous buildings and
  contaminated water to at least high priority whatever the AI says.
* **Other authorities**: traffic signals (Traffic Police), power cuts (power utility), and alerts for fallen poles and
  dangerous buildings become tracked **coordination requests** on the incident (citizen told, command centre notified),
  not municipal work orders. The channel to those authorities is simulated.
* **7 more citizen services**: sewer connection, birth/death certificate copies, property tax, trade licence, building
  permission enquiry, pet licence.
* **Staff assistant**: new tools `list_my_work` and `get_work_order`; chat and voice prompts are role-aware, so a field
  employee asking for "my complaints/tasks" hears their assigned work orders (verified live in chat and on a call).
* **Location during calls**: the browser shares the phone's location (with permission, on/off chip); the assistant
  places "here" reports there, confirms it in the read-back, and refuses to use a location outside the city (asks for a
  landmark instead of guessing the home address). Verified live and in real Chrome with simulated GPS.
* Existing databases are upgraded in place with `python -m app.seed` (idempotent reference-data sync; no reset).

## Pending / known limitations (documented, with fallbacks)
* **Live voice languages:** Gemini Live documents 99 languages including Assamese, Bengali, Gujarati, Hindi, Kannada,
  Malayalam, Marathi, Nepali, Odia, Punjabi, Tamil, Telugu and Urdu. Bodo, Dogri, Kashmiri, Konkani, Maithili, Manipuri,
  Sanskrit, Santali and Sindhi are not on that list: the UI and text chat work in them, but spoken quality is unverified.
  Native-audio models choose the spoken language automatically (steered by the system instruction).
* **Echo:** relies on the browser's echo cancellation; on laptops with loud speakers headphones give the cleanest
  barge-in. Not yet tested with a real human microphone on varied hardware.
* **Session limits:** Live audio sessions are capped at ~15 minutes (connection ~10 min, with sliding-window context
  compression enabled); session resumption is not implemented yet — the user turns voice on again.
* **Quota:** the free tier hit 429 on the TTS model during testing; Live minutes are also metered. Check AI Studio quotas.
* The 48 kHz requirement for Chrome's simulated microphone is a test detail (real microphones are fine).
* The Gemini API model listing does not show Live models; availability was confirmed by connecting.
* A few secondary citizen labels are still English (e.g. "Form with photo", the sidebar "Home").
* **Gemini availability varies by model.** Verified live on 2026-11-19 with a real key. `gemini-2.5-flash`
  (the original default) is closed to new API users, and the 3.x Flash models were returning 503/504 under high
  demand. The provider now uses `GEMINI_MODEL` (default `gemini-3.8-flash`), then `GEMINI_FALLBACK_MODELS`, then demo
  mode. Each call has a 15 s timeout and one attempt per model; a failing model is skipped for 5 minutes. The first
  request after startup can take ~15–30 s while overloaded models time out; later requests take 2–10 s.
* **Gemini Live API** (streaming voice) is not implemented. Browser speech recognition plus optional server
  transcription is the fallback.
* **Google ADK** is not used. Orchestration is a small in-house agent loop behind the provider interface, which keeps
  tools, permissions and audit in one place. An ADK adapter can wrap `ai/tools.py`.
* **Escalation timers** are configurable and overdue/blocked work is surfaced, but no background scheduler
  auto-notifies at each level yet.
* **RAG retrieval** is lexical (BM25), not embeddings. It works offline and is deterministic; Gemini embeddings would
  improve recall for paraphrased questions.
* **Staff UI is English-only**; citizen-facing strings are en/hi/te.
* **Uploads use local disk** (see DEPLOYMENT.md for the object-storage next step).
* Rate limiter and realtime hub are in-process (single instance).
* Offline geocoding uses the fictional gazetteer only; free-text addresses outside it need a map pin.

## Live Gemini verification (2026-11-19)
Run through the real API with a Gemini key, using the fallback chain (answered by gemini-3.5-flash-lite /
gemini-3.1-flash-lite while the 3.x Flash models were overloaded):
* English waterlogging report → 3 issues, high priority + safety hazard, profile location, SWD + ELEC with dependency. Confirmed → INC created.
* Status question → `get_incident_timeline` tool call, answer grounded in the work orders, including the dependency.
* Rules question → `search_municipal_knowledge`, cites the Citizen Service Charter, separates "Official document says" from "My suggestion".
* Unknown rule (property-tax penalty) → says it found nothing and does not invent a rate.
* Hindi report → location geocoded via its English rendering, existing duplicate suggested, priority raised by the server safety rule (shown as such).
* Telugu report → road damage routed to Roads.
* Field employee "please start WO-…" → `update_work_status` prepared as a pending action; nothing changed until confirmed.
* Command-centre situation summary generated by Gemini from live figures.

Fixed as a result: hanging requests when a model is overloaded (SDK retries forever → timeouts + fallback chain);
retired default model; AI under-rating hazardous combinations (deterministic server safety floor); non-Latin
locations not geocoding (`location_english`); demo engine quoting irrelevant passages (relevance threshold).

## Known bugs
* None open. Fixed during verification: messages sent before the first conversation existed were dropped; extractive
  answers quoted the wrong sentences; a cramped card layout at mid widths; summary punctuation.

## API status
All routers live under `/api`: auth, incidents, work-orders, approvals, departments, command, map, assets,
notifications, files (signed), simulation, contractors, assistant, knowledge, admin, services, service-requests,
and `ws`. OpenAPI docs are at http://localhost:8000/docs.

## Database migration status
`0001_initial_schema` is applied on startup (`python -m app.seed` runs `alembic upgrade head`). It has been verified on
SQLite. PostgreSQL is configured through docker-compose but was **not run here** because the Docker daemon was not
running on the development machine.

## Test results (2026-11-19)
| Suite | Result |
|---|---|
| Backend pytest (29 tests incl. every-category routing, external coordination, staff work lists, call location rules, live-voice submit guard, voice yes/no, slot filling, proactive updates, 23-language coverage; demo mode for determinism: full 17-step lifecycle, duplicate merge, auth, citizen/department isolation, upload sniffing, AI tool denials and confirmation, RAG visibility, multilingual extraction, simulated sensors, audit) | **13 passed** |
| Frontend Vitest (format, 23-language strings, echo detection) | **5 passed** |
| Playwright real-time voice in real Chrome (simulated mic + GPS → Gemini Live → location chip, captions, draft card, spoken reply) | **1 passed** |
| Live voice with real speech audio (`scripts/voice_test/live_call_test.py`, `live_proactive_test.py`) | report → yes → filed (en, hi); barge-in 0.6–0.7 s; proactive update spoken |
| Playwright judge flow through the real UI (Chrome) | **1 passed** before the voice/language changes; not re-run since (it needs a reset database) |
| TypeScript `tsc -b` + production `vite build` | Clean (bundle warning >500 kB; code-splitting is a nice-to-have) |

## Deployment status
**Deployed 2026-12-02 on Google Cloud: https://samanvaya-348635731675.asia-south1.run.app** (Cloud Run + Cloud SQL
PostgreSQL 16 + Vertex AI Gemini + Cloud Storage, all in Mumbai, project `samanvaya-navapur-6659`). Details and the
reproduce steps are in [DEPLOYMENT.md](DEPLOYMENT.md).

Verified on the public URL: health reports Gemini + PostgreSQL; the web app loads and one-click login works; demo photos
are written to the bucket; live checks over `wss` passed (field employee's work list by chat and by Gemini Live voice,
a citizen voice report placed by GPS near the Hanuman Temple, an out-of-city location refused, one message routed to
Water + Health with a Traffic Police forward). A photo upload through the API landed in the bucket. Not verified on the cloud: a human speaking
into a real microphone. Local run (SQLite, API key) still works unchanged; 29 backend tests pass.
