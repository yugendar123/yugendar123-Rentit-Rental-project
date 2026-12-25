"""Authenticated saved-listing pages and actions."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Form, HTTPException, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies.auth import (
    build_template_context,
    get_current_session,
    require_user,
    verify_csrf_or_403,
)
from app.dependencies.templates import templates
from app.models.listing import Listing
from app.models.saved_listing import SavedListing
from app.models.session import UserSession
from app.models.user import User
from app.services.auth_service import add_flash
from app.services.availability_service import is_listing_booked_today
from app.services.wishlist_service import get_saved_listing_ids, get_saved_listings

router = APIRouter(tags=["wishlist"])


@router.get("/wishlist", response_class=HTMLResponse)
def wishlist_page(
    request: Request,
    db: Session = Depends(get_db),
    sess: UserSession = Depends(get_current_session),
    user: User = Depends(require_user),
):
    listings = get_saved_listings(db, user.id)
    ctx = build_template_context(
        request,
        db,
        sess,
        user,
        listings=listings,
        booked_today_ids={item.id for item in listings if is_listing_booked_today(db, item.id)},
        saved_listing_ids=get_saved_listing_ids(db, user.id),
    )
    return templates.TemplateResponse(request, "listings/wishlist.html", ctx)


@router.post("/wishlist/{listing_id}")
def save_listing(
    listing_id: int,
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
    sess: UserSession = Depends(get_current_session),
    user: User = Depends(require_user),
):
    verify_csrf_or_403(sess, csrf_token)
    listing = db.scalar(
        select(Listing).where(
            Listing.id == listing_id,
            Listing.is_active.is_(True),
            Listing.moderation_status == "approved",
        )
    )
    if listing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Listing not found.")

    saved = db.scalar(
        select(SavedListing).where(
            SavedListing.user_id == user.id,
            SavedListing.listing_id == listing_id,
        )
    )
    if saved is None:
        db.add(SavedListing(user_id=user.id, listing_id=listing_id))
        db.commit()
        add_flash(db, sess, "success", f"{listing.name} was added to your saved items.")
    else:
        add_flash(db, sess, "info", f"{listing.name} is already in your saved items.")
    return RedirectResponse(url="/wishlist", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/wishlist/{listing_id}/remove")
def remove_saved_listing(
    listing_id: int,
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
    sess: UserSession = Depends(get_current_session),
    user: User = Depends(require_user),
):
    verify_csrf_or_403(sess, csrf_token)
    saved = db.scalar(
        select(SavedListing).where(
            SavedListing.user_id == user.id,
            SavedListing.listing_id == listing_id,
        )
    )
    if saved is not None:
        db.delete(saved)
        db.commit()
        add_flash(db, sess, "success", "The item was removed from your saved list.")
    return RedirectResponse(url="/wishlist", status_code=status.HTTP_303_SEE_OTHER)
