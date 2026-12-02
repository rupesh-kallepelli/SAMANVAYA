"""Work-order lifecycle and approvals. All permission checks happen here, server side."""
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import utcnow
from app.models import Approval, ApprovalRule, Assignment, Contractor, User, WorkOrder
from app.services.access import is_assignee, manages_department
from app.services.common import audit, department_leads, notify, queue_event, stakeholders, timeline
from app.services.incidents import recompute_incident_status

# action -> (allowed from-statuses, to-status)
TRANSITIONS = {
    "accept": ({"assigned"}, "accepted"),
    "start": ({"assigned", "accepted", "paused"}, "in_progress"),
    "pause": ({"in_progress"}, "paused"),
    "resume": ({"paused", "blocked"}, "in_progress"),
    "block": ({"accepted", "in_progress", "paused"}, "blocked"),
}


def _touch(db: Session, wo: WorkOrder, actor: User | None) -> None:
    db.flush()
    if wo.incident:
        recompute_incident_status(db, wo.incident, actor)
    queue_event(db, stakeholders(db, work_order=wo), "work_order.updated", {"id": wo.id, "ref": wo.ref, "status": wo.status})


def _milestone(wo: WorkOrder, title: str, status: str) -> None:
    for m in wo.milestones:
        if m.title == title and m.status not in {"approved"}:
            m.status = status
            if status in {"approved", "submitted"}:
                m.completed_at = utcnow()


def assign(db: Session, actor: User, wo: WorkOrder, *, assignee_ids: list[int] | None = None,
           contractor_id: int | None = None, note: str = "", via_ai: bool = False) -> WorkOrder:
    if not actor.can("work_order.assign") or not manages_department(actor, wo.department_id):
        raise HTTPException(403, "Only a supervisor of the responsible department can assign this work order.")
    if wo.status in {"completed", "cancelled"}:
        raise HTTPException(409, "This work order is already closed.")
    if not assignee_ids and not contractor_id:
        raise HTTPException(422, "Choose at least one employee or a contractor.")
    names = []
    for uid in assignee_ids or []:
        u = db.get(User, uid)
        if not u or u.department_id != wo.department_id or u.role_key != "field_employee" or not u.is_active:
            raise HTTPException(422, "Assignees must be active field employees of this department.")
        if any(a.assignee_id == uid and a.status == "active" for a in wo.assignments):
            continue
        db.add(Assignment(work_order_id=wo.id, assignee_id=uid, assigned_by_id=actor.id, note=note))
        names.append(u.display_name)
        notify(db, [uid], f"New assignment {wo.ref} ({wo.priority})", f"{wo.title} — {wo.location_text}",
               f"/field/tasks/{wo.id}", "assignment")
    if contractor_id:
        c = db.get(Contractor, contractor_id)
        if not c or not c.is_active:
            raise HTTPException(422, "Unknown contractor.")
        wo.contractor_id = c.id
        names.append(c.company_name)
        cu = list(db.scalars(select(User.id).where(User.contractor_id == c.id)))
        notify(db, cu, f"Work order {wo.ref} awarded", wo.title, f"/contractor/work-orders/{wo.id}", "assignment")
    if wo.status in {"created", "rejected"}:
        wo.status = "assigned"
    timeline(db, f"Assigned to {', '.join(names)} by {actor.display_name}.", "assigned", actor,
             incident_id=wo.incident_id, work_order_id=wo.id)
    audit(db, actor, "work_order.assign", "work_order", wo.ref, {"assignees": assignee_ids, "contractor": contractor_id}, via_ai)
    db.flush()
    db.refresh(wo)
    _touch(db, wo, actor)
    return wo


