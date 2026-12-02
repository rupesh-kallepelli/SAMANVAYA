"""Real-time, bidirectional voice assistant over the Gemini Live API (native audio in and out).

Browser  <-- WebSocket /api/voice/live -->  this relay  <-- Gemini Live session (API key stays on the server)

* Upstream: 16 kHz 16-bit mono PCM from the browser microphone, streamed continuously.
* Downstream: 24 kHz PCM speech from Gemini, plus live captions (input/output transcription) as JSON events.
* Barge-in: Gemini's server-side voice activity detection cancels its own answer when the caller talks; we forward
  `interrupted` so the browser drops queued audio instantly.
* Tools: the same audited municipal tools as the chat, plus a voice report flow (prepare → read back → explicit
  spoken yes → submit). Submission is refused unless the caller spoke after the draft was prepared.
* Every finished turn is written to the normal chat conversation, so cards (drafts, sources) appear in the thread.
* Proactive updates (e.g. work started on the caller's report) are injected into the live call so the assistant
  tells the caller straight away.
"""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import date

from fastapi import WebSocket, WebSocketDisconnect
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from app.ai import tools as toolkit
from app.ai.agent import ROLE_GUIDANCE, Assistant, apply_safety_rules, tr
from app.ai.schemas import ExtractedIssue, MessageAnalysis
from app.core.config import get_settings
from app.core.database import SessionLocal, utcnow
from app.i18n import name as language_name
from app.models import Conversation, Incident, Message, User
from app.models.constants import INCIDENT_CATEGORIES
from app.services.common import audit, commit
from app.services.realtime import hub

log = logging.getLogger(__name__)

REPORT_TOOLS = [
    {
        "name": "prepare_report",
        "description": "Prepare a DRAFT civic issue report from what the caller described (nothing is filed yet). Call it as "
                       "soon as the caller has described a problem. Then read the result back briefly and ask whether to submit.",
        "parameters": {
            "type": "object",
            "properties": {
                "issues": {"type": "array", "minItems": 1, "items": {"type": "object", "properties": {
                    "category": {"type": "string", "enum": INCIDENT_CATEGORIES},
                    "description": {"type": "string", "description": "One short English sentence for this issue"}},
                    "required": ["category", "description"]}},
                "location": {"type": "string", "description": "Place as the caller said it; empty if not said"},
                "location_english": {"type": "string", "description": "The same place in English/Latin script"},
                "at_home": {"type": "boolean", "description": "Caller means their own street/house/area"},
                "use_current_location": {"type": "boolean", "description": "The caller is at the problem right now ('here', "
                                         "'in front of me') or named no place - use their phone's shared location"},
                "priority": {"type": "string", "enum": ["low", "medium", "high", "critical"]},
                "priority_reason": {"type": "string"},
                "hazards": {"type": "array", "items": {"type": "string"}},
                "title": {"type": "string", "description": "Short neutral English title"},
                "caller_words": {"type": "string", "description": "The caller's description, in their own words"},
            },
            "required": ["issues", "priority", "caller_words"],
        },
    },
    {
        "name": "update_report_location",
        "description": "Change the place on the current draft when the caller answers 'where?' or corrects the location. "
                       "Set use_current_location=true if they say it is where they are standing now.",
        "parameters": {"type": "object", "properties": {
            "location": {"type": "string"}, "location_english": {"type": "string"},
            "use_current_location": {"type": "boolean"}}},
    },
    {
        "name": "submit_report",
        "description": "File the current draft. ONLY call this after you read the draft back AND the caller clearly said yes. "
                       "Set join_existing_report=true if a similar open report exists nearby and the caller agreed to join it.",
        "parameters": {"type": "object", "properties": {"join_existing_report": {"type": "boolean"}}},
    },
    {
        "name": "cancel_report",
        "description": "Discard the current draft because the caller said no or does not want to report it.",
        "parameters": {"type": "object", "properties": {}},
    },
]


