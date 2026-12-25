"""Authentication, server-side session lifecycle, flash messages, and profile updates."""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models.profile import OwnerProfile, RenterProfile
from app.models.session import UserSession
from app.models.user import User, UserRole
from app.security import (
    generate_csrf_token,
    generate_session_token,
    hash_password,
    session_expiry,
    utcnow,
    verify_password,
)


class AuthError(Exception):
    """Domain error raised during authentication or registration."""

    def __init__(self, message: str, field_errors: dict[str, str] | None = None):
        super().__init__(message)
        self.message = message
        self.field_errors = field_errors or {}


def create_server_session(db: Session, user_id: int | None = None) -> UserSession:
    """Create a new server-side session with a fresh opaque ID and CSRF token."""
    sess = UserSession(
        id=generate_session_token(),
        user_id=user_id,
        csrf_token=generate_csrf_token(),
        expires_at=session_expiry(settings.session_max_age_seconds),
    )
    db.add(sess)
    db.commit()
    db.refresh(sess)
    return sess


def get_valid_session(db: Session, session_id: str | None) -> UserSession | None:
    """Fetch a non-expired server-side session by its opaque token."""
    if not session_id:
        return None
    sess = db.get(UserSession, session_id)
    if not sess:
        return None
    if sess.expires_at <= utcnow():
        db.delete(sess)
        db.commit()
        return None
    return sess


def rotate_session_for_user(db: Session, old_session: UserSession | None, user: User) -> UserSession:
    """Rotate session ID upon login/registration to prevent session fixation."""
    pending_flashes: str | None = None
    if old_session is not None:
        pending_flashes = old_session.flash_json
        db.delete(old_session)
        db.flush()

    new_sess = UserSession(
        id=generate_session_token(),
        user_id=user.id,
        csrf_token=generate_csrf_token(),
        flash_json=pending_flashes,
        expires_at=session_expiry(settings.session_max_age_seconds),
    )
    db.add(new_sess)
    db.commit()
    db.refresh(new_sess)
    return new_sess


def destroy_session(db: Session, session_id: str | None) -> None:
    """Delete a server-side session on logout."""
    if not session_id:
        return
    db.execute(delete(UserSession).where(UserSession.id == session_id))
    db.commit()


def purge_expired_sessions(db: Session) -> None:
    """Best-effort cleanup of expired sessions."""
    db.execute(delete(UserSession).where(UserSession.expires_at <= utcnow()))
    db.commit()


def add_flash(db: Session, sess: UserSession, category: str, message: str) -> None:
    """Queue a flash message on the server-side session (PRG pattern)."""
    messages: list[dict[str, str]] = []
    if sess.flash_json:
        try:
            loaded = json.loads(sess.flash_json)
            if isinstance(loaded, list):
                messages = loaded
        except json.JSONDecodeError:
            messages = []
    messages.append({"category": category, "message": message})
    sess.flash_json = json.dumps(messages)
    db.add(sess)
    db.commit()


def pop_flashes(db: Session, sess: UserSession | None) -> list[dict[str, str]]:
    """Consume and clear all queued flash messages for this session."""
    if not sess or not sess.flash_json:
        return []
    try:
        messages = json.loads(sess.flash_json)
        if not isinstance(messages, list):
            messages = []
    except json.JSONDecodeError:
        messages = []
    sess.flash_json = None
    db.add(sess)
    db.commit()
    return messages


def register_user(
    db: Session,
    full_name: str,
    email: str,
    password: str,
    confirm_password: str,
    role: str,
    contact_details: str = "",
) -> User:
    """Register a new Renter or Owner account (Admin self-registration is blocked)."""
    clean_name = full_name.strip()
    clean_email = email.strip().lower()
    clean_role = role.strip().lower()
    clean_contact = contact_details.strip()

    errors: dict[str, str] = {}
    if len(clean_name) < 2:
        errors["full_name"] = "Please enter your full name (at least 2 characters)."
    if len(clean_name) > 120:
        errors["full_name"] = "Full name must be 120 characters or fewer."

    if not clean_email or "@" not in clean_email or "." not in clean_email.split("@")[-1]:
        errors["email"] = "Please enter a valid email address."
    elif len(clean_email) > 180:
        errors["email"] = "Email address is too long."

    if len(password) < 8:
        errors["password"] = "Password must be at least 8 characters long."
    if password != confirm_password:
        errors["confirm_password"] = "Passwords do not match."

    if clean_role not in {UserRole.OWNER.value, UserRole.RENTER.value}:
        errors["role"] = "Please choose either Renter or Owner."

    existing = db.scalar(select(User).where(User.email == clean_email))
    if existing is not None:
        errors["email"] = "An account with this email already exists."

    if errors:
        raise AuthError("Please fix the highlighted fields and try again.", errors)

    user = User(
        full_name=clean_name,
        email=clean_email,
        password_hash=hash_password(password),
        role=clean_role,
        is_active=True,
    )
    db.add(user)
    db.flush()

    if clean_role == UserRole.OWNER.value:
        db.add(
            OwnerProfile(
                user_id=user.id,
                contact_details=clean_contact or None,
                verification_status="verified",
            )
        )
    else:
        db.add(
            RenterProfile(
                user_id=user.id,
                contact_details=clean_contact or None,
            )
        )

    db.commit()
    db.refresh(user)
    return user


def authenticate_user(db: Session, email: str, password: str) -> User:
    """Validate credentials and ensure account is active."""
    clean_email = email.strip().lower()
    if not clean_email or not password:
        raise AuthError("Please enter both your email address and password.")

    user = db.scalar(select(User).where(User.email == clean_email))
    if user is None or not verify_password(password, user.password_hash):
        raise AuthError("Invalid email address or password.")
    if not user.is_active:
        raise AuthError("This account has been deactivated. Please contact an administrator.")
    return user


def update_user_profile(db: Session, user: User, form_data: dict[str, Any]) -> None:
    """Update profile fields appropriate to the user's role."""
    full_name = str(form_data.get("full_name", "")).strip()
    if len(full_name) < 2 or len(full_name) > 120:
        raise AuthError(
            "Please enter a valid full name.",
            {"full_name": "Full name must be between 2 and 120 characters."},
        )

    user.full_name = full_name
    contact_details = str(form_data.get("contact_details", "")).strip()[:255] or None
    address = str(form_data.get("address", "")).strip()[:255] or None

    if user.role == UserRole.OWNER.value:
        profile = user.owner_profile or OwnerProfile(user_id=user.id, verification_status="verified")
        profile.business_name = str(form_data.get("business_name", "")).strip()[:150] or None
        profile.contact_details = contact_details
        profile.address = address
        db.add(profile)
    elif user.role == UserRole.RENTER.value:
        profile = user.renter_profile or RenterProfile(user_id=user.id)
        profile.contact_details = contact_details
        profile.address = address
        profile.preferred_category = str(form_data.get("preferred_category", "")).strip()[:100] or None
        db.add(profile)

    db.add(user)
    db.commit()
    db.refresh(user)
