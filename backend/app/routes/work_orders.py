from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.database import get_db, utcnow
from app.core.deps import get_current_user, require
from app.models import Approval, Assignment, Comment, Contractor, Role, TimelineEvent, User, WorkMilestone, WorkOrder
from app.models.constants import WORK_ORDER_OPEN
from app.schemas.serializers import comment_out, evidence_out, user_brief, wo_brief, wo_detail
from app.services import evidence as evidence_svc
from app.services import work_orders as svc
from app.services.access import get_work_order_or_404, is_assignee, manages_department, work_order_scope
from app.services.common import audit, commit, department_leads, notify, queue_event, stakeholders, timeline

router = APIRouter(prefix="/api/work-orders", tags=["work orders"])


class AssignIn(BaseModel):
    assignee_ids: list[int] = Field(default_factory=list)
    contractor_id: int | None = None
    note: str = Field(default="", max_length=500)


class ActionIn(BaseModel):
    note: str = Field(default="", max_length=1000)


class ProgressIn(BaseModel):
    progress_pct: int = Field(ge=0, le=95)
    note: str = Field(default="", max_length=1000)


class ApprovalRequestIn(BaseModel):
    kind: Literal["completion_verification", "resource_request", "inspection", "milestone", "extension", "payment_release"]
    summary: str = Field(min_length=5, max_length=1000)
    details: dict = Field(default_factory=dict)


class CommentIn(BaseModel):
    body: str = Field(min_length=1, max_length=2000)


class MilestoneIn(BaseModel):
    status: Literal["in_progress", "submitted"]


def _detail(db: Session, wo: WorkOrder) -> dict:
    comments = list(db.scalars(select(Comment).where(Comment.work_order_id == wo.id).order_by(Comment.created_at)))
    events = list(db.scalars(select(TimelineEvent).where(TimelineEvent.work_order_id == wo.id).order_by(TimelineEvent.created_at)))
    approvals = list(db.scalars(select(Approval).where(Approval.work_order_id == wo.id).order_by(Approval.created_at.desc())))
    return wo_detail(wo, comments, events, approvals)


