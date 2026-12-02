import re

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db, utcnow
from app.core.deps import client_ip, get_current_user, rate_limit
from app.core.security import create_access_token, hash_password, verify_password
from app.models import Profile, Role, User
from app.schemas.serializers import user_out
from app.services.common import audit, commit

router = APIRouter(prefix="/api/auth", tags=["auth"])
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")
from app.i18n import CODES as LANGS  # noqa: E402  English + 22 scheduled languages


class LoginIn(BaseModel):
    email: str = Field(max_length=160)
    password: str = Field(min_length=1, max_length=200)


class DemoLoginIn(BaseModel):
    email: str = Field(max_length=160)


class RegisterIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: str = Field(max_length=160)
    password: str = Field(min_length=8, max_length=200)
    phone: str = Field(default="", max_length=20)
    preferred_language: str = "en"
    ward: str = Field(default="", max_length=80)
    address: str = Field(default="", max_length=255)

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        if not EMAIL_RE.match(v):
            raise ValueError("Enter a valid email address")
        return v.lower()

    @field_validator("preferred_language")
    @classmethod
    def _lang(cls, v: str) -> str:
        return v if v in LANGS else "en"


class ProfileIn(BaseModel):
    preferred_language: str | None = None
    phone: str | None = Field(default=None, max_length=20)
    address: str | None = Field(default=None, max_length=255)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)


def _token_response(db: Session, user: User, request: Request, how: str) -> dict:
    user.last_login_at = utcnow()
    audit(db, user, f"auth.{how}", "user", user.id, ip=client_ip(request))
    commit(db)
    return {"access_token": create_access_token(user.id, user.role_key), "token_type": "bearer", "user": user_out(user)}


@router.post("/login", dependencies=[Depends(rate_limit("login"))])
def login(body: LoginIn, request: Request, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == body.email.lower().strip()))
    if not user or not user.is_active or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Email or password is incorrect.")
    return _token_response(db, user, request, "login")


@router.get("/demo-accounts")
def demo_accounts(db: Session = Depends(get_db)):
    if not get_settings().demo_mode:
        return {"enabled": False, "accounts": []}
    users = db.scalars(select(User).where(User.is_demo.is_(True), User.is_active.is_(True)).order_by(User.id))
    order = ["citizen", "field_employee", "dept_supervisor", "dept_admin", "contractor", "command_operator",
             "municipal_admin", "system_admin"]
    rows = [{"email": u.email, "name": u.display_name, "role": u.role_key, "role_name": u.role.name,
             "title": u.profile.title if u.profile else "", "department": u.department.name if u.department else None,
             "contractor": u.contractor.company_name if u.contractor else None} for u in users]
    rows.sort(key=lambda r: (order.index(r["role"]), r["email"]))
    return {"enabled": True, "password_hint": "All demo accounts use the password: demo1234", "accounts": rows}


@router.post("/demo-login", dependencies=[Depends(rate_limit("login"))])
def demo_login(body: DemoLoginIn, request: Request, db: Session = Depends(get_db)):
    if not get_settings().demo_mode:
        raise HTTPException(403, "Demo login is disabled.")
    user = db.scalar(select(User).where(User.email == body.email.lower(), User.is_demo.is_(True)))
    if not user or not user.is_active:
        raise HTTPException(404, "Demo account not found.")
    return _token_response(db, user, request, "demo_login")


@router.post("/register", dependencies=[Depends(rate_limit("login"))])
def register(body: RegisterIn, request: Request, db: Session = Depends(get_db)):
    if db.scalar(select(User).where(User.email == body.email)):
        raise HTTPException(409, "An account with this email already exists.")
    role = db.scalar(select(Role).where(Role.key == "citizen"))
    user = User(email=body.email, password_hash=hash_password(body.password), role_id=role.id)
    db.add(user)
    db.flush()
    from app.demo_city import geocode
    g = geocode(body.address) if body.address else None
    db.add(Profile(user_id=user.id, full_name=body.full_name, phone=body.phone, preferred_language=body.preferred_language,
                   ward=g[2] if g else body.ward, address=body.address, lat=g[0] if g else None, lng=g[1] if g else None))
    db.flush()
    db.refresh(user)
    return _token_response(db, user, request, "register")


@router.get("/me")
def me(user: User = Depends(get_current_user)):
    return user_out(user)


@router.patch("/me/profile")
def update_profile(body: ProfileIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = user.profile
    data = body.model_dump(exclude_none=True)
    if "preferred_language" in data and data["preferred_language"] not in LANGS:
        raise HTTPException(422, "Unsupported language.")
    for k, v in data.items():
        setattr(p, k, v)
    audit(db, user, "profile.update", "user", user.id, {"fields": list(data)})
    commit(db)
    return user_out(user)
