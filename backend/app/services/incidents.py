"""Incident lifecycle: duplicate detection, creation with linked work orders, status roll-up."""
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import utcnow
from app.models import Asset, Department, Incident, User, WorkMilestone, WorkOrder
from app.models.constants import INCIDENT_CATEGORIES, INCIDENT_OPEN, PRIORITIES, WORK_ORDER_OPEN
from app.services import routing
from app.services.assistant_push import push_update
from app.services.common import (
    audit, bbox, department_leads, haversine_m, make_ref, notify, queue_event, stakeholders, temp_ref, timeline,
)

PRIORITY_DUE_HOURS = {"critical": 6, "high": 24, "medium": 72, "low": 168}

RELATED = {
    "drainage": {"drainage", "waterlogging", "sewerage"},
    "waterlogging": {"drainage", "waterlogging", "sewerage"},
    "sewerage": {"drainage", "waterlogging", "sewerage"},
}


def nearby_assets(db: Session, lat: float, lng: float, radius_m: float = 250, types: list[str] | None = None,
                  limit: int = 8) -> list[tuple[Asset, float]]:
    la1, la2, ln1, ln2 = bbox(lat, lng, radius_m)
    stmt = select(Asset).where(Asset.lat.between(la1, la2), Asset.lng.between(ln1, ln2))
    if types:
        stmt = stmt.where(Asset.type.in_(types))
    found = [(a, haversine_m(lat, lng, a.lat, a.lng)) for a in db.scalars(stmt)]
    found = [f for f in found if f[1] <= radius_m]
    found.sort(key=lambda f: f[1])
    return found[:limit]


def find_duplicates(db: Session, categories: list[str], lat: float | None, lng: float | None,
                    radius_m: float = 300, hours: int = 72, exclude_id: int | None = None) -> list[dict]:
    """Open incidents with an overlapping category, close by and recent. A human confirms any merge."""
    if lat is None or lng is None:
        return []
    wanted: set[str] = set()
    for c in categories:
        wanted |= RELATED.get(c, {c})
    la1, la2, ln1, ln2 = bbox(lat, lng, radius_m)
    since = utcnow() - timedelta(hours=hours)
    stmt = select(Incident).where(
        Incident.status.in_(INCIDENT_OPEN), Incident.created_at >= since,
        Incident.lat.between(la1, la2), Incident.lng.between(ln1, ln2),
    )
    out = []
    for inc in db.scalars(stmt):
        if exclude_id and inc.id == exclude_id:
            continue
        overlap = wanted & set(inc.categories or [inc.category])
        if not overlap:
            continue
        dist = haversine_m(lat, lng, inc.lat, inc.lng)
        if dist > radius_m:
            continue
        score = round(0.6 * len(overlap) / max(len(set(categories)), 1) + 0.4 * (1 - dist / radius_m), 2)
        out.append({"id": inc.id, "ref": inc.ref, "title": inc.title, "status": inc.status, "distance_m": round(dist),
                    "categories": inc.categories, "created_at": inc.created_at.isoformat(), "match_score": score})
    out.sort(key=lambda d: -d["match_score"])
    return out[:5]


def validate_report(categories: list[str], priority: str, lat, lng, location_text: str, description: str) -> list[str]:
    errors = []
    if not description or len(description.strip()) < 8:
        errors.append("Please describe the problem in a few words.")
    if not categories or any(c not in INCIDENT_CATEGORIES for c in categories):
        errors.append("Unrecognised issue category.")
    if priority not in PRIORITIES:
        errors.append("Invalid priority.")
    if (lat is None or lng is None) and not location_text.strip():
        errors.append("A location is needed — share your location, pick it on the map, or type a landmark.")
    if lat is not None and not (-90 <= lat <= 90 and -180 <= lng <= 180):
        errors.append("Location coordinates are invalid.")
    return errors


