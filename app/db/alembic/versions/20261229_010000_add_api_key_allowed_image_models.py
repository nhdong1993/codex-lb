"""add the per-key image model policy

Revision ID: 20261229_010000_add_api_key_allowed_image_models
Revises: 20261229_000000_add_images_default_model
Create Date: 2026-12-29
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.engine import Connection

revision = "20261229_010000_add_api_key_allowed_image_models"
down_revision = "20261229_000000_add_images_default_model"
branch_labels = None
depends_on = None


def _columns(connection: Connection, table_name: str) -> set[str]:
    inspector = sa.inspect(connection)
    if not inspector.has_table(table_name):
        return set()
    return {str(column["name"]) for column in inspector.get_columns(table_name) if column.get("name") is not None}


def upgrade() -> None:
    # Nullable without a backfill: NULL follows the image names in allowed_models, which other writers own.
    columns = _columns(op.get_bind(), "api_keys")
    if columns and "allowed_image_models" not in columns:
        with op.batch_alter_table("api_keys") as batch_op:
            batch_op.add_column(sa.Column("allowed_image_models", sa.Text(), nullable=True))


def downgrade() -> None:
    if "allowed_image_models" in _columns(op.get_bind(), "api_keys"):
        with op.batch_alter_table("api_keys") as batch_op:
            batch_op.drop_column("allowed_image_models")
