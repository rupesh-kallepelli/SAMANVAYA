from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require
from app.models import Approval, User
from app.schemas.serializers import approval_out
from app.services import work_orders as svc
from app.services.common import commit

router = APIRouter(prefix="/api/approvals", tags=["approvals"])


class DecisionIn(BaseModel):
    approve: bool
    note: str = Field(default="", max_length=1000)


@router.get("")
def list_approvals(status: str = "pending", user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    stmt = select(Approval).order_by(Approval.created_at.desc())
    if status != "all":
        stmt = stmt.where(Approval.status == status)
    if user.can("approval.decide") and user.role_key == "municipal_admin":
        pass
    elif user.can("approval.decide") and user.department_id:
        stmt = stmt.where(Approval.department_id == user.department_id)
    else:
        stmt = stmt.where(Approval.requested_by_id == user.id)
    return {"items": [approval_out(a) for a in db.scalars(stmt.limit(200))]}


@router.post("/{approval_id}/decide")
def decide(approval_id: int, body: DecisionIn, user: User = Depends(require("approval.decide")), db: Session = Depends(get_db)):
    appr = db.get(Approval, approval_id)
    if not appr:
        raise HTTPException(404, "Request not found")
    svc.decide_approval(db, user, appr, body.approve, body.note)
    commit(db)
    return approval_out(appr)