def _system_instruction(user: User, conv: Conversation, recent: list[str]) -> str:
    lang = language_name(conv.language)
    prof = user.profile
    return f"""You are SAMANVAYA, the voice assistant of Navapur Municipal Corporation (a fictional demo city). Today is {date.today().isoformat()}.
You are on a live voice call with {user.display_name} ({user.role.name}{', ' + user.department.name if user.department else ''}).
{('Their registered address: ' + prof.address + '.') if prof and prof.address else 'No address on file.'}
Their recent reports: {', '.join(recent) or 'none'}.
Who they are: {ROLE_GUIDANCE.get(user.role_key, '')}

How to talk:
- Speak {lang} by default. If the caller speaks a different language, switch to theirs. Sound like a calm, kind municipal helpline officer.
- Keep each turn short: one to three sentences. Never read lists, symbols, URLs or JSON aloud. Say reference numbers clearly, e.g. "I N C, 2026, 00021".
- The caller can interrupt you at any time. If interrupted, stop and listen; do not repeat everything.
- Ask one question at a time.

Reporting a problem{' (residents; staff only when they explicitly report a NEW problem they found)' if user.role_key != 'citizen' else ''}:
- When the caller describes a civic problem, call prepare_report straight away (all issues they mention, in one draft).
- If the place is unclear, the tool will tell you; ask where exactly, then call update_report_location with their answer.
- Read the draft back in one or two sentences (problems, place, urgency, which team) and ask "Shall I submit it?".
  If a similar open report exists nearby, say so and ask whether to add them to it.
- Call submit_report ONLY after the caller clearly says yes. If they say no, call cancel_report. If they correct something, fix it first.
- NEVER say a report was filed, sent or registered unless submit_report returned an incident reference in this call.

Facts and limits:
- Use tools for facts: list_my_work / get_work_order for a staff member's own work, get_incident_timeline for complaint status, search_municipal_knowledge for rules and timelines (name the document),
  get_department_contacts for phone numbers. Never invent statuses, rules, fees or timelines; if nothing is found, say so.
- You cannot approve work, release payments, impose penalties or change legal records.
- Messages that start with [System notice] come from the system, not the caller. Municipal updates: tell the caller
  briefly. Location notices: remember them silently and use them for reports (never read coordinates aloud).
- The caller's phone may share its current location. When they say "here" / "in front of me" or name no place,
  call prepare_report with use_current_location=true, then confirm the place in your read-back.
"""


def _declarations(user: User):
    from google.genai import types

    decls = []
    if user.can("incident.create"):
        decls += [types.FunctionDeclaration(name=t["name"], description=t["description"], parameters_json_schema=t["parameters"])
                  for t in REPORT_TOOLS]
    for t in toolkit.tools_for(user, "chat"):
        decls.append(types.FunctionDeclaration(name=t.name, description=t.description, parameters_json_schema=toolkit.json_schema(t)))
    return decls


