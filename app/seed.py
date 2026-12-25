"""Idempotent seed script populating demo users, listings, bookings, and lifecycle events."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models.booking import Booking, BookingStatus
from app.models.booking_event import BookingEvent
from app.models.listing import Listing
from app.models.profile import OwnerProfile, RenterProfile
from app.models.user import User, UserRole
from app.security import hash_password


def seed_demo_data(db: Session) -> bool:
    """Seed sample data if database has no users yet. Returns True if seeded."""
    if db.scalar(select(User.id).limit(1)) is not None:
        return False

    # Users (passwords documented in README.md for local demo/evaluation)
    owner_john = User(
        full_name="John Doe",
        email="owner@rentit.local",
        password_hash=hash_password("Owner@12345"),
        role=UserRole.OWNER.value,
        is_active=True,
    )
    owner_meera = User(
        full_name="Meera Krishnan",
        email="meera@rentit.local",
        password_hash=hash_password("Owner@12345"),
        role=UserRole.OWNER.value,
        is_active=True,
    )
    renter_amit = User(
        full_name="Amit Verma",
        email="renter@rentit.local",
        password_hash=hash_password("Renter@12345"),
        role=UserRole.RENTER.value,
        is_active=True,
    )
    renter_priya = User(
        full_name="Priya Sharma",
        email="priya@rentit.local",
        password_hash=hash_password("Renter@12345"),
        role=UserRole.RENTER.value,
        is_active=True,
    )
    admin_user = User(
        full_name="RentIt Admin",
        email="admin@rentit.local",
        password_hash=hash_password("Admin@12345"),
        role=UserRole.ADMIN.value,
        is_active=True,
    )

    db.add_all([owner_john, owner_meera, renter_amit, renter_priya, admin_user])
    db.flush()

    db.add_all([
        OwnerProfile(
            user_id=owner_john.id,
            business_name="Hyderabad Gear Hub",
            contact_details="+91 98480 11223",
            address="Road No. 12, Banjara Hills, Hyderabad",
            verification_status="verified",
        ),
        OwnerProfile(
            user_id=owner_meera.id,
            business_name="Studio & Trail Rentals",
            contact_details="+91 98480 44556",
            address="HITEC City Main Road, Madhapur",
            verification_status="verified",
        ),
        RenterProfile(
            user_id=renter_amit.id,
            contact_details="+91 90001 33445",
            address="Gachibowli, Hyderabad",
            preferred_category="Cameras & Video",
        ),
        RenterProfile(
            user_id=renter_priya.id,
            contact_details="+91 90001 77889",
            address="Kondapur, Hyderabad",
            preferred_category="Outdoor & Camping",
        ),
    ])

    listings = [
        Listing(
            owner_id=owner_john.id,
            name="Canon EOS 90D DSLR",
            description=(
                "High-performance 32.5 MP APS-C DSLR camera with 18–135mm IS USM lens. "
                "Ideal for travel photography, college fests, portraits, and 4K video shoots. "
                "Clean sensor, crisp autofocus, and well cared for."
            ),
            category="Cameras & Video",
            location="Hyderabad",
            condition="Like New",
            image_path="/static/images/canon-eos-90d.jpg",
            rental_rate=Decimal("1200.00"),
            rate_unit="day",
            quantity=1,
            included_accessories="18–135mm lens, 2 batteries, charger, 64GB SD card, padded camera bag",
            pickup_notes="Pickup near Banjara Hills Road 12 between 9 AM – 8 PM.",
            is_active=True,
            moderation_status="approved",
        ),
        Listing(
            owner_id=owner_john.id,
            name="Dell Inspiron 15 Laptop",
            description=(
                "Sleek 15.6\" Full HD laptop powered by Intel Core i5, 16GB RAM, and 512GB NVMe SSD. "
                "Great for hackathons, remote work sprints, presentations, and short-term software projects."
            ),
            category="Electronics",
            location="Gachibowli",
            condition="Excellent",
            image_path="/static/images/dell-laptop.jpg",
            rental_rate=Decimal("600.00"),
            rate_unit="day",
            quantity=1,
            included_accessories="Original 65W charger, wireless mouse, protective sleeve",
            pickup_notes="Freshly reset guest account ready at handover. Bring valid government ID.",
            is_active=True,
            moderation_status="approved",
        ),
        Listing(
            owner_id=owner_john.id,
            name="Full HD Home Projector",
            description=(
                "Bright 1080p native portable projector with crisp keystone correction and HDMI/USB inputs. "
                "Perfect for rooftop movie nights, sports screenings, workshops, and team presentations."
            ),
            category="Home & Events",
            location="Secunderabad",
            condition="Excellent",
            image_path="/static/images/hd-projector.jpg",
            rental_rate=Decimal("800.00"),
            rate_unit="day",
            quantity=1,
            included_accessories="Remote control, HDMI cable, power adapter, tabletop tripod, carry pouch",
            pickup_notes="Tested before every handover. Indoor or shaded evening outdoor use recommended.",
            is_active=True,
            moderation_status="approved",
        ),
        Listing(
            owner_id=owner_meera.id,
            name="Cordless Drill & Bit Kit",
            description=(
                "Heavy-duty 18V brushless cordless drill and impact driver kit with dual rechargeable lithium batteries. "
                "Ideal for furniture assembly, shelf mounting, home renovation, and weekend DIY projects."
            ),
            category="Tools & DIY",
            location="Kondapur",
            condition="Good",
            image_path="/static/images/cordless-drill.jpg",
            rental_rate=Decimal("350.00"),
            rate_unit="day",
            quantity=1,
            included_accessories="2x 18V batteries, fast charger, 42-piece bit organizer case",
            pickup_notes="Batteries fully charged at pickup. Return clean inside the organizer case.",
            is_active=True,
            moderation_status="approved",
        ),
        Listing(
            owner_id=owner_meera.id,
            name="Dreadnought Acoustic Guitar",
            description=(
                "Warm spruce-top full-size acoustic guitar with low action and balanced tone. "
                "Suitable for acoustic gigs, jam sessions, music practice, or weekend travel trips."
            ),
            category="Music & Audio",
            location="Madhapur",
            condition="Like New",
            image_path="/static/images/acoustic-guitar.jpg",
            rental_rate=Decimal("400.00"),
            rate_unit="day",
            quantity=1,
            included_accessories="Padded gig bag, clip-on tuner, capo, 3 picks, adjustable strap",
            pickup_notes="Please keep away from direct rain or excessive heat.",
            is_active=True,
            moderation_status="approved",
        ),
        Listing(
            owner_id=owner_john.id,
            name="Camping Tent (4 Person)",
            description=(
                "Spacious weather-resistant dome camping tent with dual vestibule doors and mesh ventilation. "
                "Sets up in under 10 minutes — ideal for Ananthagiri Hills, Vikarabad, or weekend camping trips."
            ),
            category="Outdoor & Camping",
            location="Secunderabad",
            condition="Well Maintained",
            image_path="/static/images/camping-tent.svg",
            rental_rate=Decimal("250.00"),
            rate_unit="day",
            quantity=2,
            included_accessories="Rainfly, fiberglass poles, 8 aluminum stakes, groundsheet, carry bag",
            pickup_notes="Shake out dust and ensure tent is dry before returning.",
            is_active=True,
            moderation_status="approved",
        ),
        Listing(
            owner_id=owner_meera.id,
            name="Hardtail Mountain Bike",
            description=(
                "Sturdy 21-speed hardtail mountain bike with front suspension and disc brakes. "
                "Great for morning trail rides, city commutes, fitness cycling, and weekend outings."
            ),
            category="Sports & Fitness",
            location="Madhapur",
            condition="Excellent",
            image_path="/static/images/mountain-bike.svg",
            rental_rate=Decimal("300.00"),
            rate_unit="day",
            quantity=1,
            included_accessories="Adjustable helmet, cable lock, rechargeable front & tail lights",
            pickup_notes="Brakes and tire pressure inspected before every handover.",
            is_active=True,
            moderation_status="approved",
        ),
    ]
    db.add_all(listings)
    db.flush()

    today = date.today()
    camera, laptop, projector, drill, guitar, tent, bike = listings

    def make_booking(listing: Listing, renter: User, start_offset: int, end_offset: int, status_val: str, r_note: str, o_note: str | None = None):
        s = today + timedelta(days=start_offset)
        e = today + timedelta(days=end_offset)
        days = (e - s).days
        total = (listing.rental_rate * Decimal(days)).quantize(Decimal("0.01"))
        b = Booking(
            listing_id=listing.id,
            renter_id=renter.id,
            start_date=s,
            end_date=e,
            rental_duration=days,
            unit_rate_snapshot=listing.rental_rate,
            total_price=total,
            status=status_val,
            renter_notes=r_note,
            owner_notes=o_note,
        )
        db.add(b)
        db.flush()
        db.add(BookingEvent(booking_id=b.id, event_type="requested", changed_by=renter.id, notes=f"Requested for {days} day(s) at ₹{total:,.2f}."))
        if status_val == BookingStatus.REJECTED.value:
            db.add(BookingEvent(booking_id=b.id, event_type="rejected", changed_by=listing.owner_id, notes=o_note or "Declined by owner."))
        elif status_val in {BookingStatus.APPROVED.value, BookingStatus.HANDED_OVER.value, BookingStatus.RETURNED.value}:
            db.add(BookingEvent(booking_id=b.id, event_type="approved", changed_by=listing.owner_id, notes="Availability verified and booking approved."))
        if status_val in {BookingStatus.HANDED_OVER.value, BookingStatus.RETURNED.value}:
            db.add(BookingEvent(booking_id=b.id, event_type="handed_over", changed_by=listing.owner_id, notes="Item inspected and handed over to renter."))
        if status_val == BookingStatus.RETURNED.value:
            db.add(BookingEvent(booking_id=b.id, event_type="returned", changed_by=listing.owner_id, notes="Returned in great condition. Rental closed."))
        return b

    # Seed realistic lifecycle across all statuses!
    make_booking(camera, renter_amit, 5, 8, BookingStatus.PENDING.value, "Need for a weekend family event shoot.")
    make_booking(tent, renter_priya, 6, 10, BookingStatus.PENDING.value, "Planning a trip to Ananthagiri Hills with friends.")
    make_booking(laptop, renter_amit, 1, 5, BookingStatus.APPROVED.value, "4-day hackathon sprint in Gachibowli.", "Approved — pickup anytime after 10 AM.")
    make_booking(projector, renter_priya, -1, 2, BookingStatus.HANDED_OVER.value, "Team movie night screening.", "Handed over with HDMI cable and remote.")
    make_booking(camera, renter_priya, -12, -9, BookingStatus.RETURNED.value, "Outdoor portrait photoshoot.", "All gear returned clean.")
    make_booking(guitar, renter_amit, -8, -5, BookingStatus.RETURNED.value, "Acoustic open-mic weekend.", "Returned with tuner and picks.")
    make_booking(drill, renter_priya, -6, -4, BookingStatus.REJECTED.value, "Wall mounting shelves.", "Unavailable due to scheduled maintenance.")

    db.commit()
    return True


if __name__ == "__main__":
    with SessionLocal() as session:
        seeded = seed_demo_data(session)
        print("Demo data seeded successfully." if seeded else "Database already contains users; skipping seed.")
