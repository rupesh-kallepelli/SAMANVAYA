from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require
from app.demo_city import geocode, nearest_ward
from app.models import Comment, Department, Evidence, Incident, TimelineEvent, User, WorkOrder, incident_departments
from app.models.constants import INCIDENT_CATEGORIES
from app.schemas.serializers import comment_out, incident_brief, incident_detail, wo_brief
from app.services import incidents as svc
from app.services.assistant_push import push_update
from app.services.access import get_incident_or_404, incident_scope
from app.services.common import audit, commit, notify, queue_event, stakeholders, timeline

router = APIRouter(prefix="/api/incidents", tags=["incidents"])

Cat = Literal[tuple(INCIDENT_CATEGORIES)]  # type: ignore[valid-type]


class IncidentCreateIn(BaseModel):
    """Manual report form (the assistant path is /api/assistant)."""
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=8, max_length=4000)
    categories: list[Cat] = Field(min_length=1, max_length=6)
    priority: Literal["low", "medium", "high", "critical"] = "medium"
    location_text: str = Field(default="", max_length=255)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    photo_ids: list[int] = Field(default_factory=list)
    duplicate_of: str | None = None  # citizen confirmed it's the same as an existing incident


class IncidentUpdateIn(BaseModel):
    status: Literal["reported", "triaged", "in_progress", "resolved", "closed", "rejected"] | None = None
    priority: Literal["low", "medium", "high", "critical"] | None = None
    reason: str = Field(default="", max_length=1000)


class CommentIn(BaseModel):
    body: str = Field(min_length=1, max_length=2000)
    visibility: Literal["public", "internal"] = "internal"


class FeedbackIn(BaseModel):
    rating: int = Field(ge=1, le=5)
    feedback: str = Field(default="", max_length=1000)
    still_unresolved: bool = False


class MergeIn(BaseModel):
    duplicate_of: str = Field(pattern=r"^INC-\d{4}-\d{3,6}$")


class DupCheckIn(BaseModel):
    categories: list[Cat] = Field(min_length=1)
    lat: float
    lng: float


class StaffWorkOrderIn(BaseModel):
    department_id: int
    title: str = Field(min_length=3, max_length=200)
    category: Cat
    priority: Literal["low", "medium", "high", "critical"] = "medium"
    instructions: str = Field(default="", max_length=2000)
    depends_on_id: int | None = None
    dependency_note: str = Field(default="", max_length=500)


