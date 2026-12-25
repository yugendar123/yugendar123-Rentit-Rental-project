from decimal import Decimal

from sqlalchemy import func, select

from app.models.listing import Listing
from app.models.saved_listing import SavedListing
from tests.conftest import extract_csrf, login


def test_renter_can_save_and_remove_a_listing(make_client, test_env):
    with test_env["Session"]() as db:
        listing = Listing(
            owner_id=test_env["ids"]["owner1"],
            name="Wishlist Camera",
            description="A camera for a weekend photography project.",
            category="Cameras & Video",
            location="Madhapur",
            condition="Excellent",
            rental_rate=Decimal("500.00"),
            rate_unit="day",
            quantity=1,
            is_active=True,
            moderation_status="approved",
        )
        db.add(listing)
        db.commit()
        listing_id = listing.id

    renter = login(make_client(), "renter1@test.local", "Pass@12345")
    csrf_token = extract_csrf(renter.get("/").text)

    saved = renter.post(f"/wishlist/{listing_id}", data={"csrf_token": csrf_token})
    assert saved.status_code == 303
    assert saved.headers["location"] == "/wishlist"
    assert "Wishlist Camera" in renter.get("/wishlist").text

    duplicate = renter.post(f"/wishlist/{listing_id}", data={"csrf_token": csrf_token})
    assert duplicate.status_code == 303
    with test_env["Session"]() as db:
        saved_count = db.scalar(
            select(func.count()).select_from(SavedListing).where(SavedListing.user_id == test_env["ids"]["renter1"])
        )
        assert saved_count == 1

    csrf_token = extract_csrf(renter.get("/wishlist").text)
    removed = renter.post(f"/wishlist/{listing_id}/remove", data={"csrf_token": csrf_token})
    assert removed.status_code == 303
    assert "Wishlist Camera" not in renter.get("/wishlist").text


def test_wishlist_requires_authentication_and_csrf(make_client):
    anonymous = make_client()
    assert anonymous.get("/wishlist").status_code == 303

    renter = login(make_client(), "renter1@test.local", "Pass@12345")
    response = renter.post("/wishlist/1", data={"csrf_token": "invalid"})
    assert response.status_code == 403
