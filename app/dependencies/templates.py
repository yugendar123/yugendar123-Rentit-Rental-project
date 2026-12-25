"""Shared Jinja2Templates instance with custom formatting filters."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from fastapi.templating import Jinja2Templates

from app.config import ITEM_CONDITIONS, LISTING_CATEGORIES, LISTING_LOCATIONS
from app.models.booking import STATUS_LABELS

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


def format_currency(value: Decimal | float | int | None) -> str:
    """Format numeric amounts cleanly in INR (₹) with Indian/international grouping."""
    if value is None:
        return "₹0"
    dec = Decimal(str(value))
    if dec == dec.to_integral_value():
        num_str = f"{int(dec):,}"
    else:
        num_str = f"{dec:,.2f}"
    return f"₹{num_str}"


def format_date(value: date | datetime | None) -> str:
    if value is None:
        return "—"
    return value.strftime("%d %b %Y")


def format_datetime(value: datetime | None) -> str:
    if value is None:
        return "—"
    return value.strftime("%d %b %Y, %I:%M %p")


def status_label(status: str | None) -> str:
    if not status:
        return "Unknown"
    return STATUS_LABELS.get(status, status.replace("_", " ").title())


templates.env.filters["currency"] = format_currency
templates.env.filters["date_fmt"] = format_date
templates.env.filters["datetime_fmt"] = format_datetime
templates.env.filters["status_label"] = status_label
templates.env.globals["CATEGORIES"] = LISTING_CATEGORIES
templates.env.globals["LOCATIONS"] = LISTING_LOCATIONS
templates.env.globals["CONDITIONS"] = ITEM_CONDITIONS
