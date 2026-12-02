"""Response shaping. Role-aware: citizens never receive internal comments, internal timeline events or staff PII."""
from datetime import datetime, timedelta, timezone

import jwt

from app.core.config import get_settings
from app.models import (
    Approval, Asset, Comment, Department, Evidence, Incident, Notification, TimelineEvent, User, WorkOrder,
)


def iso(d: datetime | None) -> str | None:
    return d.isoformat() + "Z" if d else None


def file_url(ev: Evidence) -> str:
    s = get_settings()
    token = jwt.encode({"ev": ev.id, "exp": datetime.now(timezone.utc) + timedelta(hours=2)}, s.jwt_secret, algorithm=s.jwt_algorithm)
    return f"/api/files/{ev.id}?t={token}"


def user_brief(u: User | None) -> dict | None:
    if not u:
        return None
    return {"id": u.id, "name": u.display_name, "role": u.role_key, "title": u.profile.title if u.profile else "",
            "department_id": u.department_id}


def user_out(u: User) -> dict:
    p = u.profile
    return {
        "id": u.id, "email": u.email, "name": u.display_name, "role": u.role_key, "role_name": u.role.name,
        "permissions": sorted(u.permission_keys), "is_active": u.is_active, "is_demo": u.is_demo,
        "department": dept_brief(u.department), "contractor": {"id": u.contractor.id, "company_name": u.contractor.company_name} if u.contractor else None,
        "profile": {"full_name": p.full_name, "phone": p.phone, "preferred_language": p.preferred_language, "ward": p.ward,
                    "title": p.title, "address": p.address, "lat": p.lat, "lng": p.lng} if p else None,
        "created_at": iso(u.created_at), "last_login_at": iso(u.last_login_at),
    }


def dept_brief(d: Department | None) -> dict | None:
    if not d:
        return None
    return {"id": d.id, "code": d.code, "name": d.name, "color": d.color, "is_external": d.is_external}


def dept_out(d: Department) -> dict:
    return {**dept_brief(d), "description": d.description, "categories": d.categories, "contact_email": d.contact_email,
            "contact_phone": d.contact_phone, "is_simulated": d.is_simulated}


def evidence_out(e: Evidence) -> dict:
    return {"id": e.id, "kind": e.kind, "file_name": e.file_name, "mime_type": e.mime_type, "size_bytes": e.size_bytes,
            "caption": e.caption, "url": file_url(e), "uploaded_by": user_brief(e.uploaded_by), "sha256": e.sha256[:12],
            "created_at": iso(e.created_at), "work_order_id": e.work_order_id}


def asset_out(a: Asset) -> dict:
    return {"id": a.id, "code": a.code, "type": a.type, "name": a.name, "ward": a.ward, "lat": a.lat, "lng": a.lng,
            "status": a.status, "department": dept_brief(a.department), "attributes": a.attributes,
            "last_maintenance_at": iso(a.last_maintenance_at)}


def wo_brief(w: WorkOrder, citizen: bool = False) -> dict:
    out = {"id": w.id, "ref": w.ref, "title": w.title, "status": w.status, "priority": w.priority,
           "progress_pct": w.progress_pct, "department": dept_brief(w.department), "category": w.category,
           "updated_at": iso(w.updated_at), "completed_at": iso(w.completed_at)}
    if citizen:
        return out
    return {**out, "incident_id": w.incident_id, "incident_ref": w.incident.ref if w.incident else None,
            "location_text": w.location_text, "lat": w.lat, "lng": w.lng, "due_at": iso(w.due_at),
            "is_overdue": bool(w.due_at and w.due_at < datetime.utcnow() and w.status not in {"completed", "cancelled"}),
            "assignees": [user_brief(u) for u in w.active_assignees],
            "contractor": {"id": w.contractor.id, "company_name": w.contractor.company_name} if w.contractor else None,
            "depends_on": {"id": w.depends_on.id, "ref": w.depends_on.ref, "status": w.depends_on.status,
                           "department": w.depends_on.department.name} if w.depends_on else None,
            "dependency_note": w.dependency_note, "blocker": w.blocker, "created_at": iso(w.created_at),
            "is_demo_data": w.is_demo_data}


