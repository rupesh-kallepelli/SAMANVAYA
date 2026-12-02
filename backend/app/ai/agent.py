"""SAMANVAYA assistant orchestration.

* Report intents → Gemini extraction → validated tool pipeline → a *draft* the citizen confirms.
* Questions → Gemini function-calling over the controlled tool set → grounded answer with sources.
* Write actions requested in chat are prepared as pending actions and run only after the user confirms.
"""
from __future__ import annotations

import logging
import re
import uuid
from datetime import date

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.ai import tools as toolkit
from app.ai.provider import AIProvider, ToolSpec, fallback_provider, get_provider
from app.ai.schemas import ExtractedIssue, MessageAnalysis
from app.demo_city import geocode, nearest_ward
from app.i18n import assistant_strings, name as language_name
from app.models import Conversation, Incident, Message, User
from app.services import routing
from app.services.common import audit, commit, notify, queue_event, stakeholders, timeline
from app.services.incidents import announce_routing, request_external_coordination

log = logging.getLogger(__name__)

def tr(lang: str, key: str, **kw) -> str:
    strings = assistant_strings()
    en = strings.get("en", {})
    return strings.get(lang, en).get(key, en.get(key, key)).format(**kw)


def spoken(text: str) -> str:
    """Make chat markdown speakable: drop bold markers, bullets and headings."""
    t = text.replace("**", "")
    t = re.sub(r"^[\s•*#-]+", "", t, flags=re.M)
    return re.sub(r"\s*\n+\s*", ". ", t).strip(" .") + "."


ROLE_GUIDANCE = {
    "citizen": "This is a resident. Help them report civic problems, follow their complaints and understand municipal services.",
    "field_employee": (
        "This is a FIELD EMPLOYEE, not a complainant. Their 'complaints', 'tasks', 'jobs' or 'issues' mean the work orders "
        "assigned to them: call list_my_work and read out the most urgent first (reference, what, where, priority, due, "
        "anything it waits for). For one job use get_work_order (instructions, next step). Help with safety rules and SOPs "
        "from search_municipal_knowledge. To change status (accept, start, progress, obstacle, request verification) call "
        "update_work_status / request_approval - these are prepared for them to confirm on screen. Only draft a new citizen-"
        "style report if they explicitly ask to report a new problem they found."),
    "contractor": (
        "This is a CONTRACTOR. Their 'complaints' or 'jobs' mean work orders awarded to their company: use list_my_work and "
        "get_work_order. Help with milestones, delays and inspection requests (request_approval). Payment release is decided "
        "only by officials."),
    "dept_supervisor": (
        "This is a DEPARTMENT SUPERVISOR. 'Complaints' or 'issues' usually means their department's work queue: use "
        "list_my_work (e.g. status 'new' for unassigned, 'blocked', 'overdue', 'awaiting_verification') and "
        "get_department_status. Assignments are prepared for them to confirm. Verifying completed work is done by them on "
        "screen; you cannot approve."),
    "dept_admin": (
        "This is a DEPARTMENT ADMINISTRATOR. Use list_my_work and get_department_status for their department's queue, "
        "escalations and performance questions."),
    "command_operator": (
        "This is a COMMAND-CENTRE OPERATOR. Use list_my_work (city-wide; 'blocked' and 'overdue' are escalations), "
        "get_department_status and get_incident_timeline to brief them on the city situation."),
    "municipal_admin": "This is a MUNICIPAL ADMINISTRATOR. Brief them city-wide using list_my_work, get_department_status and records.",
    "system_admin": "This is a SYSTEM ADMINISTRATOR. Answer platform and records questions using the tools.",
}


