"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _parse_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    app_name: str = os.getenv("APP_NAME", "RentIt")
    app_env: str = os.getenv("APP_ENV", "development")
    debug: bool = _parse_bool(os.getenv("DEBUG"), default=False)
    database_url: str = os.getenv("DATABASE_URL", f"sqlite:///{(BASE_DIR / 'rentit.db').as_posix()}")
    secret_key: str = os.getenv("SECRET_KEY", "dev-only-change-me-in-production")
    session_cookie_name: str = os.getenv("SESSION_COOKIE_NAME", "rentit_session")
    session_max_age_seconds: int = int(os.getenv("SESSION_MAX_AGE_SECONDS", "604800"))
    session_cookie_secure: bool = _parse_bool(os.getenv("SESSION_COOKIE_SECURE"), default=False)
    upload_dir: Path = (BASE_DIR / os.getenv("UPLOAD_DIR", "./uploads")).resolve()
    max_upload_size_mb: int = int(os.getenv("MAX_UPLOAD_SIZE_MB", "5"))
    auto_seed_demo_data: bool = _parse_bool(os.getenv("AUTO_SEED_DEMO_DATA"), default=False)

    @property
    def max_upload_size_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")


settings = Settings()

LISTING_CATEGORIES: tuple[str, ...] = (
    "Electronics",
    "Cameras & Video",
    "Outdoor & Camping",
    "Sports & Fitness",
    "Tools & DIY",
    "Music & Audio",
    "Home & Events",
    "Travel & Accessories",
)

LISTING_LOCATIONS: tuple[str, ...] = (
    "Hyderabad",
    "Secunderabad",
    "Madhapur",
    "Gachibowli",
    "Banjara Hills",
    "Kondapur",
    "Jubilee Hills",
    "Kukatpally",
)

ITEM_CONDITIONS: tuple[str, ...] = (
    "Like New",
    "Excellent",
    "Good",
    "Well Maintained",
)
