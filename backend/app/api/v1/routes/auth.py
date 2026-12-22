import time
import uuid
from typing import List
from fastapi import APIRouter, Depends, Request, Response
from app.auth.service import auth_service
from app.auth.dependencies import get_current_active_user, require_roles
from app.models.user import User
from app.schemas.auth import (
    LoginRequest, RegisterRequest, TokenResponse, UserResponse, RoleGrantRequest
)
from app.core.exceptions import ForbiddenError, NotFoundError
from app.audit.service import audit_service
from app.db.repository import BaseRepository
from app.core.config import settings
from app.core.rate_limit import RateLimitRule, rate_limit_service

router = APIRouter()
user_repo = BaseRepository("users", User)

def _sign_in_response(user: User, response: Response) -> TokenResponse:
    token = auth_service.create_token_for_user(user)
    csrf_token = uuid.uuid4().hex

    response.headers["X-CSRF-Token"] = csrf_token

    # Set secure HttpOnly session cookie
    response.set_cookie(
        key="access_token",
        value=token,
        httponly=True,
        secure=settings.ENVIRONMENT.lower() == "production",
        samesite="lax",
        path="/",
        max_age=86400,
    )
    # Set CSRF cookie readable by frontend client
    response.set_cookie(
        key="csrf_token",
        value=csrf_token,
        httponly=False,
        secure=settings.ENVIRONMENT.lower() == "production",
        samesite="lax",
        path="/",
        max_age=86400,
    )

    return TokenResponse(
        access_token=token,
        user=UserResponse(
            id=user.id,
            email=user.email,
            name=user.name,
            role=user.role,
            unit_id=user.unit_id,
            status=user.status
        )
    )

@router.post("/login", response_model=TokenResponse)
async def login(req: LoginRequest, request: Request, response: Response):
    await rate_limit_service.enforce(
        "login",
        "unknown" if not request.client else request.client.host,
        RateLimitRule(settings.RATE_LIMIT_LOGIN_PER_MINUTE, 60),
    )
    user = await auth_service.authenticate(req.email, req.password)
    result = _sign_in_response(user, response)
    await audit_service.log_event("auth.login", user_id=user.id, unit_id=user.unit_id)
    return result


def _dev_quick_login_allowed(request: Request) -> bool:
    return (
        settings.ENABLE_DEV_QUICK_LOGIN
        and settings.ENVIRONMENT.lower() == "development"
        and bool(request.client)
        and request.client.host in ("127.0.0.1", "::1", "localhost")
    )


@router.get("/dev-quick-login")
async def dev_quick_login_status(request: Request):
    allowed = _dev_quick_login_allowed(request)
    return {"enabled": allowed, "roles": list(auth_service.DEV_ROLES) if allowed else []}


@router.post("/dev-quick-login", response_model=TokenResponse)
async def dev_quick_login(role: str, request: Request, response: Response):
    """Development only: sign in as a demo account of one role with a single click."""
    if not _dev_quick_login_allowed(request):
        raise NotFoundError("Page", "dev-quick-login")
    if role not in auth_service.DEV_ROLES:
        raise ForbiddenError("Unknown role.")
    user = await auth_service.ensure_dev_user(role)
    result = _sign_in_response(user, response)
    await audit_service.log_event("auth.dev_quick_login", user_id=user.id, unit_id=user.unit_id, details={"role": role})
    return result


@router.post("/logout")
async def logout(response: Response, user: User = Depends(get_current_active_user)):
    response.delete_cookie(key="access_token", path="/")
    response.delete_cookie(key="csrf_token", path="/")
    await user_repo.update(user.id, {"tokens_valid_after": time.time()})
    await audit_service.log_event("auth.logout", user_id=user.id, unit_id=user.unit_id)
    return {"status": "success", "message": "Logged out successfully."}

@router.post("/register", response_model=UserResponse)
async def register(req: RegisterRequest, request: Request):
    await rate_limit_service.enforce(
        "register",
        "unknown" if not request.client else request.client.host,
        RateLimitRule(settings.RATE_LIMIT_LOGIN_PER_MINUTE, 60),
    )
    # Enforce least privilege: public registration cannot elevate to admin
    if req.role and req.role != "employee":
        raise ForbiddenError("Self-registration for privileged roles is forbidden. Only tech_admin may assign administrative roles.")
    if req.unit_id and req.unit_id != "default_unit":
        raise ForbiddenError("You can't choose your own unit. A technical administrator assigns it after you register.")

    user = await auth_service.register(
        email=req.email,
        password=req.password,
        name=req.name,
        role="employee",
        unit_id="default_unit"
    )
    await audit_service.log_event("auth.register", user_id=user.id, unit_id=user.unit_id)
    return UserResponse(
        id=user.id,
        email=user.email,
        name=user.name,
        role=user.role,
        unit_id=user.unit_id,
        status=user.status
    )

@router.get("/admin/users", response_model=List[UserResponse])
async def list_users(current_user: User = Depends(require_roles(["tech_admin"]))):
    users = await user_repo.find_many({}, limit=500)
    return [
        UserResponse(id=u.id, email=u.email, name=u.name, role=u.role, unit_id=u.unit_id, status=u.status)
        for u in users
    ]

@router.post("/admin/role-grants", response_model=UserResponse)
async def grant_role(
    req: RoleGrantRequest,
    current_user: User = Depends(require_roles(["tech_admin"]))
):
    """
    Master Plan §2.1 & §9.2:
    Only TECH_ADMIN may create, grant, revoke or manage UNIT_ADMIN and SUPER_ADMIN accounts.
    SUPER_ADMIN cannot create, promote or manage administrative accounts.
    """
    valid_roles = {"employee", "unit_admin", "super_admin", "tech_admin"}
    if req.new_role not in valid_roles:
        raise ForbiddenError(f"Invalid role '{req.new_role}'. Must be one of {valid_roles}")

    if req.user_id == current_user.id and req.new_role != "tech_admin":
        raise ForbiddenError("You can't remove your own technical administrator role. Ask another one to do it.")

    target_user = await user_repo.get_by_id(req.user_id)
    if not target_user:
        raise NotFoundError("User", req.user_id)

    old_role = target_user.role
    old_unit = target_user.unit_id
    new_unit = req.unit_id or old_unit
    await user_repo.update(req.user_id, {"role": req.new_role, "unit_id": new_unit})
    updated_user = await user_repo.get_by_id(req.user_id)

    await audit_service.log_event(
        "admin.role_grant",
        user_id=current_user.id,
        unit_id=current_user.unit_id,
        details={
            "subject_user_id": req.user_id,
            "old_role": old_role,
            "new_role": req.new_role,
            "old_unit": old_unit,
            "new_unit": new_unit,
            "reason": req.reason,
            "approved_by": current_user.email,
        }
    )

    return UserResponse(
        id=updated_user.id,
        email=updated_user.email,
        name=updated_user.name,
        role=updated_user.role,
        unit_id=updated_user.unit_id,
        status=updated_user.status
    )

@router.get("/me", response_model=UserResponse)
async def get_me(request: Request, response: Response, user: User = Depends(get_current_active_user)):
    # A web app on another host cannot read this cookie, but allowed origins may read the header.
    if csrf_token := request.cookies.get("csrf_token"):
        response.headers["X-CSRF-Token"] = csrf_token
    return UserResponse(
        id=user.id,
        email=user.email,
        name=user.name,
        role=user.role,
        unit_id=user.unit_id,
        status=user.status
    )
