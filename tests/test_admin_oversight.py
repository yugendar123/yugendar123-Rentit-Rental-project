"""Tests for admin oversight: user activation/deactivation and listing moderation."""

from __future__ import annotations

from decimal import Decimal

from app.models.listing import Listing
from app.models.user import User
from tests.conftest import extract_csrf, login


def test_admin_can_moderate_users_and_listings(test_env, make_client):
    with test_env["Session"]() as db:
        item = Listing(
            owner_id=test_env["ids"]["owner1"],
            name="Moderation Test Item",
            description="Testing admin flag, remove, and approve controls.",
            category="Electronics",
            location="Hyderabad",
            rental_rate=Decimal("700.00"),
            rate_unit="day",
            is_active=True,
            moderation_status="approved",
        )
        db.add(item)
        db.commit()
        listing_id = item.id
        renter_id = test_env["ids"]["renter2"]

    admin = login(make_client(), "admin@test.local", "Admin@12345")
    csrf = extract_csrf(admin.get("/admin/listings").text)

    # Flag listing -> hidden from public discovery
    admin.post(f"/admin/listings/{listing_id}/flag", data={"csrf_token": csrf})
    public = make_client()
    assert "Moderation Test Item" not in public.get("/listings").text

    # Approve listing -> visible again
    admin.post(f"/admin/listings/{listing_id}/approve", data={"csrf_token": csrf})
    assert "Moderation Test Item" in public.get("/listings").text

    # Remove listing -> hidden permanently from owner reactivation
    admin.post(f"/admin/listings/{listing_id}/remove", data={"csrf_token": csrf})
    assert "Moderation Test Item" not in public.get("/listings").text

    # Deactivate renter2 -> login blocked
    u_csrf = extract_csrf(admin.get("/admin/users").text)
    admin.post(f"/admin/users/{renter_id}/toggle-active", data={"csrf_token": u_csrf})
    with test_env["Session"]() as db:
        assert db.get(User, renter_id).is_active is False

    deactivated = make_client()
    login_csrf = extract_csrf(deactivated.get("/login").text)
    bad = deactivated.post("/login", data={"email": "renter2@test.local", "password": "Pass@12345", "csrf_token": login_csrf})
    assert bad.status_code == 401
    assert "deactivated" in bad.text.lower()