def system_prompt(user: User, context: dict) -> str:
    role = user.role.name
    return f"""You are the SAMANVAYA municipal assistant for {context['city']}. Today is {date.today().isoformat()}.
You are speaking with {user.display_name} (role: {role}{', department: ' + user.department.name if user.department else ''}).
Behave like a courteous, practical municipal service representative. Use plain language and short paragraphs.
{ROLE_GUIDANCE.get(user.role_key, '')}
Reply in {language_name(context['language'])} (language code {context['language']}), the language the user chose, unless they clearly write in another language - then reply in theirs.

Rules:
- Use the provided tools to get facts. Never invent incident details, statuses, rules, fees or timelines.
- When you state a rule or timeline, it must come from search_municipal_knowledge results; name the document.
  If nothing relevant is found, say so and suggest contacting the ward office. Never claim your own advice is official policy.
- Clearly separate "Official document says…" from "My suggestion…".
- You can prepare actions (assign, update status, request approval, notify citizen), but the user must confirm them.
  You can never approve requests, release payments, impose penalties or change legal records.
- You cannot file, submit or register a report yourself. A report is filed only when the person presses Submit
  or answers yes to the draft. NEVER say a report or action was registered, sent, assigned or completed unless a
  tool result in this turn returned it (with its reference number). If they want to report something, ask them to
  describe the problem and place so a draft can be prepared.
- Only discuss records the tools return; if a tool says access is denied, explain politely.
- Do not reveal internal reasoning; give concise explanations with the supporting record references.
Context: recent incidents for this user: {', '.join(context.get('recent_incident_refs') or []) or 'none'}.
""" + ("""This is a live VOICE CALL. Answer in one to three short spoken sentences. No lists, no markdown, no symbols.
Say reference numbers clearly. If the caller interrupts, they will simply ask again.
""" if context.get("voice_call") else "")


PRIORITY_ORDER = ["low", "medium", "high", "critical"]


def apply_safety_rules(a: MessageAnalysis) -> MessageAnalysis:
    """Deterministic server-side floor on AI priority: known hazard combinations are never under-rated."""
    cats = {i.category for i in a.issues}
    floor, reason = None, ""
    if "streetlight" in cats and cats & {"waterlogging", "drainage"}:
        floor, reason = "high", "Standing water on an unlit street at night (fall and electrical risk)"
    elif cats & {"open_manhole", "fallen_pole", "unsafe_building"}:
        floor, reason = "high", "Immediate risk of injury to passers-by (Citizen Charter: made safe within 2 hours)"
    elif "water_quality" in cats:
        floor, reason = "high", "Contaminated drinking water is a health risk (Citizen Charter: samples within 12 hours)"
    elif "waterlogging" in cats:
        floor, reason = "high", "Waterlogging affects movement and can spread to homes"
    if floor and PRIORITY_ORDER.index(a.priority) < PRIORITY_ORDER.index(floor):
        a.priority = floor
        a.priority_reason = f"{reason}. (Raised by municipal safety rule; AI suggested a lower level.)"
        if reason not in a.safety_hazards:
            a.safety_hazards.append(reason)
    return a