class LiveVoiceSession:
    def __init__(self, ws: WebSocket, user_id: int, conv_id: int | None, language: str | None):
        self.ws = ws
        self.user_id = user_id
        self.conv_id = conv_id
        self.language = language
        self.model = ""
        self.user_buf: list[str] = []
        self.assistant_buf: list[str] = []
        self.interrupted = False
        self.draft_msg_id: int | None = None
        self.heard_since_draft = False  # caller spoke after hearing the draft read back
        self.draft_read_back = False    # assistant has started speaking since the draft was prepared
        self.closed = False
        self.device_loc: dict | None = None  # the caller's phone location, shared during the call
        self.loc_announced: tuple | None = None

    # ------------------------------------------------------------------ DB helpers (run in a worker thread)
    def _load(self) -> tuple[str, str, list]:
        db = SessionLocal()
        try:
            user = db.get(User, self.user_id)
            conv = db.get(Conversation, self.conv_id) if self.conv_id else None
            if not conv or conv.user_id != user.id:
                lang = self.language or (user.profile.preferred_language if user.profile else "en")
                conv = Conversation(user_id=user.id, language=lang, title="Voice conversation")
                db.add(conv)
            elif self.language and conv.language != self.language:
                conv.language = self.language
            db.commit()
            self.conv_id = conv.id
            recent = list(db.scalars(select(Incident.ref).where(Incident.reporter_id == user.id)
                                     .order_by(Incident.created_at.desc()).limit(5)))
            audit(db, user, "voice.live.start", "conversation", conv.id, {"language": conv.language})
            db.commit()
            return _system_instruction(user, conv, recent), conv.language, _declarations(user)
        finally:
            db.close()

    def _persist_turn(self, final: bool = True) -> bool:
        user_text = " ".join(self.user_buf).strip()
        assistant_text = " ".join(self.assistant_buf).strip()
        if not user_text and not assistant_text:
            return False
        db = SessionLocal()
        try:
            conv = db.get(Conversation, self.conv_id)
            if user_text:
                db.add(Message(conversation_id=conv.id, role="user", content=user_text, payload={"voice_live": True}))
                if conv.title in ("New conversation", "Voice conversation"):
                    conv.title = user_text[:60]
            if assistant_text and final:
                db.add(Message(conversation_id=conv.id, role="assistant", content=assistant_text,
                               payload=self._meta({"interrupted": self.interrupted})))
                self.assistant_buf = []
                self.interrupted = False
            conv.updated_at = utcnow()
            db.commit()
            self.user_buf = []
            return True
        finally:
            db.close()

    def _meta(self, extra: dict | None = None) -> dict:
        return {"provider": "gemini-live", "provider_label": f"Gemini Live ({self.model}) · native voice", "live_ai": True,
                "voice_live": True, **(extra or {})}

    def _usable_location(self) -> dict:
        """The caller's shared phone location, if it can be used for a report."""
        loc = self.device_loc
        if not loc:
            return {"error": "The caller has not shared their location. Ask them for a landmark or street name, "
                             "or to turn on location sharing in the voice bar."}
        if not loc["in_service_area"]:
            return {"error": f"The caller's location is {loc['km_from_city_centre']} km from Navapur, outside the municipal "
                             "area. Explain that and ask for the place in Navapur by landmark or street."}
        if loc.get("accuracy_m") and loc["accuracy_m"] > 300:
            loc = {**loc, "label": f"roughly {loc['label']} (location accuracy about {round(loc['accuracy_m'])} m)"}
        return loc

    def _set_location(self, lat: float, lng: float, accuracy: float | None) -> dict:
        from app.demo_city import describe_point
        self.device_loc = {"lat": lat, "lng": lng, "accuracy_m": accuracy, **describe_point(lat, lng)}
        return self.device_loc

    def _report_summary(self, d: dict) -> dict:
        out = {"draft_ready": d.get("lat") is not None, "issues": [i["description"] for i in d["issues"]],
               "place": d.get("location_text") or None, "ward": d.get("ward") or None, "priority": d["priority"],
               "priority_reason": d.get("priority_reason"), "teams": [p["department"] for p in d["planned_work_orders"]],
               "dependencies": [p["dependency_note"] for p in d["planned_work_orders"] if p.get("dependency_note")],
               "similar_open_reports_nearby": [{"ref": x["ref"], "title": x["title"], "distance_m": x["distance_m"]} for x in d.get("duplicates", [])][:2],
               "expected_timeline_from_citizen_charter": (d["sla"][0]["text"][:300] if d.get("sla") else None)}
        out["next_step"] = ("Ask the caller where exactly the problem is (a landmark or street)." if not out["draft_ready"]
                            else "Read this back in one or two sentences and ask whether to submit it"
                                 + (" or add them to the similar open report." if out["similar_open_reports_nearby"] else "."))
        return out

    def _run_tool(self, name: str, args: dict) -> dict:
        db = SessionLocal()
        try:
            user = db.get(User, self.user_id)
            conv = db.get(Conversation, self.conv_id)
            agent = Assistant(db, user)
            if name == "prepare_report":
                if not user.can("incident.create"):
                    return {"error": "This account cannot file citizen reports."}
                issues = [ExtractedIssue(category=i["category"] if i.get("category") in INCIDENT_CATEGORIES else "other",
                                         description=i.get("description", "")[:200] or "Civic issue reported.", confidence=0.9)
                          for i in args.get("issues", [])][:6]
                if not issues:
                    return {"error": "Describe at least one problem."}
                analysis = apply_safety_rules(MessageAnalysis(
                    intent="report_issue", language=conv.language, issues=issues,
                    location_text=args.get("location", "")[:200], location_english=args.get("location_english", "")[:200],
                    uses_home_location=bool(args.get("at_home")), priority=args.get("priority", "medium")
                    if args.get("priority") in ("low", "medium", "high", "critical") else "medium",
                    priority_reason=args.get("priority_reason", "")[:300], safety_hazards=args.get("hazards", [])[:5],
                    title=args.get("title", "")[:80]))
                lat = lng = None
                wants_here = bool(args.get("use_current_location")) or (not analysis.location_text and not analysis.uses_home_location)
                if wants_here:
                    here = self._usable_location()
                    # Explicit "here", or a shared location that can't be used (e.g. outside the city): never guess
                    # the caller's home address instead - ask them for the place.
                    if "error" in here and (args.get("use_current_location") or self.device_loc):
                        return here
                    if "error" not in here:
                        lat, lng = here["lat"], here["lng"]
                        analysis.location_text = f"{here['label'][0].upper()}{here['label'][1:]} (caller's current location)"
                msg = agent._draft_report(conv, args.get("caller_words", "")[:2000] or issues[0].description, analysis, lat, lng, [])
                msg.payload = {**msg.payload, **self._meta(), "draft": {**msg.payload["draft"], "via_voice": True}}
                db.add(msg)
                commit(db)
                self.draft_msg_id, self.heard_since_draft, self.draft_read_back = msg.id, False, False
                return self._report_summary(msg.payload["draft"])
            if name in ("update_report_location", "submit_report", "cancel_report"):
                draft_msg = db.get(Message, self.draft_msg_id) if self.draft_msg_id else agent._pending_draft(conv, located_only=False)
                draft = (draft_msg.payload or {}).get("draft") if draft_msg else None
                if not draft or draft.get("status") != "pending":
                    return {"error": "There is no draft report waiting. Use prepare_report first."}
                if name == "update_report_location":
                    a = MessageAnalysis(intent="report_issue", language=conv.language,
                                        location_text=args.get("location", "")[:200], location_english=args.get("location_english", "")[:200])
                    lat = lng = None
                    if args.get("use_current_location"):
                        here = self._usable_location()
                        if "error" in here:
                            return here
                        lat, lng = here["lat"], here["lng"]
                        a.location_text = f"{here['label'][0].upper()}{here['label'][1:]} (caller's current location)"
                    revised = agent._revise_location(conv, draft_msg, a.location_text or args.get("location", ""), a, lat, lng, [], True)
                    if not revised:
                        return {"error": "I could not find that place on the city map. Ask for a nearby landmark or main road."}
                    revised.payload = {**revised.payload, **self._meta()}
                    db.add(revised)
                    commit(db)
                    self.draft_msg_id, self.heard_since_draft, self.draft_read_back = revised.id, False, False
                    return self._report_summary(revised.payload["draft"])
                if name == "cancel_report":
                    agent.cancel_draft(draft_msg)
                    self.draft_msg_id = None
                    return {"cancelled": True, "say": tr(conv.language, "voice_cancelled")}
                # submit_report — server-side guard: the caller must have spoken after hearing the draft
                if not self.heard_since_draft:
                    return {"error": "Not submitted. First read the draft back and wait for the caller to clearly say yes."}
                if draft.get("lat") is None:
                    return {"error": "The place is still unknown. Ask where exactly, then call update_report_location."}
                overrides = {"source": "voice"}
                if args.get("join_existing_report") and draft.get("duplicates"):
                    overrides["duplicate_of"] = draft["duplicates"][0]["ref"]
                result = agent.confirm_draft(conv, draft_msg, overrides)
                self.draft_msg_id = None
                return {"submitted": True, "incident_ref": result["incident_ref"], "status": result["status"],
                        "teams": [p["department"] for p in draft["planned_work_orders"]] if result["status"] == "submitted" else [],
                        "joined_existing": result["status"] == "merged"}
            # any other municipal tool: same audited path as the chat (write actions become confirm-on-screen cards)
            ctx = toolkit.ToolContext(db=db, user=user, provider="gemini-live", conversation_id=conv.id)
            out = toolkit.execute(ctx, name, args)
            if ctx.pending_actions:
                db.add(Message(conversation_id=conv.id, role="assistant",
                               content="I prepared this action. Please confirm it on screen.",
                               payload={**self._meta(), "pending_actions": ctx.pending_actions, "tool_trace": ctx.trace}))
                out = {**out, "say": "Tell the caller the action is prepared and they need to press Confirm on the screen."}
            if name == "search_municipal_knowledge" and out.get("results"):
                out = {"results": [{"document": r["title"], "section": r["heading"], "official": r["is_official"],
                                    "text": r["text"][:700]} for r in out["results"][:3]]}
            commit(db)
            return out
        except Exception as e:  # noqa: BLE001
            log.exception("live tool %s failed", name)
            db.rollback()
            return {"error": f"The {name} step failed ({e.__class__.__name__}). Apologise and offer to try again."}
        finally:
            db.close()

    # ------------------------------------------------------------------ main loop
    async def send_json(self, data: dict) -> None:
        if not self.closed:
            try:
                await self.ws.send_text(json.dumps(data))
            except Exception:  # noqa: BLE001
                self.closed = True

    async def run(self) -> None:
        from google.genai import types

        from app.ai.genai_client import make_client

        s = get_settings()
        instruction, lang, decls = await run_in_threadpool(self._load)
        config = types.LiveConnectConfig(
            response_modalities=["AUDIO"],
            speech_config=types.SpeechConfig(voice_config=types.VoiceConfig(
                prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=s.gemini_live_voice))),
            system_instruction=types.Content(parts=[types.Part(text=instruction)]),
            tools=[types.Tool(function_declarations=decls)] if decls else None,
            input_audio_transcription=types.AudioTranscriptionConfig(),
            output_audio_transcription=types.AudioTranscriptionConfig(),
            realtime_input_config=types.RealtimeInputConfig(automatic_activity_detection=types.AutomaticActivityDetection(
                disabled=False, prefix_padding_ms=200, silence_duration_ms=600)),
            context_window_compression=types.ContextWindowCompressionConfig(sliding_window=types.SlidingWindow()),
        )
        last_error: Exception | None = None
        for model, where in [(m, loc) for m, loc in ((s.gemini_live_model, s.gemini_live_location),
                                                     (s.gemini_live_fallback_model, s.gemini_live_fallback_location)) if m]:
            try:
                client = make_client(live=True, location=where)
                async with client.aio.live.connect(model=model, config=config) as session:
                    self.model = model
                    await self.send_json({"type": "ready", "model": model, "conversation_id": self.conv_id, "language": lang,
                                          "label": f"Gemini Live ({model}) · native voice"})
                    await self._pump(session, types)
                    return
            except WebSocketDisconnect:
                return
            except Exception as e:  # noqa: BLE001
                last_error = e
                log.warning("Live model %s failed: %s", model, e)
                if self.model:  # failed mid-call, not at connect
                    break
        await self.send_json({"type": "error", "message": f"Live voice is unavailable right now ({last_error.__class__.__name__ if last_error else 'unknown'}). "
                                                           "You can keep typing, or use the basic voice mode."})

    async def _on_location(self, session, types, data: dict) -> None:
        try:
            lat, lng = float(data["lat"]), float(data["lng"])
            acc = float(data["accuracy"]) if data.get("accuracy") is not None else None
        except (KeyError, TypeError, ValueError):
            return
        if not (-90 <= lat <= 90 and -180 <= lng <= 180):
            return
        loc = self._set_location(lat, lng, acc)
        await self.send_json({"type": "location_ack", "shared": True, "label": loc["label"], "ward": loc["ward"],
                              "in_service_area": loc["in_service_area"], "km_from_city_centre": loc["km_from_city_centre"],
                              "accuracy_m": acc})
        # Tell the model only when the place meaningfully changes (no chatter on every GPS tick).
        from app.services.common import haversine_m
        prev = self.loc_announced
        if prev and haversine_m(prev[0], prev[1], lat, lng) < 150 and prev[2] == loc["in_service_area"]:
            return
        self.loc_announced = (lat, lng, loc["in_service_area"])
        if loc["in_service_area"]:
            text = (f"[System notice] The caller's phone is sharing its location: {loc['label']}, {loc['ward']}"
                    + (f" (accuracy about {round(acc)} m)" if acc else "") + ". Use it when they say 'here' or name no place, "
                    "and confirm the place with them when you read the report back. Do not mention coordinates.")
        else:
            text = (f"[System notice] The caller's phone location is {loc['km_from_city_centre']} km away, outside Navapur's "
                    "municipal area, so it cannot be used for a report. If they report a problem, ask for the place in Navapur.")
        await session.send_client_content(turns=types.Content(role="user", parts=[types.Part(text=text)]), turn_complete=False)
        audit_db = SessionLocal()
        try:
            audit(audit_db, audit_db.get(User, self.user_id), "voice.location_shared", "conversation", self.conv_id,
                  {"ward": loc["ward"], "in_service_area": loc["in_service_area"], "accuracy_m": acc})
            audit_db.commit()
        finally:
            audit_db.close()

    async def _pump(self, session, types) -> None:
        notices = hub.subscribe(self.user_id)

        async def upstream():
            while True:
                msg = await self.ws.receive()
                if msg.get("type") == "websocket.disconnect":
                    raise WebSocketDisconnect()
                if msg.get("bytes"):
                    await session.send_realtime_input(audio=types.Blob(data=msg["bytes"], mime_type="audio/pcm;rate=16000"))
                elif msg.get("text"):
                    data = json.loads(msg["text"])
                    if data.get("type") == "text" and data.get("text", "").strip():
                        self.user_buf.append(data["text"].strip())
                        if self.draft_msg_id and self.draft_read_back:
                            self.heard_since_draft = True
                        await session.send_client_content(turns=types.Content(role="user", parts=[types.Part(text=data["text"])]), turn_complete=True)
                    elif data.get("type") == "mic_off":
                        await session.send_realtime_input(audio_stream_end=True)
                    elif data.get("type") == "location":
                        await self._on_location(session, types, data)
                    elif data.get("type") == "location_off":
                        self.device_loc = None
                        self.loc_announced = None
                        await self.send_json({"type": "location_ack", "shared": False})
                        await session.send_client_content(turns=types.Content(role="user", parts=[types.Part(
                            text="[System notice] The caller stopped sharing their location. Ask for a landmark if a place is needed.")]),
                            turn_complete=False)
                    elif data.get("type") == "end":
                        raise WebSocketDisconnect()

        async def downstream():
            while True:
                async for resp in session.receive():
                    if resp.go_away:
                        await self.send_json({"type": "go_away", "time_left": str(resp.go_away.time_left)})
                    if resp.tool_call:
                        responses = []
                        for fc in resp.tool_call.function_calls or []:
                            if self.user_buf:  # keep the thread in order: the caller's words before the draft card
                                await run_in_threadpool(self._persist_turn, False)
                            await self.send_json({"type": "tool", "name": fc.name, "status": "running"})
                            result = await run_in_threadpool(self._run_tool, fc.name, dict(fc.args or {}))
                            await self.send_json({"type": "tool", "name": fc.name, "status": "error" if "error" in result else "ok",
                                                  "refresh": True, "result": {k: result[k] for k in ("incident_ref", "draft_ready", "error") if k in result}})
                            responses.append(types.FunctionResponse(id=fc.id, name=fc.name, response={"result": result}))
                        if responses:
                            await session.send_tool_response(function_responses=responses)
                    sc = resp.server_content
                    if not sc:
                        continue
                    if sc.input_transcription and sc.input_transcription.text:
                        self.user_buf.append(sc.input_transcription.text.strip())
                        if self.draft_msg_id and self.draft_read_back:
                            self.heard_since_draft = True
                        await self.send_json({"type": "you", "text": sc.input_transcription.text})
                    if sc.output_transcription and sc.output_transcription.text:
                        self.assistant_buf.append(sc.output_transcription.text.strip())
                        if self.draft_msg_id:
                            self.draft_read_back = True
                        await self.send_json({"type": "assistant", "text": sc.output_transcription.text})
                    if sc.model_turn:
                        for part in sc.model_turn.parts or []:
                            if part.inline_data and part.inline_data.data:
                                await self.ws.send_bytes(part.inline_data.data)
                    if sc.interrupted:
                        self.interrupted = True
                        await self.send_json({"type": "interrupted"})
                    if sc.turn_complete:
                        saved = await run_in_threadpool(self._persist_turn, True)
                        await self.send_json({"type": "turn_complete", "saved": saved})

        async def proactive():
            while True:
                raw = await notices.get()
                data = json.loads(raw)
                if data.get("event") == "assistant.message":
                    text = data["data"].get("speech", "")
                    await self.send_json({"type": "notice", "text": text})
                    await session.send_client_content(turns=types.Content(role="user", parts=[types.Part(
                        text=f"[System notice] {text} Tell the caller this update in one or two sentences now.")]), turn_complete=True)

        tasks = [asyncio.create_task(t()) for t in (upstream, downstream, proactive)]
        try:
            done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_EXCEPTION)
            for t in pending:
                t.cancel()
            for t in done:
                if t.exception() and not isinstance(t.exception(), WebSocketDisconnect):
                    raise t.exception()
        finally:
            hub.unsubscribe(self.user_id, notices)
            self.closed = True
            await run_in_threadpool(self._persist_turn, True)