def transition(db: Session, actor: User, wo: WorkOrder, action: str, note: str = "", via_ai: bool = False) -> WorkOrder:
    if action not in TRANSITIONS:
        raise HTTPException(422, f"Unknown action '{action}'.")
    if not (is_assignee(actor, wo) or manages_department(actor, wo.department_id)):
        raise HTTPException(403, "Only the assigned team or its supervisor can update this work order.")
    allowed, target = TRANSITIONS[action]
    if wo.status not in allowed:
        raise HTTPException(409, f"Cannot {action} a work order that is {wo.status.replace('_', ' ')}.")
    if action == "block" and not note.strip():
        raise HTTPException(422, "Describe the obstacle so the supervisor can help.")
    previous = wo.status
    wo.status = target
    now = utcnow()
    if action == "accept":
        for a in wo.assignments:
            if a.assignee_id == actor.id and a.status == "active":
                a.accepted_at = now
    if action == "start":
        wo.started_at = wo.started_at or now
        wo.progress_pct = max(wo.progress_pct, 10)
        _milestone(wo, "Site inspection", "approved")
        _milestone(wo, "Work execution", "in_progress")
    if action == "block":
        wo.blocker = note
        notify(db, [u.id for u in department_leads(db, wo.department_id)], f"Obstacle reported on {wo.ref}", note,
               f"/dept/work-orders/{wo.id}", "blocker")
    if action == "resume":
        wo.blocker = ""
    msg = {
        "accept": f"{actor.display_name} accepted the assignment.",
        "start": f"{actor.display_name} started work on site.",
        "pause": f"Work paused by {actor.display_name}." + (f" {note}" if note else ""),
        "resume": f"Work resumed by {actor.display_name}.",
        "block": f"Obstacle reported: {note}",
    }[action]
    timeline(db, msg, f"work_{action}", actor, incident_id=wo.incident_id, work_order_id=wo.id,
             public=action in {"start", "block"})
    audit(db, actor, f"work_order.{action}", "work_order", wo.ref, {"from": previous, "to": target, "note": note}, via_ai)
    _touch(db, wo, actor)
    return wo


def update_progress(db: Session, actor: User, wo: WorkOrder, progress_pct: int, note: str = "", via_ai: bool = False) -> WorkOrder:
    if not (is_assignee(actor, wo) or manages_department(actor, wo.department_id)):
        raise HTTPException(403, "Only the assigned team can update progress.")
    if wo.status != "in_progress":
        raise HTTPException(409, "Start the work before updating progress.")
    if not 0 <= progress_pct <= 95:
        raise HTTPException(422, "Progress must be between 0 and 95%. Submit completion for verification to finish.")
    wo.progress_pct = progress_pct
    timeline(db, f"Progress {progress_pct}%" + (f": {note}" if note else ""), "progress", actor,
             incident_id=wo.incident_id, work_order_id=wo.id, public=False)
    audit(db, actor, "work_order.progress", "work_order", wo.ref, {"progress": progress_pct, "note": note}, via_ai)
    _touch(db, wo, actor)
    return wo


def request_approval(db: Session, actor: User, wo: WorkOrder, kind: str, summary: str, details: dict | None = None,
                     via_ai: bool = False) -> Approval:
    if not actor.can("approval.request") or not (is_assignee(actor, wo) or manages_department(actor, wo.department_id)):
        raise HTTPException(403, "You cannot request approvals on this work order.")
    if kind == "payment_release" and not actor.contractor_id:
        raise HTTPException(422, "Payment release is requested by the contractor and decided by officials only.")
    if any(a.kind == kind and a.status == "pending" and a.work_order_id == wo.id for a in _pending(db, wo)):
        raise HTTPException(409, "A request of this type is already waiting for a decision.")
    if kind == "completion_verification":
        if wo.status != "in_progress":
            raise HTTPException(409, "Work must be in progress to submit it for verification.")
        rule = db.scalar(select(ApprovalRule).where(ApprovalRule.approval_kind == kind))
        if (rule is None or rule.requires_evidence) and not wo.evidence:
            raise HTTPException(422, "Upload at least one photo of the completed work before requesting verification.")
        wo.status = "pending_verification"
        wo.progress_pct = 95
        _milestone(wo, "Work execution", "approved")
        _milestone(wo, "Completion evidence", "submitted")
    appr = Approval(kind=kind, work_order_id=wo.id, incident_id=wo.incident_id, department_id=wo.department_id,
                    requested_by_id=actor.id, summary=summary, details=details or {})
    db.add(appr)
    db.flush()
    notify(db, [u.id for u in department_leads(db, wo.department_id)],
           f"{kind.replace('_', ' ').capitalize()} requested on {wo.ref}", summary, "/dept/approvals", "approval")
    timeline(db, f"{actor.display_name} requested {kind.replace('_', ' ')}: {summary}", "approval_requested", actor,
             incident_id=wo.incident_id, work_order_id=wo.id, public=kind == "completion_verification")
    audit(db, actor, "approval.request", "approval", appr.id, {"kind": kind, "work_order": wo.ref}, via_ai)
    _touch(db, wo, actor)
    return appr