class Assistant:
    def __init__(self, db: Session, user: User):
        self.db = db
        self.user = user
        self.provider: AIProvider = get_provider()
        self.notes: list[str] = []

    # ------------------------------------------------------------------ helpers
    def _context(self, conv: Conversation, lat, lng) -> dict:
        refs = list(self.db.scalars(select(Incident.ref).where(Incident.reporter_id == self.user.id)
                                    .order_by(Incident.created_at.desc()).limit(5)))
        return {"role": self.user.role_key, "language": conv.language, "recent_incident_refs": refs,
                "department_code": self.user.department.code if self.user.department else None,
                "has_coordinates": lat is not None and lng is not None,
                "city": "Navapur Municipal Corporation (fictional demo city)"}

    def _with_fallback(self, fn_name: str, *args, **kwargs):
        try:
            return getattr(self.provider, fn_name)(*args, **kwargs)
        except Exception as e:  # noqa: BLE001
            if not self.provider.live:
                raise
            log.warning("Gemini call %s failed: %s", fn_name, e)
            self.notes.append(f"Gemini was unavailable ({e.__class__.__name__}); this answer used the deterministic demo engine.")
            self.provider = fallback_provider()
            return getattr(self.provider, fn_name)(*args, **kwargs)

    def _ctx(self, conv: Conversation, mode: str = "chat", confirmed: bool = False) -> toolkit.ToolContext:
        return toolkit.ToolContext(db=self.db, user=self.user, provider=self.provider.name, conversation_id=conv.id,
                                   mode=mode, confirmed=confirmed)

    def _meta(self, ctx: toolkit.ToolContext | None) -> dict:
        return {"provider": self.provider.name, "provider_label": self.provider.label, "live_ai": self.provider.live,
                "tool_trace": ctx.trace if ctx else [], "notes": self.notes}

    # ------------------------------------------------------------------ entry point
    def _pending_draft(self, conv: Conversation, located_only: bool = True) -> Message | None:
        assistant_msgs = [m for m in conv.messages if m.role == "assistant"]
        if not assistant_msgs:
            return None
        last = assistant_msgs[-1]
        draft = (last.payload or {}).get("draft")
        if not draft or draft.get("status") != "pending":
            return None
        return last if (draft.get("lat") is not None or not located_only) else None

    def _revise_location(self, conv: Conversation, old: Message, text: str, analysis: MessageAnalysis,
                         lat, lng, photo_ids, voice: bool) -> Message | None:
        """Slot filling: the caller answered 'where is it?' or corrected the place. Rebuild the same draft there."""
        d = old.payload["draft"]
        if not (analysis.location_text or analysis.location_english) and lat is None:
            g = geocode(text)  # a bare landmark such as "Hanuman temple"
            if not g:
                return None
            analysis.location_text = text
        revised = MessageAnalysis(
            intent="report_issue", language=d.get("language", conv.language),
            issues=[ExtractedIssue(**i) for i in d["issues"]], location_text=analysis.location_text,
            location_english=analysis.location_english, priority=d["priority"], priority_reason=d["priority_reason"],
            safety_hazards=d["safety_hazards"], title=d["title"])
        msg = self._draft_report(conv, d["original_report"], revised, lat, lng, list(d.get("photo_ids", [])) + photo_ids)
        if msg.payload["draft"].get("lat") is None:
            return None
        old.payload = {**old.payload, "draft": {**d, "status": "superseded"}}
        flag_modified(old, "payload")
        msg.payload["draft"]["via_voice"] = voice
        msg.payload["revised"] = True
        return msg

    def handle(self, conv: Conversation, text: str, lat: float | None = None, lng: float | None = None,
               photo_ids: list[int] | None = None, via_voice: bool = False, voice_call: bool = False) -> Message:
        text = text.strip()
        if not text:
            raise HTTPException(422, "Please type or say something.")
        self.history = [{"role": m.role, "content": m.content} for m in conv.messages[-10:] if m.role in ("user", "assistant")]
        pending = self._pending_draft(conv)
        open_draft = self._pending_draft(conv, located_only=False)
        self.db.add(Message(conversation_id=conv.id, role="user", content=text,
                            payload={"lat": lat, "lng": lng, "photo_ids": photo_ids or [], "voice_call": voice_call}))
        if conv.title == "New conversation":
            conv.title = text[:60]
        context = self._context(conv, lat, lng)
        context["voice_call"] = voice_call
        if pending:
            context["awaiting_question"] = ("Shall I submit this report? (The caller may also correct the place, "
                                            "e.g. 'no, it is near the temple' - then put that place in location_text.)")
        elif open_draft:
            context["awaiting_question"] = "Where exactly is this problem? (Their answer is a location.)"
        analysis: MessageAnalysis = apply_safety_rules(self._with_fallback("analyze", text, conv.language, context))
        new_report = analysis.intent == "report_issue" and bool(analysis.issues)
        voice = via_voice or voice_call
        if open_draft and not new_report:
            gives_place = bool(analysis.location_text or analysis.location_english or lat is not None)
            if gives_place or not pending:
                revised = self._revise_location(conv, open_draft, text, analysis, lat, lng, photo_ids or [], voice)
                if revised:
                    if voice_call:
                        revised.payload["speech"] = self._spoken_draft(conv, revised.payload["draft"])
                    self.db.add(revised)
                    commit(self.db)
                    return revised
        if pending and not new_report and analysis.confirmation in ("yes", "no"):
            return self._answer_confirmation(conv, pending, analysis.confirmation, voice)
        if new_report and self.user.can("incident.create"):
            msg = self._draft_report(conv, text, analysis, lat, lng, photo_ids or [])
            msg.payload["draft"]["via_voice"] = via_voice or voice_call
            if voice_call:
                msg.payload["speech"] = self._spoken_draft(conv, msg.payload["draft"])
        elif analysis.intent == "greeting":
            msg = Message(conversation_id=conv.id, role="assistant", content=tr(conv.language, "greet"),
                          payload={**self._meta(None), "analysis": analysis.model_dump()})
        else:
            msg = self._answer(conv, text, context, analysis)
        if voice_call and "speech" not in msg.payload:
            msg.payload["speech"] = spoken(msg.content)
        self.db.add(msg)
        commit(self.db)
        return msg

    def _answer_confirmation(self, conv: Conversation, pending: Message, answer: str, by_voice: bool) -> Message:
        """A spoken or typed yes/no to 'Shall I submit?'. A yes is the citizen's explicit confirmation."""
        draft = pending.payload["draft"]
        commit(self.db)  # keep the user's message
        if answer == "no":
            self.cancel_draft(pending)
            msg = Message(conversation_id=conv.id, role="assistant", content=tr(conv.language, "voice_cancelled"),
                          payload={**self._meta(None)})
            msg.payload["speech"] = msg.content
            self.db.add(msg)
            commit(self.db)
            return msg
        overrides = {"source": "voice" if by_voice else "citizen_app"}
        if draft.get("duplicates"):
            overrides["duplicate_of"] = draft["duplicates"][0]["ref"]
        result = self.confirm_draft(conv, pending, overrides)
        msg = self.db.get(Message, result["message_id"])
        msg.payload = {**msg.payload, "speech": spoken(msg.content)}
        flag_modified(msg, "payload")
        commit(self.db)
        return msg

    def _spoken_draft(self, conv: Conversation, d: dict) -> str:
        lang = conv.language
        issues = ", ".join(i["description"].rstrip(".") for i in d["issues"])
        teams = ", ".join(p["department"] for p in d["planned_work_orders"])
        if d.get("lat") is None:
            return spoken(tr(lang, "where"))
        if self.provider.live:
            try:
                facts = {"issues": issues, "location": d["location_text"], "priority": d["priority"], "teams": teams,
                         "existing_nearby_report": d["duplicates"][0]["ref"] if d["duplicates"] else None}
                return self.provider.summarize(
                    "You are on a phone call with a resident. In two short spoken sentences, repeat back what you "
                    "understood (problems, place, urgency, which teams). If existing_nearby_report is set, say a report "
                    "already exists nearby and ask whether to add them to it; otherwise ask whether to submit the report. "
                    "No lists or symbols.", facts, lang)
            except Exception as e:  # noqa: BLE001
                log.warning("spoken summary fell back to template: %s", e)
        if d["duplicates"]:
            return tr(lang, "voice_draft_dup", issues=issues, location=d["location_text"], ref=d["duplicates"][0]["ref"])
        return tr(lang, "voice_draft", issues=issues, location=d["location_text"], priority=d["priority"], teams=teams)

    # ------------------------------------------------------------------ report drafting
    def _resolve_location(self, analysis: MessageAnalysis, lat, lng) -> dict:
        prof = self.user.profile
        if lat is not None and lng is not None:
            return {"lat": lat, "lng": lng, "ward": nearest_ward(lat, lng),
                    "location_text": analysis.location_text or "Pinned location", "location_source": "device"}
        if analysis.location_text or analysis.location_english:
            g = geocode(analysis.location_english) or geocode(analysis.location_text)
            if g:
                return {"lat": g[0], "lng": g[1], "ward": g[2], "location_text": analysis.location_text,
                        "location_source": "landmark"}
        if prof and prof.lat is not None and (analysis.uses_home_location or not analysis.location_text):
            return {"lat": prof.lat, "lng": prof.lng, "ward": prof.ward or nearest_ward(prof.lat, prof.lng),
                    "location_text": prof.address or "Your registered address", "location_source": "profile"}
        return {"lat": None, "lng": None, "ward": "", "location_text": analysis.location_text, "location_source": "unknown"}

    def _draft_report(self, conv, text, analysis: MessageAnalysis, lat, lng, photo_ids) -> Message:
        ctx = self._ctx(conv)
        loc = self._resolve_location(analysis, lat, lng)
        categories = list(dict.fromkeys(i.category for i in analysis.issues))
        duplicates, assets, sla = [], [], []
        if loc["lat"] is not None:
            duplicates = toolkit.execute(ctx, "check_existing_incidents",
                                         {"categories": categories, "lat": loc["lat"], "lng": loc["lng"]}).get("possible_duplicates", [])
            type_map = {"drainage": ["drain", "manhole", "pump_station"], "waterlogging": ["drain", "pump_station", "sensor"],
                        "streetlight": ["streetlight", "transformer"], "road_damage": ["road"], "water_supply": ["water_main"],
                        "sewerage": ["manhole"]}
            types = sorted({t for c in categories for t in type_map.get(c, [])})
            assets = toolkit.execute(ctx, "get_nearby_assets", {"lat": loc["lat"], "lng": loc["lng"], "radius_m": 200,
                                                                "types": types}).get("assets", [])
        k = toolkit.execute(ctx, "search_municipal_knowledge",
                            {"query": "resolution timeline " + " ".join(categories), "limit": 2})
        sla = [{"title": r["title"], "heading": r["heading"], "text": r["text"][:400], "is_official": r["is_official"]}
               for r in k.get("results", [])]
        plan = routing.plan_work_orders(self.db, categories)
        planned = [{"department": p["department"].name, "department_code": p["department"].code,
                    "title": p["title"], "category": p["primary"], "categories": p["categories"],
                    "depends_on_index": p["depends_on_index"], "dependency_note": p["dependency_note"],
                    "external": p["external"]} for p in plan]
        description = " ".join(i.description for i in analysis.issues)
        draft = {
            "id": uuid.uuid4().hex[:12], "status": "pending", "title": analysis.title or "Civic issue report",
            "description": description, "original_report": text, "categories": categories,
            "issues": [i.model_dump() for i in analysis.issues], "priority": analysis.priority,
            "priority_reason": analysis.priority_reason, "safety_hazards": analysis.safety_hazards,
            **loc, "assets": assets[:6], "duplicates": duplicates, "planned_work_orders": planned, "sla": sla,
            "photo_ids": photo_ids, "language": analysis.language or conv.language,
        }
        if loc["lat"] is None:
            content = analysis.clarification_question or tr(conv.language, "where")
        else:
            content = tr(conv.language, "draft") + ("\n\n" + tr(conv.language, "dup") if duplicates else "")
        return Message(conversation_id=conv.id, role="assistant", content=content,
                       payload={**self._meta(ctx), "analysis": analysis.model_dump(), "draft": draft})

    # ------------------------------------------------------------------ Q&A with tools
    def _answer(self, conv, text, context, analysis: MessageAnalysis) -> Message:
        ctx = self._ctx(conv)
        tools = toolkit.tools_for(self.user, "chat")
        specs = [ToolSpec(t.name, t.description, toolkit.json_schema(t)) for t in tools]
        if analysis.incident_ref and analysis.incident_ref not in text:
            text = f"{text} ({analysis.incident_ref})"
        result = self._with_fallback("run_tools", system_prompt(self.user, context), self.history, text, specs,
                                     lambda n, a: toolkit.execute(ctx, n, a), context)
        sources = []
        for name, _, out in result.calls:
            if name == "search_municipal_knowledge":
                for r in out.get("results", []):
                    if r["document_id"] not in {s["document_id"] for s in sources}:
                        sources.append({k: r[k] for k in ("document_id", "title", "heading", "is_official", "is_demo_data", "source")})
        content = result.text or tr(conv.language, "noissue")
        if analysis.intent == "report_issue" and not self.user.can("incident.create"):
            content = "Your role cannot file citizen reports from the assistant. " + content
        return Message(conversation_id=conv.id, role="assistant", content=content,
                       payload={**self._meta(ctx), "analysis": analysis.model_dump(), "sources": sources,
                                "pending_actions": ctx.pending_actions})

    # ------------------------------------------------------------------ confirmations
    def confirm_draft(self, conv: Conversation, message: Message, overrides: dict) -> dict:
        draft = (message.payload or {}).get("draft")
        if not draft or draft.get("status") != "pending":
            raise HTTPException(409, "This report was already submitted or cancelled.")
        if overrides.get("lat") is not None and overrides.get("lng") is not None:
            draft["lat"], draft["lng"] = overrides["lat"], overrides["lng"]
            draft["ward"] = nearest_ward(draft["lat"], draft["lng"])
            draft["location_source"] = "confirmed_pin"
        for key in ("location_text", "priority", "title"):
            if overrides.get(key):
                draft[key] = overrides[key]
        if overrides.get("categories"):
            draft["categories"] = overrides["categories"]
            draft["planned_work_orders"] = [
                {"department": p["department"].name, "department_code": p["department"].code, "title": p["title"],
                 "category": p["primary"], "categories": p["categories"], "depends_on_index": p["depends_on_index"],
                 "dependency_note": p["dependency_note"], "external": p["external"]}
                for p in routing.plan_work_orders(self.db, draft["categories"])]
        if draft.get("lat") is None:
            raise HTTPException(422, "Please pin the location on the map before submitting.")
        ctx = self._ctx(conv, mode="workflow", confirmed=True)
        lang = conv.language
        dup_ref = overrides.get("duplicate_of")
        if dup_ref:
            inc = self.db.scalar(select(Incident).where(Incident.ref == dup_ref))
            if not inc or inc.ref not in {d["ref"] for d in draft.get("duplicates", [])}:
                raise HTTPException(422, "That incident is not one of the suggested matches.")
            inc.supporters_count += 1
            timeline(self.db, f"Another resident ({self.user.display_name}) reported the same problem.", "supporter",
                     self.user, incident_id=inc.id)
            audit(self.db, self.user, "incident.support", "incident", inc.ref, {"confirmed_by_citizen": True})
            notify(self.db, [self.user.id], f"Added to {inc.ref}", "You'll receive updates on this incident.",
                   f"/citizen/incidents/{inc.id}", "incident")
            queue_event(self.db, stakeholders(self.db, incident=inc), "incident.updated", {"id": inc.id})
            draft.update(status="merged", incident_ref=inc.ref, incident_id=inc.id)
            reply = tr(lang, "merged", ref=inc.ref)
        else:
            out = toolkit.execute(ctx, "create_incident", {
                "title": draft["title"], "description": draft["description"], "original_report": draft["original_report"],
                "categories": draft["categories"], "priority": draft["priority"], "location_text": draft["location_text"],
                "ward": draft.get("ward", ""), "lat": draft["lat"], "lng": draft["lng"], "language": draft["language"],
                "source": overrides.get("source") or "citizen_app", "asset_ids": [a["id"] for a in draft.get("assets", [])][:6],
                "photo_ids": draft.get("photo_ids", [])})
            if "error" in out:
                raise HTTPException(422, out["error"])
            inc = self.db.get(Incident, out["incident_id"])
            inc.ai_extraction = {"issues": draft["issues"], "priority_reason": draft["priority_reason"],
                                 "safety_hazards": draft["safety_hazards"], "location_source": draft["location_source"]}
            planned = draft["planned_work_orders"]
            order = sorted(range(len(planned)), key=lambda i: planned[i]["depends_on_index"] is not None)
            created: dict[int, str] = {}
            for i in order:
                p = planned[i]
                if p.get("external"):  # another authority's job: tracked coordination request, not a work order
                    from app.models import Department as _Dept
                    ext = self.db.scalar(select(_Dept).where(_Dept.code == p["department_code"]))
                    if ext:
                        request_external_coordination(self.db, self.user, inc, ext, p["categories"], via_ai=True)
                    continue
                dep_ref = created.get(p["depends_on_index"], "") if p["depends_on_index"] is not None else ""
                wo = toolkit.execute(ctx, "create_work_order", {
                    "incident_ref": inc.ref, "department_code": p["department_code"], "category": p["category"],
                    "title": p["title"], "priority": draft["priority"],
                    "instructions": routing.CATEGORY_WORK.get(p["category"], routing.CATEGORY_WORK["other"])[1],
                    "depends_on_ref": dep_ref, "dependency_note": p["dependency_note"] if dep_ref else ""})
                if "work_order_ref" in wo:
                    created[i] = wo["work_order_ref"]
            announce_routing(self.db, self.user, inc)
            draft.update(status="submitted", incident_ref=inc.ref, incident_id=inc.id, work_order_refs=list(created.values()))
            teams = ", ".join(p["department"] for p in planned)
            reply = tr(lang, "submitted", ref=inc.ref, n=len(created), teams=teams)
        message.payload = {**message.payload, "draft": draft}
        flag_modified(message, "payload")
        follow = Message(conversation_id=conv.id, role="assistant", content=reply,
                         payload={**self._meta(ctx), "incident_ref": draft["incident_ref"], "incident_id": draft["incident_id"]})
        self.db.add(follow)
        commit(self.db)
        return {"incident_ref": draft["incident_ref"], "incident_id": draft["incident_id"], "status": draft["status"],
                "message_id": follow.id}

    def cancel_draft(self, message: Message) -> None:
        draft = (message.payload or {}).get("draft")
        if not draft or draft.get("status") != "pending":
            raise HTTPException(409, "Nothing to cancel.")
        draft["status"] = "cancelled"
        message.payload = {**message.payload, "draft": draft}
        flag_modified(message, "payload")
        commit(self.db)

    def confirm_action(self, conv: Conversation, message: Message, action_id: str, approve: bool) -> dict:
        actions = (message.payload or {}).get("pending_actions", [])
        action = next((a for a in actions if a["id"] == action_id), None)
        if not action or action["status"] != "pending":
            raise HTTPException(409, "This action is no longer pending.")
        if not approve:
            action["status"] = "declined"
            result = {"message": "Cancelled. Nothing was changed."}
        else:
            ctx = self._ctx(conv, mode="chat", confirmed=True)
            result = toolkit.execute(ctx, action["tool"], action["arguments"])
            action["status"] = "failed" if "error" in result else "done"
            action["result"] = result
        message.payload = {**message.payload, "pending_actions": actions}
        flag_modified(message, "payload")
        self.db.add(Message(conversation_id=conv.id, role="assistant",
                            content=result.get("error") or result.get("message", "Done."),
                            payload={"provider": self.provider.name, "action_result": action["status"]}))
        commit(self.db)
        return {"status": action["status"], "result": result}
