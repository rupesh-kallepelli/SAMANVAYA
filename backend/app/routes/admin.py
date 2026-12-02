"""Administration and governance. Every change is audited; sensitive changes need admin permissions."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.provider import get_provider
from app.core.database import get_db
from app.core.deps import get_current_user, require
from app.core.security import hash_password
from app.models import (
    AIToolLog, ApprovalRule, AuditLog, Department, EscalationPolicy, Integration, Permission, Profile, Role,
    ServiceConfig, ServiceRequest, User,
)
from app.models.constants import ROLE_KEYS
from app.schemas.serializers import dept_out, iso, user_brief, user_out
from app.services.common import audit, commit, notify

router = APIRouter(prefix="/api/admin", tags=["admin"])
public = APIRouter(prefix="/api", tags=["services"])


class UserCreateIn(BaseModel):
    email: str = Field(max_length=160, pattern=r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")
    full_name: str = Field(min_length=2, max_length=120)
    role: Literal[tuple(ROLE_KEYS)]  # type: ignore[valid-type]
    department_id: int | None = None
    contractor_id: int | None = None
    password: str = Field(min_length=8, max_length=200)
    title: str = Field(default="", max_length=120)


class UserUpdateIn(BaseModel):
    role: Literal[tuple(ROLE_KEYS)] | None = None  # type: ignore[valid-type]
    department_id: int | None = None
    is_active: bool | None = None
    title: str | None = Field(default=None, max_length=120)


class RolePermissionsIn(BaseModel):
    permissions: list[str]


class DepartmentIn(BaseModel):
    code: str = Field(min_length=2, max_length=16, pattern=r"^[A-Z0-9_]+$")
    name: str = Field(min_length=3, max_length=120)
    description: str = Field(default="", max_length=1000)
    responsibilities: list[str] = Field(default_factory=list)
    contact_email: str = Field(default="", max_length=120)
    contact_phone: str = Field(default="", max_length=40)
    is_external: bool = False
    color: str = Field(default="#315C49", pattern=r"^#[0-9A-Fa-f]{6}$")


class ApprovalRuleIn(BaseModel):
    approver_roles: list[Literal["dept_supervisor", "dept_admin", "municipal_admin"]] = Field(min_length=1)
    requires_evidence: bool = False


class EscalationIn(BaseModel):
    response_hours: int = Field(ge=1, le=720)
    resolution_hours: int = Field(ge=1, le=2160)
    escalate_to_role: Literal["dept_supervisor", "dept_admin", "command_operator", "municipal_admin"]


class ServiceConfigIn(BaseModel):
    is_enabled: bool | None = None
    sla_days: int | None = Field(default=None, ge=1, le=365)


class IntegrationIn(BaseModel):
    status: Literal["active", "inactive"]


class ServiceRequestIn(BaseModel):
    service_key: str = Field(max_length=60)
    details: dict = Field(default_factory=dict)


class ServiceReviewIn(BaseModel):
    status: Literal["under_review", "approved", "rejected", "completed"]
    staff_note: str = Field(default="", max_length=1000)


# ---------------------------------------------------------------- users
@router.get("/users", dependencies=[Depends(require("admin.users"))])
def users(role: str | None = None, q: str | None = None, db: Session = Depends(get_db)):
    stmt = select(User).join(Role)
    if role:
        stmt = stmt.where(Role.key == role)
    if q:
        stmt = stmt.join(Profile).where(Profile.full_name.ilike(f"%{q}%") | User.email.ilike(f"%{q}%"))
    return [user_out(u) for u in db.scalars(stmt.order_by(User.id).limit(300))]


@router.post("/users")
def create_user(body: UserCreateIn, actor: User = Depends(require("admin.users")), db: Session = Depends(get_db)):
    if db.scalar(select(User).where(User.email == body.email.lower())):
        raise HTTPException(409, "Email already in use")
    if body.role == "system_admin" and actor.role_key != "system_admin":
        raise HTTPException(403, "Only a system administrator can create system administrators.")
    role = db.scalar(select(Role).where(Role.key == body.role))
    u = User(email=body.email.lower(), password_hash=hash_password(body.password), role_id=role.id,
             department_id=body.department_id, contractor_id=body.contractor_id)
    db.add(u)
    db.flush()
    db.add(Profile(user_id=u.id, full_name=body.full_name, title=body.title))
    audit(db, actor, "admin.user.create", "user", u.id, {"email": u.email, "role": body.role})
    commit(db)
    db.refresh(u)
    return user_out(u)


@router.patch("/users/{user_id}")
def update_user(user_id: int, body: UserUpdateIn, actor: User = Depends(require("admin.users")), db: Session = Depends(get_db)):
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(404, "User not found")
    if u.id == actor.id and (body.is_active is False or body.role):
        raise HTTPException(403, "You cannot change your own role or deactivate yourself.")
    if (body.role == "system_admin" or u.role_key == "system_admin") and actor.role_key != "system_admin":
        raise HTTPException(403, "Only a system administrator can change system administrators.")
    changes = {}
    if body.role:
        changes["role"] = [u.role_key, body.role]
        u.role_id = db.scalar(select(Role.id).where(Role.key == body.role))
    if body.department_id is not None:
        changes["department_id"] = [u.department_id, body.department_id or None]
        u.department_id = body.department_id or None
    if body.is_active is not None:
        changes["is_active"] = [u.is_active, body.is_active]
        u.is_active = body.is_active
    if body.title is not None and u.profile:
        u.profile.title = body.title
    audit(db, actor, "admin.user.update", "user", u.id, changes)
    commit(db)
    db.refresh(u)
    return user_out(u)


# ---------------------------------------------------------------- roles & permissions
@router.get("/roles", dependencies=[Depends(require("admin.users"))])
def roles(db: Session = Depends(get_db)):
    perms = db.scalars(select(Permission).order_by(Permission.key)).all()
    out = []
    for r in db.scalars(select(Role).order_by(Role.id)):
        count = db.scalar(select(func.count()).select_from(User).where(User.role_id == r.id))
        out.append({"id": r.id, "key": r.key, "name": r.name, "description": r.description, "users": count,
                    "permissions": sorted(p.key for p in r.permissions)})
    return {"roles": out, "permissions": [{"key": p.key, "description": p.description} for p in perms]}


@router.put("/roles/{role_key}/permissions")
def set_role_permissions(role_key: str, body: RolePermissionsIn, actor: User = Depends(require("admin.config")),
                         db: Session = Depends(get_db)):
    if actor.role_key != "system_admin":
        raise HTTPException(403, "Only system administrators can change role permissions.")
    role = db.scalar(select(Role).where(Role.key == role_key))
    if not role:
        raise HTTPException(404, "Role not found")
    if role_key == "system_admin" and "admin.users" not in body.permissions:
        raise HTTPException(422, "System administrators must keep user management permissions.")
    perms = db.scalars(select(Permission).where(Permission.key.in_(body.permissions))).all()
    before = sorted(p.key for p in role.permissions)
    role.permissions = list(perms)
    audit(db, actor, "admin.role.permissions", "role", role_key, {"before": before, "after": sorted(p.key for p in perms)})
    commit(db)
    return {"key": role.key, "permissions": sorted(p.key for p in role.permissions)}


# ---------------------------------------------------------------- departments
@router.post("/departments")
def create_department(body: DepartmentIn, actor: User = Depends(require("admin.config")), db: Session = Depends(get_db)):
    if db.scalar(select(Department).where(Department.code == body.code)):
        raise HTTPException(409, "Department code already exists")
    d = Department(**{**body.model_dump(), "responsibilities": ",".join(body.responsibilities)})
    db.add(d)
    db.flush()
    audit(db, actor, "admin.department.create", "department", d.code, body.model_dump())
    commit(db)
    return dept_out(d)


@router.put("/departments/{dept_id}")
def update_department(dept_id: int, body: DepartmentIn, actor: User = Depends(require("admin.config")), db: Session = Depends(get_db)):
    d = db.get(Department, dept_id)
    if not d:
        raise HTTPException(404, "Department not found")
    for k, v in body.model_dump().items():
        setattr(d, k, ",".join(v) if k == "responsibilities" else v)
    audit(db, actor, "admin.department.update", "department", d.code, body.model_dump())
    commit(db)
    return dept_out(d)


# ---------------------------------------------------------------- governance config
@router.get("/governance", dependencies=[Depends(require("admin.config"))])
def governance(db: Session = Depends(get_db)):
    return {
        "approval_rules": [{"kind": r.approval_kind, "approver_roles": r.approver_roles, "requires_evidence": r.requires_evidence,
                            "description": r.description} for r in db.scalars(select(ApprovalRule).order_by(ApprovalRule.id))],
        "escalation_policies": [{"priority": p.priority, "response_hours": p.response_hours, "resolution_hours": p.resolution_hours,
                                 "escalate_to_role": p.escalate_to_role, "description": p.description}
                                for p in db.scalars(select(EscalationPolicy).order_by(EscalationPolicy.response_hours))],
        "services": [{"key": s.key, "name": s.name, "description": s.description, "sla_days": s.sla_days, "is_enabled": s.is_enabled,
                      "department_id": s.department_id} for s in db.scalars(select(ServiceConfig).order_by(ServiceConfig.name))],
        "ai_guardrails": [
            "The assistant can only act through 13 audited tools; it cannot run SQL.",
            "Records are created only after a human confirms the draft or action.",
            "Approvals, payment releases, penalties and legal-record changes are human-only.",
            "Tool calls run with the signed-in user's permissions; denials are logged.",
        ],
    }


@router.put("/approval-rules/{kind}")
def update_approval_rule(kind: str, body: ApprovalRuleIn, actor: User = Depends(require("admin.config")), db: Session = Depends(get_db)):
    r = db.scalar(select(ApprovalRule).where(ApprovalRule.approval_kind == kind))
    if not r:
        raise HTTPException(404, "Rule not found")
    before = {"approver_roles": r.approver_roles, "requires_evidence": r.requires_evidence}
    r.approver_roles, r.requires_evidence = list(body.approver_roles), body.requires_evidence
    audit(db, actor, "admin.approval_rule.update", "approval_rule", kind, {"before": before, "after": body.model_dump()})
    commit(db)
    return {"ok": True}


@router.put("/escalation-policies/{priority}")
def update_escalation(priority: str, body: EscalationIn, actor: User = Depends(require("admin.config")), db: Session = Depends(get_db)):
    p = db.scalar(select(EscalationPolicy).where(EscalationPolicy.priority == priority))
    if not p:
        raise HTTPException(404, "Policy not found")
    p.response_hours, p.resolution_hours, p.escalate_to_role = body.response_hours, body.resolution_hours, body.escalate_to_role
    audit(db, actor, "admin.escalation.update", "escalation_policy", priority, body.model_dump())
    commit(db)
    return {"ok": True}


@router.put("/services/{key}")
def update_service(key: str, body: ServiceConfigIn, actor: User = Depends(require("admin.config")), db: Session = Depends(get_db)):
    s = db.scalar(select(ServiceConfig).where(ServiceConfig.key == key))
    if not s:
        raise HTTPException(404, "Service not found")
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(s, k, v)
    audit(db, actor, "admin.service.update", "service_config", key, body.model_dump(exclude_none=True))
    commit(db)
    return {"ok": True}


# ---------------------------------------------------------------- logs
@router.get("/audit-logs", dependencies=[Depends(require("audit.read"))])
def audit_logs(action: str | None = None, entity_type: str | None = None, via_ai: bool | None = None,
               limit: int = Query(100, le=500), offset: int = 0, db: Session = Depends(get_db)):
    stmt = select(AuditLog)
    if action:
        stmt = stmt.where(AuditLog.action.ilike(f"%{action}%"))
    if entity_type:
        stmt = stmt.where(AuditLog.entity_type == entity_type)
    if via_ai is not None:
        stmt = stmt.where(AuditLog.via_ai.is_(via_ai))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.scalars(stmt.order_by(AuditLog.id.desc()).limit(limit).offset(offset))
    return {"total": total, "items": [{"id": a.id, "actor": user_brief(a.actor), "action": a.action, "entity_type": a.entity_type,
                                       "entity_id": a.entity_id, "details": a.details, "via_ai": a.via_ai,
                                       "ip_address": a.ip_address, "created_at": iso(a.created_at)} for a in rows]}


@router.get("/ai-tool-logs", dependencies=[Depends(require("ai_logs.read"))])
def ai_tool_logs(tool: str | None = None, status: str | None = None, limit: int = Query(100, le=500), offset: int = 0,
                 db: Session = Depends(get_db)):
    stmt = select(AIToolLog)
    if tool:
        stmt = stmt.where(AIToolLog.tool_name == tool)
    if status:
        stmt = stmt.where(AIToolLog.status == status)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    stats = dict(db.execute(select(AIToolLog.status, func.count()).group_by(AIToolLog.status)).all())
    rows = db.scalars(stmt.order_by(AIToolLog.id.desc()).limit(limit).offset(offset))
    return {"total": total, "stats": stats, "items": [
        {"id": r.id, "tool": r.tool_name, "user": user_brief(r.user), "arguments": r.arguments, "result": r.result,
         "status": r.status, "error": r.error, "provider": r.provider, "duration_ms": r.duration_ms,
         "conversation_id": r.conversation_id, "created_at": iso(r.created_at)} for r in rows]}


# ---------------------------------------------------------------- integrations
@router.get("/integrations", dependencies=[Depends(require("admin.config", "integrations.manage", any_of=True))])
def integrations(db: Session = Depends(get_db)):
    p = get_provider()
    out = []
    for i in db.scalars(select(Integration).order_by(Integration.kind, Integration.name)):
        row = {"key": i.key, "name": i.name, "kind": i.kind, "status": i.status, "is_simulated": i.is_simulated,
               "description": i.description, "config": i.config, "updated_at": iso(i.updated_at)}
        if i.key == "gemini":
            row["status"] = "active" if p.live else "demo_mode"
            row["config"] = {**i.config, "provider": p.label}
        out.append(row)
    return out


@router.patch("/integrations/{key}")
def update_integration(key: str, body: IntegrationIn, actor: User = Depends(require("integrations.manage")), db: Session = Depends(get_db)):
    i = db.scalar(select(Integration).where(Integration.key == key))
    if not i:
        raise HTTPException(404, "Integration not found")
    if key == "gemini":
        raise HTTPException(422, "Gemini is configured through the GEMINI_API_KEY server environment variable.")
    i.status = body.status
    audit(db, actor, "admin.integration.update", "integration", key, {"status": body.status})
    commit(db)
    return {"ok": True}


# ---------------------------------------------------------------- citizen services
@public.get("/services")
def services(db: Session = Depends(get_db)):
    return [{"key": s.key, "name": s.name, "description": s.description, "sla_days": s.sla_days, "fields": s.fields}
            for s in db.scalars(select(ServiceConfig).where(ServiceConfig.is_enabled.is_(True)).order_by(ServiceConfig.name))]


def sr_out(r: ServiceRequest) -> dict:
    return {"id": r.id, "ref": r.ref, "service_type": r.service_type, "status": r.status, "details": r.details,
            "staff_note": r.staff_note, "department": r.department.name if r.department else None,
            "citizen": r.citizen.display_name, "created_at": iso(r.created_at), "updated_at": iso(r.updated_at)}


@public.get("/service-requests")
def list_service_requests(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    stmt = select(ServiceRequest).order_by(ServiceRequest.created_at.desc())
    if user.can("service_request.review") and user.role_key == "municipal_admin":
        pass
    elif user.can("service_request.review"):
        stmt = stmt.where(ServiceRequest.department_id == user.department_id)
    else:
        stmt = stmt.where(ServiceRequest.citizen_id == user.id)
    return [sr_out(r) for r in db.scalars(stmt.limit(200))]


@public.post("/service-requests")
def create_service_request(body: ServiceRequestIn, user: User = Depends(require("service_request.create")), db: Session = Depends(get_db)):
    cfg = db.scalar(select(ServiceConfig).where(ServiceConfig.key == body.service_key, ServiceConfig.is_enabled.is_(True)))
    if not cfg:
        raise HTTPException(404, "Service not available")
    missing = [f["label"] for f in cfg.fields if f.get("required") and not str(body.details.get(f["key"], "")).strip()]
    if missing:
        raise HTTPException(422, "Please fill in: " + ", ".join(missing))
    details = {f["key"]: str(body.details.get(f["key"], ""))[:500] for f in cfg.fields}
    from app.services.common import department_leads, make_ref, temp_ref
    r = ServiceRequest(ref=temp_ref(), citizen_id=user.id, department_id=cfg.department_id, service_type=cfg.name, details=details)
    db.add(r)
    db.flush()
    r.ref = make_ref("SR", r.id)
    if cfg.department_id:
        notify(db, [u.id for u in department_leads(db, cfg.department_id)], f"New service request {r.ref}", cfg.name, "/dept/services")
    notify(db, [user.id], f"Service request {r.ref} submitted", f"{cfg.name}. Expected within {cfg.sla_days} days.", "/citizen/services")
    audit(db, user, "service_request.create", "service_request", r.ref, {"service": cfg.key})
    commit(db)
    return sr_out(r)


@public.patch("/service-requests/{sr_id}")
def review_service_request(sr_id: int, body: ServiceReviewIn, user: User = Depends(require("service_request.review")),
                           db: Session = Depends(get_db)):
    r = db.get(ServiceRequest, sr_id)
    if not r or (user.role_key != "municipal_admin" and r.department_id != user.department_id):
        raise HTTPException(404, "Request not found")
    r.status, r.staff_note = body.status, body.staff_note
    notify(db, [r.citizen_id], f"Service request {r.ref}: {body.status.replace('_', ' ')}", body.staff_note, "/citizen/services")
    audit(db, user, "service_request.review", "service_request", r.ref, body.model_dump())
    commit(db)
    return sr_out(r)
