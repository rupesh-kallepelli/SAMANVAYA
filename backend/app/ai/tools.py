"""Controlled backend functions exposed to the AI.

Each tool has: a Pydantic input schema, validation, authentication (the calling user), authorisation (the same
server-side checks the REST API uses), error handling, an `ai_tool_logs` row and a structured response.
The model can never run SQL, bypass permissions, or decide approvals/payments/penalties.
"""
from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import utcnow
from app.models import AIToolLog, Department, Evidence, Incident, Role, TimelineEvent, User, WorkOrder
from app.models.constants import INCIDENT_CATEGORIES, WORK_ORDER_OPEN
from app.services import incidents as incident_svc
from app.services import knowledge as knowledge_svc
from app.services import routing
from app.services import work_orders as wo_svc
from app.services.access import get_incident_or_404, get_work_order_or_404
from app.services.common import audit, notify, timeline


@dataclass
class ToolContext:
    db: Session
    user: User
    provider: str
    conversation_id: int | None = None
    mode: Literal["chat", "workflow"] = "chat"
    confirmed: bool = False  # True only after an explicit human confirmation
    workflow_incident_ids: set[int] = field(default_factory=set)
    pending_actions: list[dict] = field(default_factory=list)
    trace: list[dict] = field(default_factory=list)


# ------------------------------------------------------------------------------------------- schemas
class SearchKnowledgeIn(BaseModel):
    query: str = Field(min_length=2, max_length=500, description="What to look up in municipal documents")
    limit: int = Field(default=3, ge=1, le=6)