def create_incident(db: Session, actor: User, *, title: str, description: str, original_report: str,
                    categories: list[str], priority: str, location_text: str, ward: str = "",
                    lat: float | None = None, lng: float | None = None, source: str = "citizen_app",
                    language: str = "en", ai_extraction: dict | None = None, ai_provider: str = "",
                    asset_ids: list[int] | None = None, reporter: User | None = None, via_ai: bool = False) -> Incident:
    errors = validate_report(categories, priority, lat, lng, location_text, description)
    if errors:
        raise HTTPException(422, " ".join(errors))
    reporter = reporter or actor
    primary = "drainage" if "drainage" in categories else categories[0]
    inc = Incident(ref=temp_ref(), title=title[:200], description=description, original_report=original_report,
                   category=primary, categories=list(dict.fromkeys(categories)), priority=priority, status="reported",
                   location_text=location_text, ward=ward, lat=lat, lng=lng, source=source, language=language,
                   reporter_id=reporter.id, ai_extraction=ai_extraction or {}, ai_provider=ai_provider)
    if asset_ids:
        inc.assets = list(db.scalars(select(Asset).where(Asset.id.in_(asset_ids))))
    db.add(inc)
    db.flush()
    inc.ref = make_ref("INC", inc.id)
    timeline(db, f"Report received from {reporter.display_name} via {source.replace('_', ' ')}.", "reported",
             actor, incident_id=inc.id)
    audit(db, actor, "incident.create", "incident", inc.ref, {"categories": categories, "priority": priority}, via_ai=via_ai)
    return inc


def create_work_order(db: Session, actor: User, incident: Incident | None, department: Department, *, title: str,
                      category: str, priority: str, instructions: str = "", description: str = "",
                      depends_on: WorkOrder | None = None, dependency_note: str = "", via_ai: bool = False) -> WorkOrder:
    if department.is_external:
        raise HTTPException(422, "External authorities are coordinated by request, not by municipal work orders.")
    wo = WorkOrder(ref=temp_ref(), incident=incident, department_id=department.id, title=title[:200],
                   description=description or (incident.description if incident else ""), instructions=instructions,
                   category=category, priority=priority, status="created",
                   lat=incident.lat if incident else None, lng=incident.lng if incident else None,
                   location_text=incident.location_text if incident else "",
                   due_at=utcnow() + timedelta(hours=PRIORITY_DUE_HOURS.get(priority, 72)),
                   created_by_id=actor.id, depends_on=depends_on, dependency_note=dependency_note)
    db.add(wo)
    db.flush()
    wo.ref = make_ref("WO", wo.id)
    if incident:
        if department not in incident.departments:
            incident.departments.append(department)
        if incident.status == "reported":
            incident.status = "triaged"
    for i, m in enumerate(["Site inspection", "Work execution", "Completion evidence"]):
        db.add(WorkMilestone(work_order_id=wo.id, title=m, status="pending"))
    timeline(db, f"Work order {wo.ref} created for {department.name}.", "work_order_created", actor,
             incident_id=incident.id if incident else None, work_order_id=wo.id)
    if depends_on:
        timeline(db, f"{wo.ref} should follow {depends_on.ref}: {dependency_note}", "dependency", actor,
                 incident_id=incident.id if incident else None, work_order_id=wo.id, public=False)
    audit(db, actor, "work_order.create", "work_order", wo.ref,
          {"department": department.code, "incident": incident.ref if incident else None}, via_ai=via_ai)
    leads = department_leads(db, department.id)
    notify(db, [u.id for u in leads], f"New {priority} work order {wo.ref}",
           f"{title} — {wo.location_text or 'location on map'}", f"/dept/work-orders/{wo.id}", kind="work_order")
    return wo


def create_incident_with_work_orders(db: Session, actor: User, *, categories: list[str], via_ai: bool = False,
                                     **incident_fields) -> Incident:
    """The primary orchestration: parent incident + one linked work order per responsible department."""
    inc = create_incident(db, actor, categories=categories, via_ai=via_ai, **incident_fields)
    full_plan = routing.plan_work_orders(db, categories)
    for item in full_plan:
        if item["external"]:
            request_external_coordination(db, actor, inc, item["department"], item["categories"], via_ai=via_ai)
    plan = [p for p in full_plan if not p["external"]]
    created: list[WorkOrder] = []
    for item in plan:
        created.append(create_work_order(
            db, actor, inc, item["department"], title=item["title"], category=item["primary"],
            priority=inc.priority, instructions=item["instructions"], via_ai=via_ai))
    for item, wo in zip(plan, created):
        if item["depends_on_index"] is not None:
            wo.depends_on = created[item["depends_on_index"]]
            wo.dependency_note = item["dependency_note"]
            timeline(db, f"{wo.ref} should follow {wo.depends_on.ref}: {wo.dependency_note}", "dependency", actor,
                     incident_id=inc.id, work_order_id=wo.id, public=False)
    announce_routing(db, actor, inc)
    return inc


