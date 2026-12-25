"""Authentication and profile routes: /register, /login, /logout, /profile."""

from __future__ import annotations

from urllib.parse import urlparse

from fastapi import APIRouter, Depends, Form, Query, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies.auth import (
    build_template_context,
    clear_session_cookie,
    get_current_session,
    get_current_user,
    require_user,
    set_session_cookie,
    verify_csrf_or_403,
)
from app.dependencies.templates import templates
from app.models.session import UserSession
from app.models.user import User, UserRole
from app.services.auth_service import (
    AuthError,
    add_flash,
    authenticate_user,
    destroy_session,
    register_user,
    rotate_session_for_user,
    update_user_profile,
)

router = APIRouter(tags=["auth"])


def _safe_next_url(next_url: str | None, fallback: str) -> str:
    """Only allow relative same-origin redirect targets to prevent open redirects."""
    if not next_url:
        return fallback
    parsed = urlparse(next_url)
    if parsed.scheme or parsed.netloc or not next_url.startswith("/") or next_url.startswith("//"):
        return fallback
    return next_url


def _dashboard_for_role(role: str) -> str:
    if role == UserRole.OWNER.value:
        return "/owner"
    if role == UserRole.ADMIN.value:
        return "/admin"
    return "/renter/bookings"


@router.get("/register", response_class=HTMLResponse)
def register_page(
    request: Request,
    role: str = Query(default="renter"),
    db: Session = Depends(get_db),
    sess: UserSession = Depends(get_current_session),
    user: User | None = Depends(get_current_user),
):
    if user is not None:
        return RedirectResponse(url=_dashboard_for_role(user.role), status_code=status.HTTP_303_SEE_OTHER)

    default_role = role if role in {"owner", "renter"} else "renter"
    ctx = build_template_context(
        request,
        db,
        sess,
        user,
        form_values={"role": default_role},
        field_errors={},
        error_message=None,
    )
    return templates.TemplateResponse(request, "auth/register.html", ctx)


@router.post("/register", response_class=HTMLResponse)
def register_submit(
    request: Request,
    full_name: str = Form(default=""),
    email: str = Form(default=""),
    password: str = Form(default=""),
    confirm_password: str = Form(default=""),
    role: str = Form(default="renter"),
    contact_details: str = Form(default=""),
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
    sess: UserSession = Depends(get_current_session),
):
    verify_csrf_or_403(sess, csrf_token)
    preserved = {
        "full_name": full_name,
        "email": email,
        "role": role if role in {"owner", "renter"} else "renter",
        "contact_details": contact_details,
    }

    try:
        new_user = register_user(
            db,
            full_name=full_name,
            email=email,
            password=password,
            confirm_password=confirm_password,
            role=role,
            contact_details=contact_details,
        )
    except AuthError as exc:
        ctx = build_template_context(
            request,
            db,
            sess,
            None,
            form_values=preserved,
            field_errors=exc.field_errors,
            error_message=exc.message,
        )
        return templates.TemplateResponse(
            request, "auth/register.html", ctx, status_code=status.HTTP_400_BAD_REQUEST
        )

    new_sess = rotate_session_for_user(db, sess, new_user)
    add_flash(db, new_sess, "success", f"Welcome to RentIt, {new_user.full_name}! Your {new_user.display_role} account is ready.")
    response = RedirectResponse(url=_dashboard_for_role(new_user.role), status_code=status.HTTP_303_SEE_OTHER)
    set_session_cookie(response, new_sess.id)
    return response


@router.get("/login", response_class=HTMLResponse)
def login_page(
    request: Request,
    next: str = Query(default=""),
    db: Session = Depends(get_db),
    sess: UserSession = Depends(get_current_session),
    user: User | None = Depends(get_current_user),
):
    if user is not None:
        return RedirectResponse(url=_dashboard_for_role(user.role), status_code=status.HTTP_303_SEE_OTHER)

    ctx = build_template_context(
        request,
        db,
        sess,
        user,
        form_values={"email": "", "next": next},
        error_message=None,
    )
    return templates.TemplateResponse(request, "auth/login.html", ctx)