def _pending(db: Session, wo: WorkOrder) -> list[Approval]:
    return list(db.scalars(select(Approval).where(Approval.work_order_id == wo.id, Approval.status == "pending")))


def decide_approval(db: Session, actor: User, appr: Approval, approve: bool, note: str = "") -> Approval:
    """Human-only decision. The AI tool layer never calls this function."""
    rule = db.scalar(select(ApprovalRule).where(ApprovalRule.approval_kind == appr.kind))
    allowed_roles = set(rule.approver_roles) if rule else {"dept_supervisor", "dept_admin"}
    if actor.role_key not in allowed_roles or not actor.can("approval.decide"):
        raise HTTPException(403, "Your role cannot decide this type of request.")
    if actor.role_key != "municipal_admin" and actor.department_id != appr.department_id:
        raise HTTPException(403, "This request belongs to another department.")
    if appr.status != "pending":
        raise HTTPException(409, "This request has already been decided.")
    if appr.requested_by_id == actor.id:
        raise HTTPException(403, "You cannot approve your own request.")
    if not approve and not note.strip():
        raise HTTPException(422, "Please give a reason when rejecting, so the team knows what to fix.")
    appr.status = "approved" if approve else "rejected"
    appr.decided_by_id = actor.id
    appr.decided_at = utcnow()
    appr.decision_note = note
    wo = appr.work_order
    if wo and appr.kind == "completion_verification":
        if approve:
            wo.status = "completed"
            wo.progress_pct = 100
            wo.completed_at = utcnow()
            _milestone(wo, "Completion evidence", "approved")
            for a in wo.assignments:
                if a.status == "active":
                    a.status = "completed"
            timeline(db, f"Completion verified by {actor.display_name}. Work order closed.", "verified", actor,
                     incident_id=wo.incident_id, work_order_id=wo.id)
        else:
            wo.status = "in_progress"
            wo.progress_pct = 80
            _milestone(wo, "Completion evidence", "rejected")
            timeline(db, f"Verification returned for rework: {note}", "rework", actor, incident_id=wo.incident_id,
                     work_order_id=wo.id, public=False)
    elif wo:
        timeline(db, f"{appr.kind.replace('_', ' ').capitalize()} {appr.status} by {actor.display_name}."
                 + (f" {note}" if note else ""), "approval_decided", actor, incident_id=wo.incident_id,
                 work_order_id=wo.id, public=False)
    notify(db, [appr.requested_by_id], f"Request {appr.status}: {wo.ref if wo else ''}",
           note or f"Your {appr.kind.replace('_', ' ')} request was {appr.status}.",
           f"/field/tasks/{wo.id}" if wo else "", "approval")
    audit(db, actor, f"approval.{appr.status}", "approval", appr.id, {"kind": appr.kind, "note": note})
    if wo:
        _touch(db, wo, actor)
    return appr


def cancel(db: Session, actor: User, wo: WorkOrder, reason: str) -> WorkOrder:
    if not manages_department(actor, wo.department_id) and not actor.can("incident.read.all"):
        raise HTTPException(403, "Only the department supervisor can cancel this work order.")
    if not reason.strip():
        raise HTTPException(422, "A reason is required to cancel a work order.")
    wo.status = "cancelled"
    timeline(db, f"Work order cancelled by {actor.display_name}: {reason}", "cancelled", actor,
             incident_id=wo.incident_id, work_order_id=wo.id)
    audit(db, actor, "work_order.cancel", "work_order", wo.ref, {"reason": reason})
    _touch(db, wo, actor)
    return wo
