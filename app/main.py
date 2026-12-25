"""RentIt FastAPI application entry point."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.config import settings
from app.database import SessionLocal
from app.dependencies.auth import (
    LoginRequiredRedirect,
    build_template_context,
    get_current_session,
    get_current_user,
    set_session_cookie,
)
from app.dependencies.templates import templates
from app.routers import admin, auth, listings, owner, renter, wishlist
from app.seed import seed_demo_data
from app.services.auth_service import purge_expired_sessions
from app.services.upload_service import ensure_upload_dir

STATIC_DIR = Path(__file__).resolve().parent / "static"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    ensure_upload_dir()
    with SessionLocal() as db:
        try:
            purge_expired_sessions(db)
            if settings.auto_seed_demo_data:
                seed_demo_data(db)
        except Exception:
            # Allow startup before Alembic migrations are run in CLI tooling/tests.
            db.rollback()
    yield


app = FastAPI(
    title="RentIt — Peer-to-Peer Rental Marketplace",
    description="Server-rendered peer-to-peer rental marketplace built with FastAPI, SQLAlchemy, Alembic, Jinja2, and HTML/CSS.",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
    lifespan=lifespan,
)

# Mount static assets and safely validated upload directory
ensure_upload_dir()
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
app.mount("/uploads", StaticFiles(directory=str(settings.upload_dir)), name="uploads")


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return FileResponse(STATIC_DIR / "images" / "favicon.svg", media_type="image/svg+xml")


@app.middleware("http")
async def session_and_security_headers_middleware(request: Request, call_next):
    response = await call_next(request)

    # Persist newly created anonymous/authenticated server-side session cookie
    new_session_id = getattr(request.state, "new_session_id", None)
    if new_session_id and settings.session_cookie_name not in response.headers.get("set-cookie", ""):
        set_session_cookie(response, new_session_id)

    # Security headers — also enforces zero-JS policy via CSP!
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "img-src 'self' data:; "
        "style-src 'self' 'unsafe-inline'; "
        "script-src 'none'; "
        "form-action 'self'; "
        "frame-ancestors 'none'; "
        "base-uri 'self';"
    )
    return response


@app.exception_handler(LoginRequiredRedirect)
async def login_redirect_handler(request: Request, exc: LoginRequiredRedirect):
    response = RedirectResponse(url=f"/login?next={exc.next_url}", status_code=status.HTTP_303_SEE_OTHER)
    new_session_id = getattr(request.state, "new_session_id", None)
    if new_session_id:
        set_session_cookie(response, new_session_id)
    return response


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    template_name = "errors/404.html"
    if exc.status_code == status.HTTP_403_FORBIDDEN:
        template_name = "errors/403.html"
    elif exc.status_code >= 500:
        template_name = "errors/500.html"

    with SessionLocal() as db:
        try:
            sess = get_current_session(request, db)
            user = get_current_user(request, db, sess)
            ctx = build_template_context(
                request,
                db,
                sess,
                user,
                error_code=exc.status_code,
                error_detail=exc.detail if isinstance(exc.detail, str) else "Something went wrong.",
            )
            return templates.TemplateResponse(request, template_name, ctx, status_code=exc.status_code)
        except Exception:
            return HTMLResponse(
                f"<h1>Error {exc.status_code}</h1><p>Something went wrong. Please return to the homepage.</p><a href='/'>Go Home</a>",
                status_code=exc.status_code,
            )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, _exc: Exception):
    # Never expose stack traces or internal secrets to end users.
    with SessionLocal() as db:
        try:
            sess = get_current_session(request, db)
            user = get_current_user(request, db, sess)
            ctx = build_template_context(
                request,
                db,
                sess,
                user,
                error_code=500,
                error_detail="An unexpected error occurred. Please try again in a moment.",
            )
            return templates.TemplateResponse(request, "errors/500.html", ctx, status_code=500)
        except Exception:
            return HTMLResponse(
                "<h1>Server Error</h1><p>An unexpected error occurred. <a href='/'>Return Home</a></p>",
                status_code=500,
            )


# Register modular routers
app.include_router(auth.router)
app.include_router(listings.router)
app.include_router(renter.router)
app.include_router(owner.router)
app.include_router(admin.router)
app.include_router(wishlist.router)