def request_external_coordination(db: Session, actor: User, inc: Incident, dept: Department, categories: list[str],
                                  via_ai: bool = False) -> None:
    """Issues owned by another authority (traffic police, power utility...): record and track a coordination request.

    The channel to the authority is SIMULATED in the demo; the command centre is notified to follow up.
    """
    if dept not in inc.departments:
        inc.departments.append(dept)
    if inc.status == "reported":
        inc.status = "triaged"
    what = ", ".join(c.replace("_", " ") for c in categories)
    timeline(db, f"Forwarded to {dept.name} ({what}). This is handled by an external authority; the municipal command "
                 "centre follows up and will update you. [Simulated channel in the demo]", "external_request", actor,
             incident_id=inc.id)
    from app.models import Role
    ops = set(db.scalars(select(User.id).join(Role).where(Role.key.in_(["command_operator", "municipal_admin"]))))
    notify(db, ops, f"Coordination needed with {dept.name}", f"{inc.ref}: {what} at {inc.location_text}",
           f"/incidents/{inc.id}", "coordination")
    audit(db, actor, "incident.external_request", "incident", inc.ref, {"authority": dept.code, "categories": categories,
                                                                          "simulated": True}, via_ai=via_ai)


def announce_routing(db: Session, actor: User, inc: Incident) -> None:
    db.flush()
    db.refresh(inc)
    if inc.work_orders:
        names = ", ".join(w.department.name for w in inc.work_orders)
        timeline(db, f"Routed to {names}.", "routed", actor, incident_id=inc.id)
    notify(db, [inc.reporter_id], f"Your report {inc.ref} is registered",
           f"We've sent it to {len(inc.work_orders)} team(s). You'll get updates here.", f"/citizen/incidents/{inc.id}", "incident")
    queue_event(db, stakeholders(db, incident=inc), "incident.updated", {"id": inc.id, "ref": inc.ref})


def recompute_incident_status(db: Session, inc: Incident, actor: User | None) -> None:
    """Roll work-order states up to the parent incident and send the citizen one consolidated update."""
    if inc.status in {"closed", "rejected", "duplicate"} or not inc.work_orders:
        return
    statuses = [w.status for w in inc.work_orders]
    active = [s for s in statuses if s != "cancelled"]
    previous = inc.status
    if active and all(s == "completed" for s in active):
        inc.status = "resolved"
        inc.resolved_at = utcnow()
    elif any(s in {"accepted", "in_progress", "paused", "blocked", "pending_verification", "completed"} for s in active):
        inc.status = "in_progress"
    elif any(s in WORK_ORDER_OPEN for s in active):
        inc.status = "triaged"
    if inc.status != previous:
        timeline(db, f"Incident status changed from {previous.replace('_', ' ')} to {inc.status.replace('_', ' ')}.",
                 "status_changed", actor, incident_id=inc.id)
        if inc.status == "resolved":
            summary = "; ".join(f"{w.department.name}: {w.title}" for w in inc.work_orders if w.status == "completed")
            notify(db, [inc.reporter_id], f"{inc.ref} has been resolved",
                   f"All work on your report is complete and verified by supervisors. {summary}. "
                   "Please rate the service and tell us if anything is still wrong.",
                   f"/citizen/incidents/{inc.id}", "resolved")
            push_update(db, inc, "update_resolved")
        elif inc.status == "in_progress" and previous in {"reported", "triaged"}:
            notify(db, [inc.reporter_id], f"Work has started on {inc.ref}",
                   "A field team is now working on your report.", f"/citizen/incidents/{inc.id}", "incident")
            push_update(db, inc, "update_started")
    queue_event(db, stakeholders(db, incident=inc), "incident.updated", {"id": inc.id, "ref": inc.ref})