class NearbyAssetsIn(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    radius_m: int = Field(default=250, ge=10, le=2000)
    types: list[Literal["drain", "streetlight", "road", "water_main", "pump_station", "sensor", "manhole", "transformer"]] = Field(default_factory=list)


class CheckIncidentsIn(BaseModel):
    categories: list[Literal[tuple(INCIDENT_CATEGORIES)]] = Field(min_length=1)  # type: ignore[valid-type]
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    radius_m: int = Field(default=300, ge=50, le=2000)


class CreateIncidentIn(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=8, max_length=4000)
    original_report: str = Field(default="", max_length=4000)
    categories: list[Literal[tuple(INCIDENT_CATEGORIES)]] = Field(min_length=1, max_length=6)  # type: ignore[valid-type]
    priority: Literal["low", "medium", "high", "critical"]
    location_text: str = Field(default="", max_length=255)
    ward: str = Field(default="", max_length=80)
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    language: str = Field(default="en", max_length=8)
    source: Literal["citizen_app", "voice", "staff", "sensor"] = "citizen_app"
    asset_ids: list[int] = Field(default_factory=list)
    photo_ids: list[int] = Field(default_factory=list)


class CreateWorkOrderIn(BaseModel):
    incident_ref: str = Field(pattern=r"^INC-\d{4}-\d{3,6}$")
    department_code: str = Field(min_length=2, max_length=16)
    category: Literal[tuple(INCIDENT_CATEGORIES)]  # type: ignore[valid-type]
    title: str = Field(min_length=3, max_length=200)
    instructions: str = Field(default="", max_length=2000)
    priority: Literal["low", "medium", "high", "critical"] = "medium"
    depends_on_ref: str = Field(default="", description="Work order that must finish first, e.g. WO-2026-00010")
    dependency_note: str = Field(default="", max_length=500)


class DepartmentContactsIn(BaseModel):
    department_code: str = Field(default="", max_length=16)
    category: str = Field(default="", max_length=40)


class AssignWorkOrderIn(BaseModel):
    work_order_ref: str = Field(pattern=r"^WO-\d{4}-\d{3,6}$")
    assignee_ids: list[int] = Field(default_factory=list)
    contractor_id: int = 0
    note: str = Field(default="", max_length=500)


class UpdateWorkStatusIn(BaseModel):
    work_order_ref: str = Field(pattern=r"^WO-\d{4}-\d{3,6}$")
    action: Literal["accept", "start", "pause", "resume", "block", "progress"]
    note: str = Field(default="", max_length=1000)
    progress_pct: int = Field(default=0, ge=0, le=95)


class SubmitEvidenceIn(BaseModel):
    work_order_ref: str = Field(pattern=r"^WO-\d{4}-\d{3,6}$")
    evidence_id: int = Field(description="ID of a photo the user already uploaded in this conversation")
    kind: Literal["photo", "before", "after", "document"] = "after"
    caption: str = Field(default="", max_length=500)


class RequestApprovalIn(BaseModel):
    work_order_ref: str = Field(pattern=r"^WO-\d{4}-\d{3,6}$")
    kind: Literal["completion_verification", "resource_request", "inspection", "extension"]
    summary: str = Field(min_length=5, max_length=1000)


class IncidentTimelineIn(BaseModel):
    incident_ref: str = Field(pattern=r"^INC-\d{4}-\d{3,6}$")


class DepartmentStatusIn(BaseModel):
    department_code: str = Field(min_length=2, max_length=16)


class NotifyCitizenIn(BaseModel):
    incident_ref: str = Field(pattern=r"^INC-\d{4}-\d{3,6}$")
    message: str = Field(min_length=5, max_length=600)


# ------------------------------------------------------------------------------------------- handlers
def _wo_brief(w: WorkOrder) -> dict:
    return {"ref": w.ref, "id": w.id, "department": w.department.name, "department_code": w.department.code,
            "title": w.title, "status": w.status, "priority": w.priority, "progress_pct": w.progress_pct,
            "depends_on": w.depends_on.ref if w.depends_on else None, "dependency_note": w.dependency_note}


def t_search_knowledge(ctx: ToolContext, a: SearchKnowledgeIn) -> dict:
    results = knowledge_svc.search(ctx.db, ctx.user, a.query, a.limit)
    return {"results": results, "count": len(results),
            "note": "Passages come from uploaded municipal documents. Quote them; do not invent rules."}


def t_nearby_assets(ctx: ToolContext, a: NearbyAssetsIn) -> dict:
    found = incident_svc.nearby_assets(ctx.db, a.lat, a.lng, a.radius_m, a.types or None)
    return {"assets": [{"id": x.id, "code": x.code, "type": x.type, "name": x.name, "status": x.status,
                        "department": x.department.name if x.department else None, "distance_m": round(d)}
                       for x, d in found]}


def t_check_incidents(ctx: ToolContext, a: CheckIncidentsIn) -> dict:
    dups = incident_svc.find_duplicates(ctx.db, list(a.categories), a.lat, a.lng, a.radius_m)
    return {"possible_duplicates": dups,
            "note": "Only a human may confirm that a report is a duplicate."}


def t_create_incident(ctx: ToolContext, a: CreateIncidentIn) -> dict:
    if not ctx.user.can("incident.create"):
        raise HTTPException(403, "You cannot report incidents.")
    from app.demo_city import nearest_ward

    inc = incident_svc.create_incident(
        ctx.db, ctx.user, title=a.title, description=a.description, original_report=a.original_report,
        categories=list(a.categories), priority=a.priority, location_text=a.location_text,
        ward=a.ward or nearest_ward(a.lat, a.lng), lat=a.lat, lng=a.lng, source=a.source, language=a.language,
        ai_provider=ctx.provider, asset_ids=a.asset_ids, via_ai=True)
    for pid in a.photo_ids:
        ev = ctx.db.get(Evidence, pid)
        if ev and ev.uploaded_by_id == ctx.user.id and ev.incident_id is None and ev.work_order_id is None:
            ev.incident_id = inc.id
    ctx.workflow_incident_ids.add(inc.id)
    return {"incident_ref": inc.ref, "incident_id": inc.id, "status": inc.status}


def t_create_work_order(ctx: ToolContext, a: CreateWorkOrderIn) -> dict:
    inc = ctx.db.scalar(select(Incident).where(Incident.ref == a.incident_ref))
    if not inc:
        raise HTTPException(404, "Incident not found.")
    # Citizens may trigger routing only for the incident created in this same confirmed workflow.
    system_routing = ctx.mode == "workflow" and inc.id in ctx.workflow_incident_ids
    if not (ctx.user.can("work_order.create") or system_routing):
        raise HTTPException(403, "You cannot create work orders.")
    dept = ctx.db.scalar(select(Department).where(Department.code == a.department_code.upper()))
    if not dept:
        raise HTTPException(422, f"Unknown department {a.department_code}.")
    responsible = routing.department_for_category(ctx.db, a.category)
    if system_routing and (not responsible or responsible.id != dept.id):
        raise HTTPException(422, f"{dept.name} is not responsible for {a.category}; routing rejected.")
    dep = ctx.db.scalar(select(WorkOrder).where(WorkOrder.ref == a.depends_on_ref)) if a.depends_on_ref else None
    wo = incident_svc.create_work_order(ctx.db, ctx.user, inc, dept, title=a.title, category=a.category,
                                        priority=a.priority, instructions=a.instructions, depends_on=dep,
                                        dependency_note=a.dependency_note, via_ai=True)
    return {"work_order_ref": wo.ref, "work_order_id": wo.id, "department": dept.name, "status": wo.status,
            "depends_on": dep.ref if dep else None}


def t_department_contacts(ctx: ToolContext, a: DepartmentContactsIn) -> dict:
    stmt = select(Department).order_by(Department.is_external, Department.name)
    depts = list(ctx.db.scalars(stmt))
    if a.department_code:
        depts = [d for d in depts if d.code == a.department_code.upper()]
    elif a.category:
        depts = [d for d in depts if a.category in d.categories]
    return {"departments": [{"code": d.code, "name": d.name, "phone": d.contact_phone, "email": d.contact_email,
                             "is_external": d.is_external, "is_simulated": d.is_simulated} for d in depts]}


def t_assign(ctx: ToolContext, a: AssignWorkOrderIn) -> dict:
    wo = get_work_order_or_404(ctx.db, ctx.user, a.work_order_ref)
    wo = wo_svc.assign(ctx.db, ctx.user, wo, assignee_ids=a.assignee_ids, contractor_id=a.contractor_id or None,
                       note=a.note, via_ai=True)
    return {"work_order_ref": wo.ref, "status": wo.status,
            "assignees": [u.display_name for u in wo.active_assignees], "message": f"{wo.ref} assigned."}


def t_update_status(ctx: ToolContext, a: UpdateWorkStatusIn) -> dict:
    wo = get_work_order_or_404(ctx.db, ctx.user, a.work_order_ref)
    if a.action == "progress":
        wo = wo_svc.update_progress(ctx.db, ctx.user, wo, a.progress_pct, a.note, via_ai=True)
    else:
        wo = wo_svc.transition(ctx.db, ctx.user, wo, a.action, a.note, via_ai=True)
    return {"work_order_ref": wo.ref, "status": wo.status, "progress_pct": wo.progress_pct,
            "message": f"{wo.ref} is now {wo.status.replace('_', ' ')}."}


def t_submit_evidence(ctx: ToolContext, a: SubmitEvidenceIn) -> dict:
    from app.services.access import is_assignee, manages_department

    wo = get_work_order_or_404(ctx.db, ctx.user, a.work_order_ref)
    ev = ctx.db.get(Evidence, a.evidence_id)
    if not ev or ev.uploaded_by_id != ctx.user.id or ev.work_order_id is not None:
        raise HTTPException(422, "That upload is not available. Upload the photo first.")
    if not (is_assignee(ctx.user, wo) or manages_department(ctx.user, wo.department_id)):
        raise HTTPException(403, "Only the assigned team can add evidence.")
    ev.work_order_id, ev.incident_id, ev.kind, ev.caption = wo.id, wo.incident_id, a.kind, a.caption or ev.caption
    timeline(ctx.db, f"{ctx.user.display_name} attached {a.kind} evidence.", "evidence", ctx.user,
             incident_id=wo.incident_id, work_order_id=wo.id, public=False)
    audit(ctx.db, ctx.user, "evidence.attach", "evidence", ev.id, {"work_order": wo.ref}, via_ai=True)
    return {"work_order_ref": wo.ref, "evidence_id": ev.id, "message": "Evidence attached."}


def t_request_approval(ctx: ToolContext, a: RequestApprovalIn) -> dict:
    wo = get_work_order_or_404(ctx.db, ctx.user, a.work_order_ref)
    appr = wo_svc.request_approval(ctx.db, ctx.user, wo, a.kind, a.summary, via_ai=True)
    return {"approval_id": appr.id, "status": appr.status,
            "message": "Request sent. A supervisor will decide — the assistant cannot approve requests."}


def t_incident_timeline(ctx: ToolContext, a: IncidentTimelineIn) -> dict:
    inc = get_incident_or_404(ctx.db, ctx.user, a.incident_ref)
    citizen_view = ctx.user.role_key == "citizen"
    stmt = select(TimelineEvent).where(TimelineEvent.incident_id == inc.id).order_by(TimelineEvent.created_at)
    if citizen_view:
        stmt = stmt.where(TimelineEvent.public.is_(True))
    events = [{"at": e.created_at.isoformat(), "type": e.event_type, "message": e.message} for e in ctx.db.scalars(stmt)]
    return {"ref": inc.ref, "title": inc.title, "status": inc.status, "priority": inc.priority,
            "categories": inc.categories, "location": inc.location_text, "ward": inc.ward,
            "reported_at": inc.created_at.isoformat(),
            "resolved_at": inc.resolved_at.isoformat() if inc.resolved_at else None,
            "work_orders": [_wo_brief(w) for w in inc.work_orders], "timeline": events[-15:]}


def t_department_status(ctx: ToolContext, a: DepartmentStatusIn) -> dict:
    dept = ctx.db.scalar(select(Department).where(Department.code == a.department_code.upper()))
    if not dept:
        raise HTTPException(404, "Department not found.")
    if not (ctx.user.can("command.view") or (ctx.user.can("department.view") and ctx.user.department_id == dept.id)):
        raise HTTPException(403, "You can only view your own department's status.")
    rows = ctx.db.execute(select(WorkOrder.status, func.count()).where(WorkOrder.department_id == dept.id)
                          .group_by(WorkOrder.status)).all()
    by_status = {s: c for s, c in rows}
    open_count = sum(c for s, c in by_status.items() if s in WORK_ORDER_OPEN)
    overdue = ctx.db.scalar(select(func.count()).select_from(WorkOrder).where(
        WorkOrder.department_id == dept.id, WorkOrder.status.in_(WORK_ORDER_OPEN), WorkOrder.due_at < utcnow()))
    staff = ctx.db.scalar(select(func.count()).select_from(User).join(Role).where(
        User.department_id == dept.id, Role.key == "field_employee", User.is_active.is_(True)))
    return {"department": dept.name, "code": dept.code, "open_work_orders": open_count,
            "by_status": ", ".join(f"{k.replace('_', ' ')}: {v}" for k, v in sorted(by_status.items())),
            "blocked": by_status.get("blocked", 0), "pending_verification": by_status.get("pending_verification", 0),
            "overdue": overdue or 0, "field_staff": staff or 0}


class ListMyWorkIn(BaseModel):
    status: Literal["open", "new", "in_progress", "awaiting_verification", "blocked", "overdue", "completed", "all"] = Field(
        default="open", description="open = everything not finished; new = assigned but not started; awaiting_verification = sent to supervisor")
    limit: int = Field(default=10, ge=1, le=25)


class WorkOrderDetailIn(BaseModel):
    work_order_ref: str = Field(pattern=r"^WO-\d{4}-\d{3,6}$")


def _work_line(w: WorkOrder) -> dict:
    return {"ref": w.ref, "title": w.title, "status": w.status.replace("_", " "), "priority": w.priority,
            "location": w.location_text, "department": w.department.name, "progress_pct": w.progress_pct,
            "due": w.due_at.isoformat() if w.due_at else None,
            "overdue": bool(w.due_at and w.due_at < utcnow() and w.status in WORK_ORDER_OPEN),
            "incident_ref": w.incident.ref if w.incident else None,
            "assignees": [u.display_name for u in w.active_assignees],
            "contractor": w.contractor.company_name if w.contractor else None,
            "waits_for": f"{w.depends_on.ref} ({w.depends_on.department.name}, {w.depends_on.status.replace('_', ' ')})"
                         if w.depends_on and w.depends_on.status != "completed" else None,
            "blocker": w.blocker or None}


def t_list_my_work(ctx: ToolContext, a: ListMyWorkIn) -> dict:
    """Field staff and contractors: their own assignments. Supervisors/admins: their department. Operators: city-wide."""
    from app.services.access import work_order_scope
    from app.models import Assignment

    u = ctx.user
    stmt = work_order_scope(select(WorkOrder), u)
    scope = "city-wide"
    if u.role_key in ("field_employee", "contractor"):
        conds = [WorkOrder.id.in_(select(Assignment.work_order_id).where(Assignment.assignee_id == u.id, Assignment.status != "released"))]
        if u.contractor_id:
            conds.append(WorkOrder.contractor_id == u.contractor_id)
        from sqlalchemy import or_
        stmt = stmt.where(or_(*conds))
        scope = "assigned to you" if u.role_key == "field_employee" else f"awarded to {u.contractor.company_name}"
    elif u.department_id:
        stmt = stmt.where(WorkOrder.department_id == u.department_id)
        scope = f"{u.department.name} department"
    status_map = {"open": WORK_ORDER_OPEN, "new": {"created", "assigned"}, "in_progress": {"accepted", "in_progress", "paused"},
                  "awaiting_verification": {"pending_verification"}, "blocked": {"blocked"}, "completed": {"completed"}}
    if a.status == "overdue":
        stmt = stmt.where(WorkOrder.status.in_(WORK_ORDER_OPEN), WorkOrder.due_at < utcnow())
    elif a.status != "all":
        stmt = stmt.where(WorkOrder.status.in_(status_map[a.status]))
    rows = list(ctx.db.scalars(stmt.order_by(WorkOrder.created_at.desc()).limit(200)))
    prio = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    rows.sort(key=lambda w: (w.status in {"completed", "cancelled"}, prio.get(w.priority, 9), w.due_at or utcnow()))
    return {"scope": scope, "filter": a.status, "total": len(rows), "work_orders": [_work_line(w) for w in rows[:a.limit]],
            "note": "Most urgent first. Status changes are prepared for the user to confirm on screen."}


def t_work_order_detail(ctx: ToolContext, a: WorkOrderDetailIn) -> dict:
    wo = get_work_order_or_404(ctx.db, ctx.user, a.work_order_ref)
    from app.models import Approval
    pending = list(ctx.db.scalars(select(Approval).where(Approval.work_order_id == wo.id, Approval.status == "pending")))
    return {**_work_line(wo), "instructions": wo.instructions, "description": wo.description,
            "dependency_note": wo.dependency_note or None,
            "milestones": [{"title": m.title, "status": m.status} for m in wo.milestones],
            "evidence_photos": len(wo.evidence), "pending_requests": [p.kind.replace("_", " ") for p in pending],
            "next_actions": {"assigned": "accept or start", "accepted": "start", "in_progress": "update progress, upload a photo, "
                             "then request verification", "paused": "resume", "blocked": "resume once the obstacle is cleared",
                             "pending_verification": "wait for the supervisor", "created": "supervisor must assign it"}.get(wo.status, "none")}


def t_notify_citizen(ctx: ToolContext, a: NotifyCitizenIn) -> dict:
    if not ctx.user.can("incident.update"):
        raise HTTPException(403, "You cannot message citizens about incidents.")
    inc = get_incident_or_404(ctx.db, ctx.user, a.incident_ref)
    if not inc.reporter_id:
        raise HTTPException(422, "This incident has no reporting citizen.")
    notify(ctx.db, [inc.reporter_id], f"Update on {inc.ref}", a.message, f"/citizen/incidents/{inc.id}", "message")
    from app.services.assistant_push import push_update
    push_update(ctx.db, inc, "update_message", message=a.message)
    timeline(ctx.db, f"Message to citizen: {a.message}", "citizen_message", ctx.user, incident_id=inc.id)
    audit(ctx.db, ctx.user, "incident.notify_citizen", "incident", inc.ref, {"message": a.message}, via_ai=True)
    return {"incident_ref": inc.ref, "message": "Citizen notified."}


@dataclass
class Tool:
    name: str
    description: str
    schema: type[BaseModel]
    handler: Callable[[ToolContext, BaseModel], dict]
    writes: bool = False
    chat_enabled: bool = True
    roles: set[str] | None = None  # None = any authenticated role


TOOLS: dict[str, Tool] = {t.name: t for t in [
    Tool("search_municipal_knowledge", "Search official municipal documents (service rules, SOPs, timelines, "
         "responsibilities). Returns passages with source references.", SearchKnowledgeIn, t_search_knowledge),
    Tool("get_nearby_assets", "List municipal assets (drains, streetlights, pumps, sensors...) near a point.",
         NearbyAssetsIn, t_nearby_assets),
    Tool("check_existing_incidents", "Find open incidents nearby with overlapping categories (possible duplicates).",
         CheckIncidentsIn, t_check_incidents),
    Tool("create_incident", "Create a parent incident after the citizen confirmed the report.", CreateIncidentIn,
         t_create_incident, writes=True, chat_enabled=False),
    Tool("create_work_order", "Create a department work order linked to an incident.", CreateWorkOrderIn,
         t_create_work_order, writes=True, chat_enabled=False),
    Tool("get_department_contacts", "Contact details of departments and external authorities, by code or issue category.",
         DepartmentContactsIn, t_department_contacts),
    Tool("assign_work_order", "Assign a work order to field employees (by user id) or a contractor. Supervisors only.",
         AssignWorkOrderIn, t_assign, writes=True, roles={"dept_supervisor", "dept_admin"}),
    Tool("update_work_status", "Accept, start, pause, resume, block (report obstacle) or update progress of a work order.",
         UpdateWorkStatusIn, t_update_status, writes=True, roles={"field_employee", "contractor", "dept_supervisor"}),
    Tool("submit_evidence", "Attach an already-uploaded photo to a work order as evidence.", SubmitEvidenceIn,
         t_submit_evidence, writes=True, roles={"field_employee", "contractor", "dept_supervisor"}),
    Tool("request_approval", "Request completion verification, resources, inspection or a time extension. "
         "The AI can request but never approve.", RequestApprovalIn, t_request_approval, writes=True,
         roles={"field_employee", "contractor", "dept_supervisor"}),
    Tool("get_incident_timeline", "Status, linked work orders and timeline of an incident the user may see.",
         IncidentTimelineIn, t_incident_timeline),
    Tool("list_my_work", "List the work orders this user is responsible for: a field worker's or contractor's own "
         "assignments, a supervisor's department queue, or city-wide for operators. Use it for 'my tasks', 'what is "
         "assigned to me', 'pending work', 'what should I do next'.", ListMyWorkIn, t_list_my_work,
         roles={"field_employee", "contractor", "dept_supervisor", "dept_admin", "command_operator", "municipal_admin", "system_admin"}),
    Tool("get_work_order", "Full details of one work order: instructions, location, dependency, blocker, milestones, "
         "evidence, pending requests and the next allowed actions.", WorkOrderDetailIn, t_work_order_detail,
         roles={"field_employee", "contractor", "dept_supervisor", "dept_admin", "command_operator", "municipal_admin", "system_admin"}),
    Tool("get_department_status", "Workload and status summary of a department (staff only).", DepartmentStatusIn,
         t_department_status, roles={"dept_supervisor", "dept_admin", "command_operator", "municipal_admin", "system_admin"}),
    Tool("notify_citizen", "Send a plain-language update to the citizen who reported an incident.", NotifyCitizenIn,
         t_notify_citizen, writes=True, roles={"dept_supervisor", "dept_admin", "command_operator", "municipal_admin"}),
]}


def tools_for(user: User, mode: str = "chat") -> list[Tool]:
    return [t for t in TOOLS.values()
            if (mode == "workflow" or t.chat_enabled) and (t.roles is None or user.role_key in t.roles)]


def json_schema(tool: Tool) -> dict:
    schema = tool.schema.model_json_schema()
    schema.pop("title", None)
    for p in schema.get("properties", {}).values():
        p.pop("title", None)
    return schema


def _summarise(name: str, out: dict) -> str:
    if "error" in out:
        return out["error"]
    if name == "search_municipal_knowledge":
        return f"{out['count']} passage(s): " + ", ".join(r["title"] for r in out["results"][:3])
    if name == "get_nearby_assets":
        return f"{len(out['assets'])} asset(s) nearby"
    if name == "check_existing_incidents":
        return f"{len(out['possible_duplicates'])} possible duplicate(s)"
    if name == "get_incident_timeline":
        return f"{out['ref']} is {out['status']}"
    for k in ("message", "incident_ref", "work_order_ref"):
        if k in out:
            return str(out[k])
    return "ok"


def execute(ctx: ToolContext, name: str, raw_args: dict) -> dict:
    """Validate → authorise → (confirm) → run → log. Always returns a structured dict, never raises."""
    started = time.perf_counter()
    status, result, error = "ok", {}, ""
    tool = TOOLS.get(name)
    args_for_log = dict(raw_args or {})
    try:
        if not tool:
            status, error = "invalid", f"Unknown tool '{name}'."
        elif tool.roles is not None and ctx.user.role_key not in tool.roles:
            status, error = "denied", "This action is not available for your role."
        elif ctx.mode == "chat" and not tool.chat_enabled:
            status, error = "denied", "This action can only run inside a confirmed workflow."
        else:
            args = tool.schema.model_validate(raw_args or {})
            args_for_log = args.model_dump()
            if tool.writes and ctx.mode == "chat" and not ctx.confirmed:
                action_id = uuid.uuid4().hex[:12]
                ctx.pending_actions.append({"id": action_id, "tool": name, "arguments": args_for_log, "status": "pending"})
                status = "pending_confirmation"
                result = {"status": "awaiting_user_confirmation", "action_id": action_id,
                          "message": "Prepared. The user must press Confirm before this is carried out."}
            else:
                with ctx.db.begin_nested():
                    result = tool.handler(ctx, args)
    except ValidationError as e:
        status, error = "invalid", "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()[:4])
    except HTTPException as e:
        status = "denied" if e.status_code in (401, 403) else "invalid" if e.status_code in (404, 409, 413, 415, 422) else "error"
        error = str(e.detail)
    except Exception as e:  # noqa: BLE001
        status, error = "error", f"Internal error ({e.__class__.__name__}). The action was not carried out."
    if error:
        result = {"error": error}
    ms = int((time.perf_counter() - started) * 1000)
    ctx.db.add(AIToolLog(conversation_id=ctx.conversation_id, user_id=ctx.user.id, tool_name=name,
                         arguments=args_for_log, result=_trim(result), status=status, error=error,
                         provider=ctx.provider, duration_ms=ms))
    ctx.trace.append({"tool": name, "arguments": args_for_log, "status": status, "summary": _summarise(name, result),
                      "duration_ms": ms})
    if ctx.mode == "chat":
        # Release the write lock before the model thinks again (slow AI calls must never hold a DB transaction).
        # Chat-mode writes are either read logs or confirmed single actions, so committing here is safe.
        from app.services.common import commit
        commit(ctx.db)
    return result


def _trim(obj, depth: int = 0):
    if isinstance(obj, dict):
        return {k: _trim(v, depth + 1) for k, v in list(obj.items())[:40]}
    if isinstance(obj, list):
        return [_trim(v, depth + 1) for v in obj[:20]]
    if isinstance(obj, str) and len(obj) > 1500:
        return obj[:1500] + "…"
    return obj
