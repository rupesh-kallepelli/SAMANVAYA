"""Command centre, department workspace, assets, map, notifications, files and simulated integrations."""
from datetime import datetime, timedelta

import jwt
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.provider import fallback_provider, get_provider
from app.core.config import get_settings
from app.core.database import get_db, utcnow
from app.core.deps import get_current_user, require
from app.models import (
    Approval, Asset, Assignment, AuditLog, Contractor, Department, Evidence, Incident, Notification, Role, SensorEvent,
    TimelineEvent, User, WorkOrder, incident_departments,
)
from app.models.constants import INCIDENT_OPEN, WORK_ORDER_OPEN
from app.schemas.serializers import (
    asset_out, dept_out, incident_brief, iso, notification_out, timeline_out, user_brief, wo_brief,
)
from app.services import incidents as incident_svc
from app.services.access import can_view_incident, can_view_work_order, incident_scope, work_order_scope
from app.services.common import audit, commit, department_leads, notify, queue_event, stakeholders, timeline

router = APIRouter(prefix="/api", tags=["operations"])


# ============================================================================ departments
@router.get("/departments")
def departments(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return [dept_out(d) for d in db.scalars(select(Department).order_by(Department.is_external, Department.name))]


def _dept_stats(db: Session, dept_id: int) -> dict:
    rows = dict(db.execute(select(WorkOrder.status, func.count()).where(WorkOrder.department_id == dept_id)
                           .group_by(WorkOrder.status)).all())
    open_count = sum(v for k, v in rows.items() if k in WORK_ORDER_OPEN)
    overdue = db.scalar(select(func.count()).select_from(WorkOrder).where(
        WorkOrder.department_id == dept_id, WorkOrder.status.in_(WORK_ORDER_OPEN), WorkOrder.due_at < utcnow())) or 0
    done = db.scalars(select(WorkOrder).where(WorkOrder.department_id == dept_id, WorkOrder.status == "completed",
                                             WorkOrder.completed_at.is_not(None))).all()
    hours = [(w.completed_at - w.created_at).total_seconds() / 3600 for w in done]
    return {"by_status": rows, "open": open_count, "overdue": overdue, "completed": rows.get("completed", 0),
            "unassigned": rows.get("created", 0), "blocked": rows.get("blocked", 0),
            "pending_verification": rows.get("pending_verification", 0),
            "avg_resolution_hours": round(sum(hours) / len(hours), 1) if hours else None}


@router.get("/departments/{dept_id}/dashboard", dependencies=[Depends(require("department.view", "command.view", any_of=True))])
def department_dashboard(dept_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not user.can("command.view") and user.department_id != dept_id:
        raise HTTPException(403, "You can only open your own department.")
    dept = db.get(Department, dept_id)
    if not dept:
        raise HTTPException(404, "Department not found")
    stats = _dept_stats(db, dept_id)
    incoming = db.scalars(select(WorkOrder).where(WorkOrder.department_id == dept_id, WorkOrder.status == "created")
                          .order_by(WorkOrder.created_at.desc()).limit(20)).all()
    active = db.scalars(select(WorkOrder).where(WorkOrder.department_id == dept_id,
                                               WorkOrder.status.in_(WORK_ORDER_OPEN - {"created"}))
                        .order_by(WorkOrder.updated_at.desc()).limit(30)).all()
    pending = db.scalar(select(func.count()).select_from(Approval).where(Approval.department_id == dept_id,
                                                                         Approval.status == "pending")) or 0
    deps = db.scalars(select(WorkOrder).where(WorkOrder.department_id == dept_id, WorkOrder.depends_on_id.is_not(None),
                                             WorkOrder.status.in_(WORK_ORDER_OPEN))).all()
    upstream_for_others = db.scalars(select(WorkOrder).where(
        WorkOrder.id.in_(select(WorkOrder.depends_on_id).where(WorkOrder.depends_on_id.is_not(None),
                                                                WorkOrder.status.in_(WORK_ORDER_OPEN))),
        WorkOrder.department_id == dept_id)).all()
    escalations = [w for w in active if w.status == "blocked" or (w.due_at and w.due_at < utcnow())]
    return {"department": dept_out(dept), "stats": {**stats, "pending_approvals": pending},
            "incoming": [wo_brief(w) for w in incoming], "active": [wo_brief(w) for w in active],
            "escalations": [wo_brief(w) for w in escalations],
            "dependencies": {
                "waiting_on_others": [{**wo_brief(w)} for w in deps],
                "others_waiting_on_us": [{**wo_brief(w), "blocking": [wo_brief(x) for x in db.scalars(
                    select(WorkOrder).where(WorkOrder.depends_on_id == w.id))]} for w in upstream_for_others]}}


@router.get("/departments/{dept_id}/team", dependencies=[Depends(require("department.view", "command.view", any_of=True))])
def department_team(dept_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not user.can("command.view") and user.department_id != dept_id:
        raise HTTPException(403, "You can only open your own department.")
    members = db.scalars(select(User).where(User.department_id == dept_id, User.is_active.is_(True))).all()
    out = []
    for u in members:
        open_tasks = db.scalars(select(WorkOrder).join(Assignment).where(
            Assignment.assignee_id == u.id, Assignment.status == "active", WorkOrder.status.in_(WORK_ORDER_OPEN))).all()
        done = db.scalar(select(func.count()).select_from(Assignment).where(Assignment.assignee_id == u.id,
                                                                            Assignment.status == "completed")) or 0
        out.append({**user_brief(u), "phone": u.profile.phone if u.profile else "", "ward": u.profile.ward if u.profile else "",
                    "open_tasks": [wo_brief(w) for w in open_tasks], "completed_tasks": done})
    return {"members": out}


@router.get("/departments/{dept_id}/performance", dependencies=[Depends(require("department.view", "command.view", any_of=True))])
def department_performance(dept_id: int, days: int = 30, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not user.can("command.view") and user.department_id != dept_id:
        raise HTTPException(403, "You can only open your own department.")
    since = utcnow() - timedelta(days=days)
    wos = db.scalars(select(WorkOrder).where(WorkOrder.department_id == dept_id, WorkOrder.created_at >= since)).all()
    by_day: dict[str, dict] = {}
    for w in wos:
        d = by_day.setdefault(w.created_at.date().isoformat(), {"date": w.created_at.date().isoformat(), "created": 0, "completed": 0})
        d["created"] += 1
        if w.completed_at:
            c = by_day.setdefault(w.completed_at.date().isoformat(), {"date": w.completed_at.date().isoformat(), "created": 0, "completed": 0})
            c["completed"] += 1
    on_time = [w for w in wos if w.completed_at and w.due_at and w.completed_at <= w.due_at]
    completed = [w for w in wos if w.completed_at]
    ratings = db.scalars(select(Incident.citizen_rating).join(incident_departments).where(
        incident_departments.c.department_id == dept_id, Incident.citizen_rating.is_not(None))).all()
    return {"window_days": days, "created": len(wos), "completed": len(completed),
            "on_time_pct": round(100 * len(on_time) / len(completed)) if completed else None,
            "avg_citizen_rating": round(sum(ratings) / len(ratings), 2) if ratings else None,
            "ratings_count": len(ratings), "series": sorted(by_day.values(), key=lambda r: r["date"]), **_dept_stats(db, dept_id)}


# ============================================================================ command centre
def _filtered_incidents(db, user, department_id, category, priority, status, ward, date_from, date_to):
    stmt = incident_scope(select(Incident), user)
    if department_id:
        stmt = stmt.where(Incident.id.in_(select(incident_departments.c.incident_id).where(
            incident_departments.c.department_id == department_id)))
    if category:
        stmt = stmt.where(Incident.category.in_(category.split(",")))
    if priority:
        stmt = stmt.where(Incident.priority.in_(priority.split(",")))
    if status:
        stmt = stmt.where(Incident.status.in_(status.split(",")))
    if ward:
        stmt = stmt.where(Incident.ward == ward)
    if date_from:
        stmt = stmt.where(Incident.created_at >= date_from)
    if date_to:
        stmt = stmt.where(Incident.created_at <= date_to)
    return stmt


@router.get("/command/overview", dependencies=[Depends(require("command.view"))])
def command_overview(department_id: int | None = None, category: str | None = None, priority: str | None = None,
                     status: str | None = None, ward: str | None = None, date_from: datetime | None = None,
                     date_to: datetime | None = None, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    incidents = db.scalars(_filtered_incidents(db, user, department_id, category, priority, status, ward, date_from, date_to)).all()
    inc_ids = [i.id for i in incidents]
    wo_stmt = select(WorkOrder).where(WorkOrder.incident_id.in_(inc_ids)) if (category or priority or status or ward or date_from or date_to) else select(WorkOrder)
    if department_id:
        wo_stmt = wo_stmt.where(WorkOrder.department_id == department_id)
    wos = db.scalars(wo_stmt).all()
    open_inc = [i for i in incidents if i.status in INCIDENT_OPEN]
    open_wo = [w for w in wos if w.status in WORK_ORDER_OPEN]
    now = utcnow()
    workload = []
    for d in db.scalars(select(Department).where(Department.is_external.is_(False)).order_by(Department.name)):
        dw = [w for w in wos if w.department_id == d.id]
        workload.append({"department": {"id": d.id, "code": d.code, "name": d.name, "color": d.color},
                         "open": sum(1 for w in dw if w.status in WORK_ORDER_OPEN),
                         "in_progress": sum(1 for w in dw if w.status in {"accepted", "in_progress"}),
                         "unassigned": sum(1 for w in dw if w.status == "created"),
                         "blocked": sum(1 for w in dw if w.status == "blocked"),
                         "pending_verification": sum(1 for w in dw if w.status == "pending_verification"),
                         "completed": sum(1 for w in dw if w.status == "completed"),
                         "overdue": sum(1 for w in dw if w.status in WORK_ORDER_OPEN and w.due_at and w.due_at < now)})
    escalations = [w for w in open_wo if w.status == "blocked" or (w.due_at and w.due_at < now)]
    dependencies = [w for w in open_wo if w.depends_on_id]
    by_category: dict[str, int] = {}
    for i in open_inc:
        by_category[i.category] = by_category.get(i.category, 0) + 1
    completed_wo = [w for w in wos if w.status == "completed"]
    sensor_alerts = db.scalars(select(SensorEvent).where(SensorEvent.created_at >= now - timedelta(hours=24),
                                                        SensorEvent.severity.in_(["warning", "critical"]))
                               .order_by(SensorEvent.created_at.desc()).limit(10)).all()
    return {
        "data_note": "Records marked Demo data are fictional seed data.",
        "generated_at": iso(now),
        "kpis": {"active_incidents": len(open_inc),
                 "critical_incidents": sum(1 for i in open_inc if i.priority == "critical"),
                 "high_incidents": sum(1 for i in open_inc if i.priority == "high"),
                 "pending_work_orders": len(open_wo),
                 "unassigned_work_orders": sum(1 for w in open_wo if w.status == "created"),
                 "escalations": len(escalations),
                 "completed_work_orders": len(completed_wo),
                 "completion_rate_pct": round(100 * len(completed_wo) / len(wos)) if wos else None,
                 "resolved_incidents": sum(1 for i in incidents if i.status in {"resolved", "closed"}),
                 "total_incidents": len(incidents)},
        "workload": workload,
        "by_category": sorted([{"category": k, "count": v} for k, v in by_category.items()], key=lambda r: -r["count"]),
        "critical": [incident_brief(i) for i in sorted(open_inc, key=lambda i: ({"critical": 0, "high": 1}.get(i.priority, 2), i.created_at))[:8]],
        "escalations": [wo_brief(w) for w in escalations[:10]],
        "dependencies": [{**wo_brief(w)} for w in dependencies[:10]],
        "alerts": [{"id": s.id, "kind": s.kind, "value": s.value, "unit": s.unit, "severity": s.severity, "message": s.message,
                    "asset": s.asset.name if s.asset else None, "is_simulated": s.is_simulated, "created_at": iso(s.created_at),
                    "incident_id": s.incident_id} for s in sensor_alerts],
    }


@router.get("/command/activity", dependencies=[Depends(require("command.view"))])
def command_activity(limit: int = Query(30, le=100), db: Session = Depends(get_db)):
    events = db.scalars(select(TimelineEvent).order_by(TimelineEvent.created_at.desc()).limit(limit)).all()
    out = []
    for e in events:
        inc = db.get(Incident, e.incident_id) if e.incident_id else None
        out.append({**timeline_out(e), "incident_ref": inc.ref if inc else None, "incident_id": e.incident_id})
    return out


@router.post("/command/summary", dependencies=[Depends(require("command.view"))])
def command_summary(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    now = utcnow()
    open_inc = db.scalars(select(Incident).where(Incident.status.in_(INCIDENT_OPEN))).all()
    open_wo = db.scalars(select(WorkOrder).where(WorkOrder.status.in_(WORK_ORDER_OPEN))).all()
    per_dept: dict[str, int] = {}
    for w in open_wo:
        per_dept[w.department.name] = per_dept.get(w.department.name, 0) + 1
    busiest = max(per_dept.items(), key=lambda kv: kv[1]) if per_dept else None
    facts = {
        "open_incidents": len(open_inc), "critical_open": sum(1 for i in open_inc if i.priority == "critical"),
        "high_open": sum(1 for i in open_inc if i.priority == "high"), "open_work_orders": len(open_wo),
        "departments_active": len(per_dept),
        "blocked_work_orders": [{"ref": w.ref, "department": w.department.name, "blocker": w.blocker} for w in open_wo if w.status == "blocked"],
        "overdue_work_orders": sum(1 for w in open_wo if w.due_at and w.due_at < now),
        "pending_verifications": sum(1 for w in open_wo if w.status == "pending_verification"),
        "busiest_department": {"name": busiest[0], "open": busiest[1]} if busiest else None,
        "critical_incidents": [{"ref": i.ref, "title": i.title, "ward": i.ward, "status": i.status}
                               for i in open_inc if i.priority in ("critical", "high")][:5],
        "simulated_alerts": db.scalar(select(func.count()).select_from(SensorEvent).where(
            SensorEvent.created_at >= now - timedelta(hours=24), SensorEvent.severity.in_(["warning", "critical"]))) or 0,
        "dependencies": sum(1 for w in open_wo if w.depends_on_id),
    }
    provider = get_provider()
    instruction = ("Write a 4-6 sentence situation summary for a municipal command-centre operator. Lead with what needs "
                   "attention first, then workload, blocked work and dependencies. Plain, factual, no speculation.")
    note = ""
    try:
        text = provider.summarize(instruction, facts)
    except Exception as e:  # noqa: BLE001
        provider = fallback_provider()
        text = provider.summarize(instruction, facts)
        note = f"Gemini unavailable ({e.__class__.__name__}); deterministic summary shown."
    audit(db, user, "ai.situation_summary", "command", "", {"provider": provider.name}, via_ai=True)
    commit(db)
    return {"summary": text, "facts": facts, "provider": provider.name, "provider_label": provider.label,
            "live_ai": provider.live, "note": note, "generated_at": iso(now),
            "disclaimer": ("AI-generated summary of live records. Verify before acting." if provider.live
                           else "Template summary built from live records (no AI model involved).")}


# ============================================================================ map & assets
@router.get("/map")
def map_layers(include_closed: bool = False, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    stmt = incident_scope(select(Incident), user).where(Incident.lat.is_not(None))
    if not include_closed:
        stmt = stmt.where(Incident.status.in_(INCIDENT_OPEN | {"resolved"}))
    incidents = db.scalars(stmt.order_by(Incident.created_at.desc()).limit(300)).all()
    staff = user.role_key != "citizen"
    assets = db.scalars(select(Asset)).all() if staff else []
    wos = db.scalars(work_order_scope(select(WorkOrder), user).where(WorkOrder.status.in_(WORK_ORDER_OPEN),
                                                                    WorkOrder.lat.is_not(None))).all() if staff else []
    return {"incidents": [incident_brief(i) for i in incidents], "assets": [asset_out(a) for a in assets],
            "work_orders": [wo_brief(w) for w in wos],
            "basemap_note": "Fictional demo city overlaid on an OpenStreetMap basemap."}


@router.get("/assets")
def assets(type: str | None = None, lat: float | None = None, lng: float | None = None, radius_m: int = 500,
           user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if lat is not None and lng is not None:
        found = incident_svc.nearby_assets(db, lat, lng, radius_m, type.split(",") if type else None, limit=50)
        return [{**asset_out(a), "distance_m": round(d)} for a, d in found]
    stmt = select(Asset)
    if type:
        stmt = stmt.where(Asset.type.in_(type.split(",")))
    return [asset_out(a) for a in db.scalars(stmt.order_by(Asset.code))]


# ============================================================================ notifications
@router.get("/notifications")
def notifications(unread_only: bool = False, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    stmt = select(Notification).where(Notification.user_id == user.id)
    if unread_only:
        stmt = stmt.where(Notification.is_read.is_(False))
    items = db.scalars(stmt.order_by(Notification.created_at.desc()).limit(100)).all()
    unread = db.scalar(select(func.count()).select_from(Notification).where(Notification.user_id == user.id,
                                                                            Notification.is_read.is_(False)))
    return {"unread": unread, "items": [notification_out(n) for n in items]}


@router.post("/notifications/{nid}/read")
def mark_read(nid: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    n = db.get(Notification, nid)
    if not n or n.user_id != user.id:
        raise HTTPException(404, "Not found")
    n.is_read = True
    commit(db)
    return {"ok": True}


@router.post("/notifications/read-all")
def mark_all_read(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    for n in db.scalars(select(Notification).where(Notification.user_id == user.id, Notification.is_read.is_(False))):
        n.is_read = True
    commit(db)
    return {"ok": True}


# ============================================================================ files (signed URLs)
@router.get("/files/{evidence_id}")
def get_file(evidence_id: int, t: str, db: Session = Depends(get_db)):
    s = get_settings()
    try:
        payload = jwt.decode(t, s.jwt_secret, algorithms=[s.jwt_algorithm])
    except jwt.PyJWTError:
        raise HTTPException(403, "Link expired")
    if payload.get("ev") != evidence_id:
        raise HTTPException(403, "Invalid link")
    ev = db.get(Evidence, evidence_id)
    if not ev:
        raise HTTPException(404, "File not found")
    path = (s.upload_dir / ev.stored_name).resolve()
    if not str(path).startswith(str(s.upload_dir.resolve())) or not path.exists():
        raise HTTPException(404, "File not found")
    return FileResponse(path, media_type=ev.mime_type, headers={"Cache-Control": "private, max-age=3600",
                                                                "X-Content-Type-Options": "nosniff"})


# ============================================================================ simulated integrations
class SensorEventIn(BaseModel):
    asset_code: str = Field(default="SEN-WL-1201", max_length=40)
    kind: str = Field(default="water_level", max_length=40)
    value: float = 42.0
    unit: str = Field(default="cm", max_length=16)


@router.post("/simulation/sensor-event", dependencies=[Depends(require("simulation.run"))])
def simulate_sensor(body: SensorEventIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """SIMULATED: injects a sensor reading; above threshold it opens a sensor-sourced incident for human triage."""
    asset = db.scalar(select(Asset).where(Asset.code == body.asset_code))
    if not asset:
        raise HTTPException(404, "Sensor asset not found")
    threshold = float((asset.attributes or {}).get("alert_threshold", 30))
    severity = "critical" if body.value >= threshold * 1.5 else "warning" if body.value >= threshold else "info"
    ev = SensorEvent(asset_id=asset.id, kind=body.kind, value=body.value, unit=body.unit, severity=severity,
                     message=f"[SIMULATED] {asset.name}: {body.kind.replace('_', ' ')} {body.value}{body.unit} (threshold {threshold}{body.unit})",
                     is_simulated=True)
    db.add(ev)
    db.flush()
    incident = None
    if severity != "info":
        dups = incident_svc.find_duplicates(db, ["waterlogging"], asset.lat, asset.lng, radius_m=400, hours=24)
        if dups:
            ev.incident_id = dups[0]["id"]
            timeline(db, f"[SIMULATED] Sensor {asset.code} reports {body.value}{body.unit} near this incident.", "sensor",
                     None, incident_id=dups[0]["id"], public=False)
        else:
            incident = incident_svc.create_incident_with_work_orders(
                db, user, categories=["waterlogging"], title=f"[SIMULATED] Water level alert at {asset.name}",
                description=f"Simulated sensor reading {body.value}{body.unit} exceeded threshold {threshold}{body.unit}.",
                original_report=ev.message, priority="high" if severity == "warning" else "critical",
                location_text=asset.name, ward=asset.ward, lat=asset.lat, lng=asset.lng, source="sensor",
                asset_ids=[asset.id])
            incident.is_demo_data = True
            ev.incident_id = incident.id
    audit(db, user, "simulation.sensor_event", "sensor_event", ev.id, {"asset": asset.code, "value": body.value, "simulated": True})
    ops = set(db.scalars(select(User.id).join(Role).where(Role.key.in_(["command_operator", "municipal_admin"]))))
    if severity != "info":
        notify(db, ops, f"[SIMULATED] Sensor alert: {asset.name}", ev.message, "/command", "sensor")
    queue_event(db, ops, "sensor.event", {"id": ev.id})
    commit(db)
    return {"event_id": ev.id, "severity": severity, "incident_id": ev.incident_id,
            "created_incident": incident.ref if incident else None, "simulated": True}


@router.get("/simulation/events", dependencies=[Depends(require("command.view"))])
def sensor_events(db: Session = Depends(get_db)):
    rows = db.scalars(select(SensorEvent).order_by(SensorEvent.created_at.desc()).limit(50)).all()
    return [{"id": s.id, "asset": s.asset.code if s.asset else None, "kind": s.kind, "value": s.value, "unit": s.unit,
             "severity": s.severity, "message": s.message, "is_simulated": s.is_simulated, "incident_id": s.incident_id,
             "created_at": iso(s.created_at)} for s in rows]


# ============================================================================ contractors
@router.get("/contractors")
def contractors(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role_key == "citizen":
        raise HTTPException(403, "Not available")
    return [{"id": c.id, "company_name": c.company_name, "registration_no": c.registration_no, "contact_name": c.contact_name,
             "phone": c.phone, "specialization": c.specialization, "rating": c.rating,
             "department": c.department.name if c.department else None, "is_active": c.is_active}
            for c in db.scalars(select(Contractor).order_by(Contractor.company_name))]


@router.get("/contractors/me")
def contractor_me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not user.contractor_id:
        raise HTTPException(403, "Contractor accounts only")
    c = user.contractor
    wos = db.scalars(select(WorkOrder).where(WorkOrder.contractor_id == c.id).order_by(WorkOrder.created_at.desc())).all()
    approvals = db.scalars(select(Approval).where(Approval.work_order_id.in_([w.id for w in wos]))
                           .order_by(Approval.created_at.desc()).limit(50)).all() if wos else []
    from app.schemas.serializers import approval_out
    return {"profile": {"id": c.id, "company_name": c.company_name, "registration_no": c.registration_no,
                        "contact_name": c.contact_name, "phone": c.phone, "specialization": c.specialization,
                        "rating": c.rating, "department": c.department.name if c.department else None},
            "stats": {"active": sum(1 for w in wos if w.status in WORK_ORDER_OPEN),
                      "completed": sum(1 for w in wos if w.status == "completed"),
                      "pending_verification": sum(1 for w in wos if w.status == "pending_verification"),
                      "delayed": sum(1 for w in wos if w.status in WORK_ORDER_OPEN and w.due_at and w.due_at < utcnow())},
            "work_orders": [wo_brief(w) for w in wos],
            "approval_history": [approval_out(a) for a in approvals]}
