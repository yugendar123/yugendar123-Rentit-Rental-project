"""Tests for listing CRUD, ownership enforcement, search/filter, and image upload validation."""

from __future__ import annotations

import io
from PIL import Image

from tests.conftest import extract_csrf, login


def _make_png_bytes(width: int = 40, height: int = 40) -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", (width, height), color=(20, 120, 115))
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_owner_crud_ownership_and_discovery(make_client):
    owner1 = login(make_client(), "owner1@test.local", "Pass@12345")
    create_page = owner1.get("/owner/listings/create")
    csrf = extract_csrf(create_page.text)

    png_bytes = _make_png_bytes()
    resp = owner1.post(
        "/owner/listings/create",
        data={
            "name": "Sony Alpha A7 Camera",
            "description": "Full-frame mirrorless camera ideal for photography and video projects.",
            "category": "Cameras & Video",
            "location": "Madhapur",
            "condition": "Like New",
            "rental_rate": "1500",
            "rate_unit": "day",
            "quantity": "1",
            "csrf_token": csrf,
        },
        files={"image": ("camera.png", png_bytes, "image/png")},
    )
    assert resp.status_code == 303
    assert resp.headers["location"] == "/owner/listings"

    owner1_list = owner1.get("/owner/listings")
    assert "Sony Alpha A7 Camera" in owner1_list.text

    # Public GET search finds it
    public = make_client()
    found = public.get("/listings?q=Sony&category=Cameras+%26+Video&location=Madhapur")
    assert found.status_code == 200
    assert "Sony Alpha A7 Camera" in found.text

    # Non-matching filter excludes it
    missed = public.get("/listings?q=Sony&location=Secunderabad")
    assert "Sony Alpha A7 Camera" not in missed.text

    # Owner 2 MUST NOT be able to edit or deactivate Owner 1's listing
    owner2 = login(make_client(), "owner2@test.local", "Pass@12345")
    owner2_csrf = extract_csrf(owner2.get("/owner").text)
    assert owner2.get("/owner/listings/1/edit").status_code == 403
    assert owner2.post("/owner/listings/1/deactivate", data={"csrf_token": owner2_csrf}).status_code == 403

    # Owner 1 deactivates listing — disappears from discovery
    deact = owner1.post("/owner/listings/1/deactivate", data={"csrf_token": extract_csrf(owner1_list.text)})
    assert deact.status_code == 303
    assert "Sony Alpha A7 Camera" not in public.get("/listings").text
    assert public.get("/listings/1").status_code == 404


def test_upload_validation_rejects_bad_files_and_oversized(make_client):
    owner = login(make_client(), "owner1@test.local", "Pass@12345")
    csrf = extract_csrf(owner.get("/owner/listings/create").text)
    base_data = {
        "name": "Upload Validation Item",
        "description": "Testing strict server-side image upload validation rules.",
        "category": "Electronics",
        "location": "Hyderabad",
        "rental_rate": "500",
        "rate_unit": "day",
        "csrf_token": csrf,
    }

    # Executable / disallowed extension
    bad_ext = owner.post("/owner/listings/create", data=base_data, files={"image": ("shell.php", b"<?php echo 1;", "application/x-php")})
    assert bad_ext.status_code == 400
    assert "Invalid image format" in bad_ext.text

    # Spoofed extension with text payload
    spoofed = owner.post("/owner/listings/create", data=base_data, files={"image": ("fake.png", b"not really an image", "image/png")})
    assert spoofed.status_code == 400
    assert "not a valid or readable image" in spoofed.text

    # Oversized file (> 1 MB configured in test_env)
    huge_payload = b"\x89PNG\r\n\x1a\n" + (b"0" * (1024 * 1024 + 100))
    too_big = owner.post("/owner/listings/create", data=base_data, files={"image": ("huge.png", huge_payload, "image/png")})
    assert too_big.status_code == 400
    assert "too large" in too_big.text