@router.get("")
def list_work_orders(
    status: str | None = None, priority: str | None = None, department_id: int | None = None,
    assigned_to_me: bool = False, open_only: bool = False, q: str | None = None, overdue: bool = False,
    limit: int = Query(100, le=500), offset: int = 0,
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    stmt = work_order_scope(select(WorkOrder), user)
    if assigned_to_me:
        conds = [WorkOrder.id.in_(select(Assignment.work_order_id).where(Assignment.assignee_id == user.id,
                                                                          Assignment.status != "released"))]
        if user.contractor_id:
            conds.append(WorkOrder.contractor_id == user.contractor_id)
        stmt = stmt.where(or_(*conds))
    if status:
        stmt = stmt.where(WorkOrder.status.in_(status.split(",")))
    if open_only:
        stmt = stmt.where(WorkOrder.status.in_(WORK_ORDER_OPEN))
    if priority:
        stmt = stmt.where(WorkOrder.priority.in_(priority.split(",")))
    if department_id:
        stmt = stmt.where(WorkOrder.department_id == department_id)
    if overdue:
        stmt = stmt.where(WorkOrder.due_at < utcnow(), WorkOrder.status.in_(WORK_ORDER_OPEN))
    if q:
        stmt = stmt.where(or_(WorkOrder.ref.ilike(f"%{q}%"), WorkOrder.title.ilike(f"%{q}%")))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    prio = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    rows = db.scalars(stmt.order_by(WorkOrder.created_at.desc()).limit(limit).offset(offset)).all()
    rows = sorted(rows, key=lambda w: (w.status in {"completed", "cancelled"}, prio.get(w.priority, 9)))
    return {"total": total, "items": [wo_brief(w) for w in rows]}


@router.get("/{wo_id}")
def get_work_order(wo_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    wo = get_work_order_or_404(db, user, wo_id)
    out = _detail(db, wo)
    out["permissions"] = {
        "can_assign": user.can("work_order.assign") and manages_department(user, wo.department_id),
        "can_work": is_assignee(user, wo) or manages_department(user, wo.department_id),
        "is_assignee": is_assignee(user, wo),
        "can_verify": user.can("approval.decide") and manages_department(user, wo.department_id),
    }
    return out


@router.get("/{wo_id}/assignable")
def assignable(wo_id: str, user: User = Depends(require("work_order.assign")), db: Session = Depends(get_db)):
    wo = get_work_order_or_404(db, user, wo_id)
    staff = db.scalars(select(User).join(Role).where(User.department_id == wo.department_id, Role.key == "field_employee",
                                                     User.is_active.is_(True)))
    out = []
    for u in staff:
        load = db.scalar(select(func.count()).select_from(Assignment).join(WorkOrder).where(
            Assignment.assignee_id == u.id, Assignment.status == "active", WorkOrder.status.in_(WORK_ORDER_OPEN)))
        out.append({**user_brief(u), "open_tasks": load or 0, "ward": u.profile.ward if u.profile else ""})
    contractors = db.scalars(select(Contractor).where(Contractor.is_active.is_(True),
                                                      or_(Contractor.department_id == wo.department_id, Contractor.department_id.is_(None))))
    return {"staff": sorted(out, key=lambda r: r["open_tasks"]),
            "contractors": [{"id": c.id, "company_name": c.company_name, "specialization": c.specialization, "rating": c.rating}
                            for c in contractors]}


@router.post("/{wo_id}/assign")
def assign(wo_id: str, body: AssignIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    wo = get_work_order_or_404(db, user, wo_id)
    svc.assign(db, user, wo, assignee_ids=body.assignee_ids, contractor_id=body.contractor_id, note=body.note)
    commit(db)
    return wo_brief(wo)


@router.post("/{wo_id}/actions/{action}")
def action(wo_id: str, action: Literal["accept", "start", "pause", "resume", "block"], body: ActionIn,
           user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    wo = get_work_order_or_404(db, user, wo_id)
    svc.transition(db, user, wo, action, body.note)
    commit(db)
    return wo_brief(wo)


@router.post("/{wo_id}/progress")
def progress(wo_id: str, body: ProgressIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    wo = get_work_order_or_404(db, user, wo_id)
    svc.update_progress(db, user, wo, body.progress_pct, body.note)
    commit(db)
    return wo_brief(wo)


@router.post("/{wo_id}/evidence")
async def upload_evidence(wo_id: str, file: UploadFile = File(...), kind: str = Form("photo"), caption: str = Form(""),
                          lat: float | None = Form(None), lng: float | None = Form(None),
                          user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    wo = get_work_order_or_404(db, user, wo_id)
    ev = await evidence_svc.save_evidence(db, user, file, work_order=wo, kind=kind, caption=caption, lat=lat, lng=lng)
    commit(db)
    return evidence_out(ev)


@router.post("/{wo_id}/approvals")
def request_approval(wo_id: str, body: ApprovalRequestIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    wo = get_work_order_or_404(db, user, wo_id)
    a = svc.request_approval(db, user, wo, body.kind, body.summary, body.details)
    commit(db)
    return {"id": a.id, "status": a.status}


@router.post("/{wo_id}/resource-request")
def resource_request(wo_id: str, body: ActionIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    wo = get_work_order_or_404(db, user, wo_id)
    if not body.note.strip():
        raise HTTPException(422, "Describe what you need (equipment, people, materials).")
    a = svc.request_approval(db, user, wo, "resource_request", body.note)
    commit(db)
    return {"id": a.id, "status": a.status}


@router.post("/{wo_id}/cancel")
def cancel(wo_id: str, body: ActionIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    wo = get_work_order_or_404(db, user, wo_id)
    svc.cancel(db, user, wo, body.note)
    commit(db)
    return wo_brief(wo)


@router.post("/{wo_id}/comments")
def comment(wo_id: str, body: CommentIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    wo = get_work_order_or_404(db, user, wo_id)
    c = Comment(work_order_id=wo.id, incident_id=wo.incident_id, author_id=user.id, body=body.body, visibility="internal")
    db.add(c)
    recipients = {a.assignee_id for a in wo.assignments if a.status == "active"} | {u.id for u in department_leads(db, wo.department_id)}
    recipients.discard(user.id)
    notify(db, recipients, f"New message on {wo.ref}", body.body[:200], f"/dept/work-orders/{wo.id}", "message")
    audit(db, user, "comment.create", "work_order", wo.ref)
    queue_event(db, stakeholders(db, work_order=wo), "work_order.updated", {"id": wo.id})
    commit(db)
    return comment_out(c)


@router.post("/{wo_id}/milestones/{milestone_id}")
def milestone(wo_id: str, milestone_id: int, body: MilestoneIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    wo = get_work_order_or_404(db, user, wo_id)
    if not is_assignee(user, wo):
        raise HTTPException(403, "Only the assigned team can update milestones.")
    m = db.get(WorkMilestone, milestone_id)
    if not m or m.work_order_id != wo.id:
        raise HTTPException(404, "Milestone not found")
    if m.status == "approved":
        raise HTTPException(409, "This milestone is already approved.")
    m.status = body.status
    if body.status == "submitted":
        m.completed_at = utcnow()
        svc.request_approval(db, user, wo, "milestone", f"Milestone submitted: {m.title}", {"milestone_id": m.id})
    timeline(db, f"Milestone '{m.title}' marked {body.status.replace('_', ' ')}.", "milestone", user,
             incident_id=wo.incident_id, work_order_id=wo.id, public=False)
    audit(db, user, "milestone.update", "work_order", wo.ref, {"milestone": m.title, "status": body.status})
    commit(db)
    return {"id": m.id, "status": m.status}
