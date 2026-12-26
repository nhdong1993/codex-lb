"""Add operator-defined app tags for request logs.

Revision ID: 20261226_000000_add_client_app_tags
Revises: 20261218_000000_add_bridge_ring_inflight_json
Create Date: 2026-12-26
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "20261226_000000_add_client_app_tags"
down_revision = "20261218_000000_add_bridge_ring_inflight_json"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "dashboard_settings",
        sa.Column("client_app_tags_json", sa.Text(), nullable=False, server_default=sa.text("'[]'")),
    )


def downgrade() -> None:
    op.drop_column("dashboard_settings", "client_app_tags_json")
