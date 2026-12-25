"""Shared pytest fixtures using an isolated temporary SQLite database and upload directory."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

import app.config as config_module
import app.database as database_module
import app.main as main_module
import app.models  # noqa: F401
from app.database import Base, get_db
from app.models.profile import OwnerProfile, RenterProfile
from app.models.user import User, UserRole
from app.security import hash_password


def extract_csrf(html: str) -> str:
    match = re.search(r'name="csrf_token"\s+value="([^"]+)"', html)
    assert match is not None, "Expected a hidden csrf_token input in the HTML response."
    return match.group(1)


@pytest.fixture()
def test_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_path = tmp_path / "test_rentit.db"
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    db_url = f"sqlite:///{db_path.as_posix()}"

    test_engine = create_engine(db_url, connect_args={"check_same_thread": False, "timeout": 30}, future=True)

    @event.listens_for(test_engine, "connect")
    def _set_fk(dbapi_connection, _record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    TestingSession = sessionmaker(bind=test_engine, autoflush=False, autocommit=False, expire_on_commit=False)
    Base.metadata.create_all(bind=test_engine)

    # Override settings & session factories for complete isolation
    test_settings = config_module.Settings(
        database_url=db_url,
        upload_dir=upload_dir,
        max_upload_size_mb=1,
        auto_seed_demo_data=False,
        session_cookie_secure=False,
    )
    monkeypatch.setattr(config_module, "settings", test_settings)
    monkeypatch.setattr(main_module, "settings", test_settings)
    monkeypatch.setattr(main_module, "SessionLocal", TestingSession)
    import app.services.upload_service as upload_mod
    monkeypatch.setattr(upload_mod, "settings", test_settings)

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    main_module.app.dependency_overrides[get_db] = override_get_db

    # Pre-seed standard users for tests
    with TestingSession() as db:
        owner1 = User(full_name="Owner One", email="owner1@test.local", password_hash=hash_password("Pass@12345"), role=UserRole.OWNER.value, is_active=True)
        owner2 = User(full_name="Owner Two", email="owner2@test.local", password_hash=hash_password("Pass@12345"), role=UserRole.OWNER.value, is_active=True)
        renter1 = User(full_name="Renter One", email="renter1@test.local", password_hash=hash_password("Pass@12345"), role=UserRole.RENTER.value, is_active=True)
        renter2 = User(full_name="Renter Two", email="renter2@test.local", password_hash=hash_password("Pass@12345"), role=UserRole.RENTER.value, is_active=True)
        admin = User(full_name="Admin User", email="admin@test.local", password_hash=hash_password("Admin@12345"), role=UserRole.ADMIN.value, is_active=True)
        db.add_all([owner1, owner2, renter1, renter2, admin])
        db.flush()
        db.add_all([
            OwnerProfile(user_id=owner1.id, verification_status="verified"),
            OwnerProfile(user_id=owner2.id, verification_status="verified"),
            RenterProfile(user_id=renter1.id),
            RenterProfile(user_id=renter2.id),
        ])
        db.commit()
        ids = {
            "owner1": owner1.id,
            "owner2": owner2.id,
            "renter1": renter1.id,
            "renter2": renter2.id,
            "admin": admin.id,
        }

    yield {
        "Session": TestingSession,
        "engine": test_engine,
        "upload_dir": upload_dir,
        "ids": ids,
    }

    main_module.app.dependency_overrides.clear()
    test_engine.dispose()


@pytest.fixture()
def make_client(test_env):
    def _factory() -> TestClient:
        return TestClient(main_module.app, follow_redirects=False)
    return _factory


def login(client: TestClient, email: str, password: str) -> TestClient:
    page = client.get("/login")
    assert page.status_code == 200
    csrf = extract_csrf(page.text)
    resp = client.post("/login", data={"email": email, "password": password, "csrf_token": csrf})
    assert resp.status_code == 303, f"Login failed for {email}: {resp.status_code} {resp.text[:300]}"
    return client
