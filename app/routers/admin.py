"""Admin oversight and moderation routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies.auth import (
    build_template_context,
    get_current_session,
    require_admin,
    verify_csrf_or_403,
)
from app.dependencies.templates import templates
from app.models.listing import Listing
from app.models.session import UserSession
from app.models.user import User
from app.services.admin_service import (
    get_platform_metrics,
    list_all_bookings,
    list_all_listings,
    list_users,
)
from app.services.auth_service import add_flash

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("", response_class=HTMLResponse)
def admin_dashboard(
    request: Request,
    db: Session = Depends(get_db),
    sess: UserSession = Depends(get_current_session),
    admin: User = Depends(require_admin),
):
    metrics = get_platform_metrics(db)
    all_bookings = list_all_bookings(db)
    all_listings = list_all_listings(db)
    recent_bookings = all_bookings[:8]
    recent_listings = all_listings[:6]
    booking_breakdown = {
        "pending": sum(1 for b in all_bookings if b.status == "pending"),
        "approved": sum(1 for b in all_bookings if b.status == "approved"),
        "handed_over": sum(1 for b in all_bookings if b.status == "handed_over"),
        "returned": sum(1 for b in all_bookings if b.status == "returned"),
        "rejected": sum(1 for b in all_bookings if b.status == "rejected"),
    }
    listing_breakdown = {
        "active": sum(1 for i in all_listings if i.is_active and i.moderation_status == "approved"),
        "inactive": sum(1 for i in all_listings if not i.is_active and i.moderation_status == "approved"),
        "flagged": sum(1 for i in all_listings if i.moderation_status == "flagged"),
        "removed": sum(1 for i in all_listings if i.moderation_status == "removed"),
    }
    ctx = build_template_context(
        request,
        db,
        sess,
        admin,
        metrics=metrics,
        recent_bookings=recent_bookings,
        recent_listings=recent_listings,
        booking_breakdown=booking_breakdown,
        listing_breakdown=listing_breakdown,
        sidebar_active="dashboard",
    )
    return templates.TemplateResponse(request, "admin/dashboard.html", ctx)


@router.get("/users", response_class=HTMLResponse)
def admin_users_page(
    request: Request,
    q: str = Query(default=""),
    role: str = Query(default=""),
    db: Session = Depends(get_db),
    sess: UserSession = Depends(get_current_session),
    admin: User = Depends(require_admin),
):
    users = list_users(db, q=q, role=role)
    metrics = get_platform_metrics(db)
    ctx = build_template_context(
        request,
        db,
        sess,
        admin,
        users=users,
        metrics=metrics,
        filters={"q": q, "role": role},
        sidebar_active="users",
    )
    return templates.TemplateResponse(request, "admin/users.html", ctx)


@router.post("/users/{user_id}/toggle-active")
def admin_toggle_user_active(
    user_id: int,
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
    sess: UserSession = Depends(get_current_session),
    admin: User = Depends(require_admin),
):
    verify_csrf_or_403(sess, csrf_token)
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    if target.id == admin.id:
        add_flash(db, sess, "error", "You cannot deactivate your own administrator account.")
        return RedirectResponse(url="/admin/users", status_code=status.HTTP_303_SEE_OTHER)

    target.is_active = not target.is_active
    db.add(target)
    db.commit()
    action_word = "activated" if target.is_active else "deactivated"
    add_flash(db, sess, "success", f"User '{target.full_name}' has been {action_word}.")
    return RedirectResponse(url="/admin/users", status_code=status.HTTP_303_SEE_OTHER)


@router.get("/listings", response_class=HTMLResponse)
def admin_listings_page(
    request: Request,
    q: str = Query(default=""),
    status_filter: str = Query(default="", alias="status"),
    db: Session = Depends(get_db),
    sess: UserSession = Depends(get_current_session),
    admin: User = Depends(require_admin),
):
    listings = list_all_listings(db, q=q, status=status_filter)
    metrics = get_platform_metrics(db)
    ctx = build_template_context(
        request,
        db,
        sess,
        admin,
        listings=listings,
        metrics=metrics,
        filters={"q": q, "status": status_filter},
        sidebar_active="listings",
    )
    return templates.TemplateResponse(request, "admin/listings.html", ctx)


@router.post("/listings/{listing_id}/approve")
def admin_approve_listing(
    listing_id: int,
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
    sess: UserSession = Depends(get_current_session),
    admin: User = Depends(require_admin),
):
    verify_csrf_or_403(sess, csrf_token)
    listing = db.get(Listing, listing_id)
    if listing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Listing not found.")
    listing.moderation_status = "approved"
    listing.is_active = True
    db.add(listing)
    db.commit()
    add_flash(db, sess, "success", f"Listing '{listing.name}' approved and set active.")
    return RedirectResponse(url="/admin/listings", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/listings/{listing_id}/flag")
def admin_flag_listing(
    listing_id: int,
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
    sess: UserSession = Depends(get_current_session),
    admin: User = Depends(require_admin),
):
    verify_csrf_or_403(sess, csrf_token)
    listing = db.get(Listing, listing_id)
    if listing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Listing not found.")
    listing.moderation_status = "flagged"
    listing.is_active = False
    db.add(listing)
    db.commit()
    add_flash(db, sess, "info", f"Listing '{listing.name}' flagged and hidden for review.")
    return RedirectResponse(url="/admin/listings", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/listings/{listing_id}/remove")
def admin_remove_listing(
    listing_id: int,
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
    sess: UserSession = Depends(get_current_session),
    admin: User = Depends(require_admin),
):
    verify_csrf_or_403(sess, csrf_token)
    listing = db.get(Listing, listing_id)
    if listing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Listing not found.")
    listing.moderation_status = "removed"
    listing.is_active = False
    db.add(listing)
    db.commit()
    add_flash(db, sess, "info", f"Listing '{listing.name}' removed from the marketplace.")
    return RedirectResponse(url="/admin/listings", status_code=status.HTTP_303_SEE_OTHER)


@router.get("/bookings", response_class=HTMLResponse)
def admin_bookings_page(
    request: Request,
    status_filter: str = Query(default="", alias="status"),
    db: Session = Depends(get_db),
    sess: UserSession = Depends(get_current_session),
    admin: User = Depends(require_admin),
):
    bookings = list_all_bookings(db, status=status_filter)
    metrics = get_platform_metrics(db)
    ctx = build_template_context(
        request,
        db,
        sess,
        admin,
        bookings=bookings,
        metrics=metrics,
        status_filter=status_filter,
        sidebar_active="bookings",
    )
    return templates.TemplateResponse(request, "admin/bookings.html", ctx)