@router.post("/login", response_class=HTMLResponse)
def login_submit(
    request: Request,
    email: str = Form(default=""),
    password: str = Form(default=""),
    next: str = Form(default=""),
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
    sess: UserSession = Depends(get_current_session),
):
    verify_csrf_or_403(sess, csrf_token)
    try:
        user = authenticate_user(db, email=email, password=password)
    except AuthError as exc:
        ctx = build_template_context(
            request,
            db,
            sess,
            None,
            form_values={"email": email, "next": next},
            error_message=exc.message,
        )
        return templates.TemplateResponse(
            request, "auth/login.html", ctx, status_code=status.HTTP_401_UNAUTHORIZED
        )

    new_sess = rotate_session_for_user(db, sess, user)
    add_flash(db, new_sess, "success", f"Signed in as {user.full_name} ({user.display_role}).")
    dest = _safe_next_url(next, _dashboard_for_role(user.role))
    response = RedirectResponse(url=dest, status_code=status.HTTP_303_SEE_OTHER)
    set_session_cookie(response, new_sess.id)
    return response


@router.post("/logout")
def logout_submit(
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
    sess: UserSession = Depends(get_current_session),
):
    verify_csrf_or_403(sess, csrf_token)
    destroy_session(db, sess.id)
    response = RedirectResponse(url="/", status_code=status.HTTP_303_SEE_OTHER)
    clear_session_cookie(response)
    return response


@router.get("/profile", response_class=HTMLResponse)
def profile_page(
    request: Request,
    db: Session = Depends(get_db),
    sess: UserSession = Depends(get_current_session),
    user: User = Depends(require_user),
):
    ctx = build_template_context(request, db, sess, user, field_errors={}, error_message=None)
    return templates.TemplateResponse(request, "auth/profile.html", ctx)


@router.post("/profile", response_class=HTMLResponse)
def profile_update(
    request: Request,
    full_name: str = Form(default=""),
    business_name: str = Form(default=""),
    contact_details: str = Form(default=""),
    address: str = Form(default=""),
    preferred_category: str = Form(default=""),
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
    sess: UserSession = Depends(get_current_session),
    user: User = Depends(require_user),
):
    verify_csrf_or_403(sess, csrf_token)
    try:
        update_user_profile(
            db,
            user,
            {
                "full_name": full_name,
                "business_name": business_name,
                "contact_details": contact_details,
                "address": address,
                "preferred_category": preferred_category,
            },
        )
    except AuthError as exc:
        ctx = build_template_context(
            request, db, sess, user, field_errors=exc.field_errors, error_message=exc.message
        )
        return templates.TemplateResponse(
            request, "auth/profile.html", ctx, status_code=status.HTTP_400_BAD_REQUEST
        )

    add_flash(db, sess, "success", "Your profile has been updated.")
    return RedirectResponse(url="/profile", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/theme")
def toggle_theme(
    theme: str = Form(default="light"),
    next_url: str = Form(default="/", alias="next"),
    csrf_token: str = Form(default=""),
    sess: UserSession = Depends(get_current_session),
):
    """Switch between Classic Light and Midnight Dark UI themes (zero JavaScript)."""
    verify_csrf_or_403(sess, csrf_token)
    selected = theme.strip().lower()
    if selected not in {"light", "dark"}:
        selected = "light"
    target = _safe_next_url(next_url, "/")
    response = RedirectResponse(url=target, status_code=status.HTTP_303_SEE_OTHER)
    response.set_cookie(
        key="rentit_theme",
        value=selected,
        httponly=True,
        samesite="lax",
        max_age=60 * 60 * 24 * 365,
        path="/",
    )
    return response
