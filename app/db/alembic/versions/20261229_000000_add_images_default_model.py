"""add dashboard image default model setting

Revision ID: 20261229_000000_add_images_default_model
Revises: 20261226_000000_add_client_app_tags
Create Date: 2026-12-29
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.engine import Connection

revision = "20261229_000000_add_images_default_model"
down_revision = "20261226_000000_add_client_app_tags"
branch_labels = None
depends_on = None


def _columns(connection: Connection, table_name: str) -> set[str]:
    inspector = sa.inspect(connection)
    if not inspector.has_table(table_name):
        return set()
    return {str(column["name"]) for column in inspector.get_columns(table_name) if column.get("name") is not None}


def upgrade() -> None:
    # Nullable without a seed: NULL inherits CODEX_LB_IMAGES_DEFAULT_MODEL.
    dashboard_columns = _columns(op.get_bind(), "dashboard_settings")
    if dashboard_columns and "images_default_model" not in dashboard_columns:
        with op.batch_alter_table("dashboard_settings") as batch_op:
            batch_op.add_column(sa.Column("images_default_model", sa.String(), nullable=True))


def downgrade() -> None:
    if "images_default_model" in _columns(op.get_bind(), "dashboard_settings"):
        with op.batch_alter_table("dashboard_settings") as batch_op:
            batch_op.drop_column("images_default_model")