def wo_detail(w: WorkOrder, comments: list[Comment], events: list[TimelineEvent], approvals: list[Approval]) -> dict:
    return {**wo_brief(w), "description": w.description, "instructions": w.instructions,
            "started_at": iso(w.started_at),
            "incident": incident_brief(w.incident) if w.incident else None,
            "assignments": [{"id": a.id, "assignee": user_brief(a.assignee), "assigned_by": user_brief(a.assigned_by),
                             "status": a.status, "note": a.note, "accepted_at": iso(a.accepted_at), "created_at": iso(a.created_at)}
                            for a in w.assignments],
            "evidence": [evidence_out(e) for e in w.evidence],
            "milestones": [{"id": m.id, "title": m.title, "status": m.status, "completed_at": iso(m.completed_at)} for m in w.milestones],
            "comments": [comment_out(c) for c in comments],
            "timeline": [timeline_out(e) for e in events],
            "approvals": [approval_out(a) for a in approvals]}


def incident_brief(i: Incident) -> dict:
    return {"id": i.id, "ref": i.ref, "title": i.title, "category": i.category, "categories": i.categories,
            "priority": i.priority, "status": i.status, "location_text": i.location_text, "ward": i.ward,
            "lat": i.lat, "lng": i.lng, "source": i.source, "created_at": iso(i.created_at), "updated_at": iso(i.updated_at),
            "resolved_at": iso(i.resolved_at), "departments": [dept_brief(d) for d in i.departments],
            "work_order_count": len(i.work_orders),
            "work_orders_done": sum(1 for w in i.work_orders if w.status == "completed"),
            "supporters_count": i.supporters_count, "is_demo_data": i.is_demo_data}


def incident_detail(i: Incident, viewer: User, comments: list[Comment], events: list[TimelineEvent],
                    evidence: list[Evidence]) -> dict:
    citizen = viewer.role_key == "citizen"
    out = {**incident_brief(i), "description": i.description, "original_report": i.original_report,
           "language": i.language, "ai_provider": i.ai_provider,
           "reporter": {"name": i.reporter.display_name} if i.reporter and citizen else user_brief(i.reporter),
           "work_orders": [wo_brief(w, citizen=citizen) for w in i.work_orders],
           "timeline": [timeline_out(e) for e in events if e.public or not citizen],
           "comments": [comment_out(c) for c in comments if c.visibility == "public" or not citizen],
           "evidence": [evidence_out(e) for e in evidence if not citizen or e.kind != "document"],
           "citizen_rating": i.citizen_rating, "citizen_feedback": i.citizen_feedback,
           "can_rate": citizen and i.reporter_id == viewer.id and i.status == "resolved"}
    if not citizen:
        out["ai_extraction"] = i.ai_extraction
        out["assets"] = [asset_out(a) for a in i.assets]
        out["duplicate_of_id"] = i.duplicate_of_id
    return out


def timeline_out(e: TimelineEvent) -> dict:
    return {"id": e.id, "type": e.event_type, "message": e.message, "public": e.public, "actor": user_brief(e.actor),
            "work_order_id": e.work_order_id, "created_at": iso(e.created_at)}


def comment_out(c: Comment) -> dict:
    return {"id": c.id, "body": c.body, "visibility": c.visibility, "author": user_brief(c.author), "created_at": iso(c.created_at),
            "work_order_id": c.work_order_id}


def approval_out(a: Approval) -> dict:
    w = a.work_order
    return {"id": a.id, "kind": a.kind, "status": a.status, "summary": a.summary, "details": a.details,
            "decision_note": a.decision_note, "requested_by": user_brief(a.requested_by), "decided_by": user_brief(a.decided_by),
            "created_at": iso(a.created_at), "decided_at": iso(a.decided_at), "department_id": a.department_id,
            "work_order": {"id": w.id, "ref": w.ref, "title": w.title, "status": w.status,
                           "evidence": [evidence_out(e) for e in w.evidence],
                           "incident_ref": w.incident.ref if w.incident else None} if w else None}


def notification_out(n: Notification) -> dict:
    return {"id": n.id, "kind": n.kind, "title": n.title, "body": n.body, "link": n.link, "is_read": n.is_read,
            "created_at": iso(n.created_at)}