@router.get("")
def list_incidents(
    status: str | None = None, priority: str | None = None, category: str | None = None,
    department_id: int | None = None, ward: str | None = None, q: str | None = None,
    date_from: datetime | None = None, date_to: datetime | None = None, mine: bool = False,
    limit: int = Query(100, le=500), offset: int = 0,
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    stmt = incident_scope(select(Incident), user)
    if mine:
        stmt = stmt.where(Incident.reporter_id == user.id)
    if status:
        stmt = stmt.where(Incident.status.in_(status.split(",")))
    if priority:
        stmt = stmt.where(Incident.priority.in_(priority.split(",")))
    if category:
        stmt = stmt.where(Incident.category.in_(category.split(",")))
    if ward:
        stmt = stmt.where(Incident.ward == ward)
    if department_id:
        stmt = stmt.where(Incident.id.in_(select(incident_departments.c.incident_id)
                                          .where(incident_departments.c.department_id == department_id)))
    if date_from:
        stmt = stmt.where(Incident.created_at >= date_from)
    if date_to:
        stmt = stmt.where(Incident.created_at <= date_to)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(Incident.ref.ilike(like), Incident.title.ilike(like), Incident.location_text.ilike(like)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.scalars(stmt.order_by(Incident.created_at.desc()).limit(limit).offset(offset)).all()
    return {"total": total, "items": [incident_brief(i) for i in rows]}


@router.post("", dependencies=[Depends(require("incident.create"))])
def create_incident(body: IncidentCreateIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    lat, lng, ward = body.lat, body.lng, ""
    if lat is None and body.location_text:
        g = geocode(body.location_text)
        if g:
            lat, lng, ward = g[0], g[1], g[2]
    if lat is not None:
        ward = ward or nearest_ward(lat, lng)
    if body.duplicate_of:
        inc = db.scalar(select(Incident).where(Incident.ref == body.duplicate_of))
        if not inc:
            raise HTTPException(404, "Incident not found")
        inc.supporters_count += 1
        timeline(db, f"Another resident ({user.display_name}) reported the same problem.", "supporter", user, incident_id=inc.id)
        audit(db, user, "incident.support", "incident", inc.ref)
        commit(db)
        return {"merged": True, "incident": incident_brief(inc)}
    inc = svc.create_incident_with_work_orders(
        db, user, categories=list(body.categories), title=body.title, description=body.description,
        original_report=body.description, priority=body.priority, location_text=body.location_text, ward=ward,
        lat=lat, lng=lng, source="staff" if user.role_key != "citizen" else "citizen_app")
    for pid in body.photo_ids:
        ev = db.get(Evidence, pid)
        if ev and ev.uploaded_by_id == user.id and ev.incident_id is None and ev.work_order_id is None:
            ev.incident_id = inc.id
    commit(db)
    return {"merged": False, "incident": incident_brief(inc)}


@router.post("/check-duplicates")
def check_duplicates(body: DupCheckIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return {"possible_duplicates": svc.find_duplicates(db, list(body.categories), body.lat, body.lng)}


@router.get("/{incident_id}")
def get_incident(incident_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    inc = get_incident_or_404(db, user, incident_id)
    comments = list(db.scalars(select(Comment).where(Comment.incident_id == inc.id).order_by(Comment.created_at)))
    events = list(db.scalars(select(TimelineEvent).where(TimelineEvent.incident_id == inc.id).order_by(TimelineEvent.created_at)))
    evidence = list(db.scalars(select(Evidence).where(Evidence.incident_id == inc.id).order_by(Evidence.created_at)))
    return incident_detail(inc, user, comments, events, evidence)


@router.patch("/{incident_id}", dependencies=[Depends(require("incident.update"))])
def update_incident(incident_id: str, body: IncidentUpdateIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    inc = get_incident_or_404(db, user, incident_id)
    changes = {}
    if body.priority and body.priority != inc.priority:
        changes["priority"] = [inc.priority, body.priority]
        timeline(db, f"Priority changed from {inc.priority} to {body.priority}." + (f" {body.reason}" if body.reason else ""),
                 "priority_changed", user, incident_id=inc.id, public=False)
        inc.priority = body.priority
    if body.status and body.status != inc.status:
        if body.status in {"rejected", "closed"} and not body.reason.strip():
            raise HTTPException(422, "Give a reason when closing or rejecting an incident.")
        changes["status"] = [inc.status, body.status]
        timeline(db, f"Status set to {body.status.replace('_', ' ')} by {user.display_name}." + (f" {body.reason}" if body.reason else ""),
                 "status_changed", user, incident_id=inc.id)
        inc.status = body.status
        if body.status in {"rejected", "closed", "resolved"}:
            notify(db, [inc.reporter_id], f"{inc.ref} is now {body.status}", body.reason or "", f"/citizen/incidents/{inc.id}", "incident")
    audit(db, user, "incident.update", "incident", inc.ref, changes)
    queue_event(db, stakeholders(db, incident=inc), "incident.updated", {"id": inc.id})
    commit(db)
    return incident_brief(inc)


@router.post("/{incident_id}/comments")
def add_comment(incident_id: str, body: CommentIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    inc = get_incident_or_404(db, user, incident_id)
    vis = "public" if user.role_key == "citizen" else body.visibility
    c = Comment(incident_id=inc.id, author_id=user.id, body=body.body, visibility=vis)
    db.add(c)
    if vis == "public" and user.role_key != "citizen":
        notify(db, [inc.reporter_id], f"New message on {inc.ref}", body.body[:200], f"/citizen/incidents/{inc.id}", "message")
        push_update(db, inc, "update_message", message=body.body[:400])
    audit(db, user, "comment.create", "incident", inc.ref, {"visibility": vis})
    queue_event(db, stakeholders(db, incident=inc), "incident.updated", {"id": inc.id})
    commit(db)
    return comment_out(c)


@router.post("/{incident_id}/feedback")
def feedback(incident_id: str, body: FeedbackIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    inc = get_incident_or_404(db, user, incident_id)
    if inc.reporter_id != user.id:
        raise HTTPException(403, "Only the person who reported this can rate it.")
    if inc.status != "resolved":
        raise HTTPException(409, "You can rate the service once the incident is resolved.")
    inc.citizen_rating, inc.citizen_feedback = body.rating, body.feedback
    if body.still_unresolved:
        inc.status = "in_progress"
        timeline(db, f"Citizen reports the problem is not fully fixed: {body.feedback}", "reopened", user, incident_id=inc.id)
        for d in inc.departments:
            from app.services.common import department_leads
            notify(db, [u.id for u in department_leads(db, d.id)], f"{inc.ref} reopened by citizen", body.feedback,
                   f"/incidents/{inc.id}", "reopened")
    else:
        inc.status = "closed"
        timeline(db, f"Citizen rated the service {body.rating}/5 and closed the incident.", "closed", user, incident_id=inc.id)
    audit(db, user, "incident.feedback", "incident", inc.ref, {"rating": body.rating, "reopened": body.still_unresolved})
    queue_event(db, stakeholders(db, incident=inc), "incident.updated", {"id": inc.id})
    commit(db)
    return incident_brief(inc)


@router.post("/{incident_id}/merge", dependencies=[Depends(require("incident.merge"))])
def merge(incident_id: str, body: MergeIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    inc = get_incident_or_404(db, user, incident_id)
    target = get_incident_or_404(db, user, body.duplicate_of)
    if target.id == inc.id:
        raise HTTPException(422, "An incident cannot be a duplicate of itself.")
    inc.status, inc.duplicate_of_id = "duplicate", target.id
    target.supporters_count += 1 + inc.supporters_count
    for w in inc.work_orders:
        if w.status in {"created", "assigned"}:
            w.status = "cancelled"
    timeline(db, f"Marked as duplicate of {target.ref} by {user.display_name}.", "duplicate", user, incident_id=inc.id)
    timeline(db, f"{inc.ref} was merged into this incident.", "merged", user, incident_id=target.id)
    notify(db, [inc.reporter_id], f"{inc.ref} merged into {target.ref}",
           "Your report is being handled together with an existing report of the same problem.", f"/citizen/incidents/{target.id}")
    audit(db, user, "incident.merge", "incident", inc.ref, {"into": target.ref})
    commit(db)
    return incident_brief(inc)


@router.post("/{incident_id}/work-orders", dependencies=[Depends(require("work_order.create"))])
def add_work_order(incident_id: str, body: StaffWorkOrderIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    inc = get_incident_or_404(db, user, incident_id)
    dept = db.get(Department, body.department_id)
    if not dept:
        raise HTTPException(404, "Department not found")
    dep = db.get(WorkOrder, body.depends_on_id) if body.depends_on_id else None
    wo = svc.create_work_order(db, user, inc, dept, title=body.title, category=body.category, priority=body.priority,
                               instructions=body.instructions, depends_on=dep, dependency_note=body.dependency_note)
    queue_event(db, stakeholders(db, incident=inc), "incident.updated", {"id": inc.id})
    commit(db)
    return wo_brief(wo)
