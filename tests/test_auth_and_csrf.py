"""Tests for authentication, server-side sessions, CSRF protection, and RBAC."""

from __future__ import annotations

from tests.conftest import extract_csrf, login


def test_register_login_logout_flow(make_client):
    client = make_client()
    reg_page = client.get("/register")
    assert reg_page.status_code == 200
    assert "script-src 'none'" in reg_page.headers.get("content-security-policy", "")
    assert "<script" not in reg_page.text.lower()
    csrf = extract_csrf(reg_page.text)

    # Attempt admin self-registration — must be rejected
    bad_role = client.post(
        "/register",
        data={
            "full_name": "Evil Admin",
            "email": "evil@test.local",
            "password": "Password123!",
            "confirm_password": "Password123!",
            "role": "admin",
            "csrf_token": csrf,
        },
    )
    assert bad_role.status_code == 400
    assert "Renter or Owner" in bad_role.text

    # Valid renter registration
    ok_reg = client.post(
        "/register",
        data={
            "full_name": "New Renter",
            "email": "newrenter@test.local",
            "password": "Password123!",
            "confirm_password": "Password123!",
            "role": "renter",
            "csrf_token": csrf,
        },
    )
    assert ok_reg.status_code == 303
    assert ok_reg.headers["location"] == "/renter/bookings"

    dash = client.get("/renter/bookings")
    assert dash.status_code == 200
    assert "New Renter" in dash.text
    assert "password_hash" not in dash.text

    # Logout via CSRF-protected POST
    logout_csrf = extract_csrf(dash.text)
    out = client.post("/logout", data={"csrf_token": logout_csrf})
    assert out.status_code == 303

    # Protected dashboard redirects to login after logout
    after = client.get("/renter/bookings")
    assert after.status_code == 303
    assert after.headers["location"].startswith("/login")


def test_unauthenticated_and_role_boundaries(make_client):
    anon = make_client()
    for path in ("/owner", "/owner/listings", "/renter/bookings", "/admin", "/profile"):
        resp = anon.get(path)
        assert resp.status_code == 303
        assert resp.headers["location"].startswith("/login")

    renter = login(make_client(), "renter1@test.local", "Pass@12345")
    assert renter.get("/owner").status_code == 403
    assert renter.get("/admin").status_code == 403
    assert renter.get("/renter/bookings").status_code == 200

    owner = login(make_client(), "owner1@test.local", "Pass@12345")
    assert owner.get("/admin").status_code == 403
    assert owner.get("/renter/bookings").status_code == 403
    assert owner.get("/owner").status_code == 200

    admin = login(make_client(), "admin@test.local", "Admin@12345")
    assert admin.get("/admin").status_code == 200
    assert admin.get("/owner").status_code == 403


def test_csrf_rejection_on_mutating_posts(make_client):
    anon = make_client()
    anon.get("/login")
    bad_login = anon.post("/login", data={"email": "owner1@test.local", "password": "Pass@12345", "csrf_token": "wrong"})
    assert bad_login.status_code == 403

    owner = login(make_client(), "owner1@test.local", "Pass@12345")
    missing_csrf = owner.post("/logout", data={})
    assert missing_csrf.status_code == 403
    bad_create = owner.post(
        "/owner/listings/create",
        data={
            "name": "Fake Item",
            "description": "This should fail CSRF verification immediately.",
            "category": "Electronics",
            "location": "Hyderabad",
            "rental_rate": "500",
            "rate_unit": "day",
            "csrf_token": "forged-token",
        },
    )
    assert bad_create.status_code == 403
