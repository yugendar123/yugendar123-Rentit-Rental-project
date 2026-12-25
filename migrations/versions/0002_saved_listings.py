"""Add user saved listings.

Revision ID: 0002_saved_listings
Revises: 0001_initial_schema
Create Date: 2026-12-26 00:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_saved_listings"
down_revision: str | None = "0001_initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "saved_listings",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("listing_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["listing_id"], ["listings.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "listing_id", name="uq_saved_listings_user_listing"),
    )
    op.create_index(op.f("ix_saved_listings_user_id"), "saved_listings", ["user_id"], unique=False)
    op.create_index(op.f("ix_saved_listings_listing_id"), "saved_listings", ["listing_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_saved_listings_listing_id"), table_name="saved_listings")
    op.drop_index(op.f("ix_saved_listings_user_id"), table_name="saved_listings")
    op.drop_table("saved_listings")
