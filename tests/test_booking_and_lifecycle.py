"""Tests for booking validation, server-side price calc, overlap prevention, and handover/return."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from app.models.booking import Booking, BookingStatus
from app.models.listing import Listing
from tests.conftest import extract_csrf, login


def _create_listing(test_env, owner_key: str = "owner1", rate: str = "1000.00", active: bool = True) -> int:
    with test_env["Session"]() as db:
        item = Listing(
            owner_id=test_env["ids"][owner_key],
            name="Test DSLR Kit",
            description="Complete DSLR kit ready for booking lifecycle tests.",
            category="Cameras & Video",
            location="Hyderabad",
            rental_rate=Decimal(rate),
            rate_unit="day",
            is_active=active,
            moderation_status="approved",
        )
        db.add(item)
        db.commit()
        return item.id


def test_booking_validations_price_calc_and_self_rent(test_env, make_client):
    listing_id = _create_listing(test_env, rate="1000.00")
    inactive_id = _create_listing(test_env, rate="500.00", active=False)

    # Owner cannot rent own listing
    owner = login(make_client(), "owner1@test.local", "Pass@12345")
    owner_csrf = extract_csrf(owner.get("/owner").text)
    self_get = owner.get(f"/listings/{listing_id}/book")
    assert self_get.status_code == 303
    self_post = owner.post(
        f"/listings/{listing_id}/book",
        data={
            "start_date": (date.today() + timedelta(days=2)).isoformat(),
            "end_date": (date.today() + timedelta(days=5)).isoformat(),
            "csrf_token": owner_csrf,
        },
    )
    assert self_post.status_code == 400
    assert "cannot rent your own listing" in self_post.text.lower()

    renter = login(make_client(), "renter1@test.local", "Pass@12345")
    csrf = extract_csrf(renter.get(f"/listings/{listing_id}/book").text)

    # Inactive listing blocked
    inactive_resp = renter.post(
        f"/listings/{inactive_id}/book",
        data={
            "start_date": (date.today() + timedelta(days=2)).isoformat(),
            "end_date": (date.today() + timedelta(days=4)).isoformat(),
            "csrf_token": csrf,
        },
    )
    assert inactive_resp.status_code == 400
    assert "not available" in inactive_resp.text.lower()

    # Invalid date range: end <= start
    bad_range = renter.post(
        f"/listings/{listing_id}/book",
        data={
            "start_date": (date.today() + timedelta(days=5)).isoformat(),
            "end_date": (date.today() + timedelta(days=5)).isoformat(),
            "csrf_token": csrf,
        },
    )
    assert bad_range.status_code == 400
    assert "after the start date" in bad_range.text.lower()

    # Tampered total_price MUST be ignored — server calculates 3 days × ₹1,000 = ₹3,000
    ok_book = renter.post(
        f"/listings/{listing_id}/book",
        data={
            "start_date": (date.today() + timedelta(days=10)).isoformat(),
            "end_date": (date.today() + timedelta(days=13)).isoformat(),
            "total_price": "1.00",
            "csrf_token": csrf,
        },
    )
    assert ok_book.status_code == 303
    with test_env["Session"]() as db:
        b = db.get(Booking, 1)
        assert b is not None
        assert b.rental_duration == 3
        assert b.total_price == Decimal("3000.00")
        assert b.status == BookingStatus.PENDING.value


def test_overlap_prevention_adjacent_allowed_and_lifecycle(test_env, make_client):
    listing_id = _create_listing(test_env, rate="500.00")
    s1 = (date.today() + timedelta(days=10)).isoformat()
    e1 = (date.today() + timedelta(days=14)).isoformat()
    # Overlapping request [12, 16)
    s2 = (date.today() + timedelta(days=12)).isoformat()
    e2 = (date.today() + timedelta(days=16)).isoformat()
    # Adjacent non-overlapping request [14, 17) — ALLOWED under exclusive end-date policy!
    s3 = e1
    e3 = (date.today() + timedelta(days=17)).isoformat()

    r1 = login(make_client(), "renter1@test.local", "Pass@12345")
    r2 = login(make_client(), "renter2@test.local", "Pass@12345")

    r1_csrf = extract_csrf(r1.get(f"/listings/{listing_id}/book").text)
    r2_csrf = extract_csrf(r2.get(f"/listings/{listing_id}/book").text)

    # Both pending requests allowed before confirmation
    assert r1.post(f"/listings/{listing_id}/book", data={"start_date": s1, "end_date": e1, "csrf_token": r1_csrf}).status_code == 303
    assert r2.post(f"/listings/{listing_id}/book", data={"start_date": s2, "end_date": e2, "csrf_token": r2_csrf}).status_code == 303
    # Adjacent request allowed too
    assert r2.post(f"/listings/{listing_id}/book", data={"start_date": s3, "end_date": e3, "csrf_token": r2_csrf}).status_code == 303

    # Privacy check: renter2 cannot inspect renter1's booking
    assert r2.get("/renter/bookings/1").status_code == 403

    owner = login(make_client(), "owner1@test.local", "Pass@12345")
    o_csrf = extract_csrf(owner.get("/owner").text)

    # Cannot handover or return a PENDING booking
    owner.post("/owner/bookings/1/handover", data={"csrf_token": o_csrf})
    owner.post("/owner/bookings/1/return", data={"csrf_token": o_csrf})
    with test_env["Session"]() as db:
        assert db.get(Booking, 1).status == BookingStatus.PENDING.value

    # Approve booking #1 -> succeeds
    assert owner.post("/owner/bookings/1/approve", data={"csrf_token": o_csrf}).status_code == 303
    with test_env["Session"]() as db:
        assert db.get(Booking, 1).status == BookingStatus.APPROVED.value

    # Approving overlapping pending booking #2 -> MUST BE BLOCKED!
    owner.post("/owner/bookings/2/approve", data={"csrf_token": o_csrf})
    with test_env["Session"]() as db:
        assert db.get(Booking, 2).status == BookingStatus.PENDING.value

    # Approving adjacent non-overlapping booking #3 -> MUST SUCCEED!
    owner.post("/owner/bookings/3/approve", data={"csrf_token": o_csrf})
    with test_env["Session"]() as db:
        assert db.get(Booking, 3).status == BookingStatus.APPROVED.value

    # Cannot return booking #1 BEFORE handover
    owner.post("/owner/bookings/1/return", data={"csrf_token": o_csrf})
    with test_env["Session"]() as db:
        assert db.get(Booking, 1).status == BookingStatus.APPROVED.value

    # Handover booking #1 -> handed_over
    owner.post("/owner/bookings/1/handover", data={"csrf_token": o_csrf})
    with test_env["Session"]() as db:
        assert db.get(Booking, 1).status == BookingStatus.HANDED_OVER.value

    # Return booking #1 -> returned (completed)
    owner.post("/owner/bookings/1/return", data={"csrf_token": o_csrf})
    with test_env["Session"]() as db:
        b1 = db.get(Booking, 1)
        assert b1.status == BookingStatus.RETURNED.value
        assert len(b1.events) == 4  # requested, approved, handed_over, returned

    # Rejecting booking #2 works cleanly
    owner.post("/owner/bookings/2/reject", data={"csrf_token": o_csrf})
    with test_env["Session"]() as db:
        assert db.get(Booking, 2).status == BookingStatus.REJECTED.value
