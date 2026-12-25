"""FastAPI dependencies for server-side session auth, role checks, and CSRF verification."""

from __future__ import annotations

from urllib.parse import quote

from fastapi import Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models.session import UserSession
from app.models.user import User, UserRole
from app.security import verify_csrf_token
from app.services.auth_service import create_server_session, get_valid_session, pop_flashes


def set_session_cookie(response: Response, session_id: str) -> None:
    response.set_cookie(
        key=settings.session_cookie_name,
        value=session_id,
        httponly=True,
        samesite="lax",
        secure=settings.session_cookie_secure,
        max_age=settings.session_max_age_seconds,
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(
        key=settings.session_cookie_name,
        path="/",
        httponly=True,
        samesite="lax",
        secure=settings.session_cookie_secure,
    )


def get_current_session(request: Request, db: Session = Depends(get_db)) -> UserSession:
    """Return the active server-side session for this request, creating an anonymous one if needed."""
    cached = getattr(request.state, "user_session", None)
    if cached is not None:
        return cached

    cookie_token = request.cookies.get(settings.session_cookie_name)
    sess = get_valid_session(db, cookie_token)
    if sess is None:
        sess = create_server_session(db, user_id=None)
        request.state.new_session_id = sess.id
    request.state.user_session = sess
    return sess


def get_current_user(
    request: Request,
    db: Session = Depends(get_db),
    sess: UserSession = Depends(get_current_session),
) -> User | None:
    """Return the authenticated active User attached to the server session, or None."""
    if not sess.user_id:
        return None
    user = db.get(User, sess.user_id)
    if user is None or not user.is_active:
        sess.user_id = None
        db.add(sess)
        db.commit()
        return None
    request.state.current_user = user
    return user


class LoginRequiredRedirect(Exception):
    """Raised when an unauthenticated user hits a protected HTML page."""

    def __init__(self, next_url: str):
        self.next_url = next_url


def require_user(
    request: Request,
    user: User | None = Depends(get_current_user),
) -> User:
    if user is None:
        target = request.url.path
        if request.url.query:
            target = f"{target}?{request.url.query}"
        raise LoginRequiredRedirect(next_url=quote(target, safe="/"))
    return user


def require_owner(user: User = Depends(require_user)) -> User:
    if user.role != UserRole.OWNER.value:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This area is restricted to Owner accounts.",
        )
    return user


def require_renter(user: User = Depends(require_user)) -> User:
    if user.role != UserRole.RENTER.value:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This area is restricted to Renter accounts.",
        )
    return user


def require_admin(user: User = Depends(require_user)) -> User:
    if user.role != UserRole.ADMIN.value:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This area is restricted to Administrator accounts.",
        )
    return user


def verify_csrf_or_403(sess: UserSession, submitted_token: str | None) -> None:
    """Enforce CSRF token verification on every state-changing POST request."""
    if not verify_csrf_token(sess.csrf_token, submitted_token):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid or missing CSRF security token. Please refresh the page and try again.",
        )


def get_ui_theme(request: Request) -> str:
    """Read persisted UI theme preference ('light' or 'dark') from cookie."""
    raw = (request.cookies.get("rentit_theme") or "light").strip().lower()
    return raw if raw in {"light", "dark"} else "light"


def build_template_context(
    request: Request,
    db: Session,
    sess: UserSession,
    user: User | None,
    **extra,
) -> dict:
    """Assemble shared Jinja2 template context (user, CSRF token, flash messages, theme, nav path)."""
    flashes = pop_flashes(db, sess)
    ctx = {
        "request": request,
        "current_user": user,
        "csrf_token": sess.csrf_token,
        "flashes": flashes,
        "current_path": request.url.path,
        "app_name": settings.app_name,
        "ui_theme": get_ui_theme(request),
    }
    ctx.update(extra)
    return ctx
