"""add dashboard minimum client install version setting

Revision ID: 20261210_000000_add_min_client_install_version
Revises: 20261011_020000_add_model_plan_routing_policies
Create Date: 2026-12-10
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.engine import Connection

revision = "20261210_000000_add_min_client_install_version"
down_revision = "20261011_020000_add_model_plan_routing_policies"
branch_labels = None
depends_on = None


def _columns(connection: Connection, table_name: str) -> set[str]:
    inspector = sa.inspect(connection)
    if not inspector.has_table(table_name):
        return set()
    return {str(column["name"]) for column in inspector.get_columns(table_name) if column.get("name") is not None}


def upgrade() -> None:
    bind = op.get_bind()
    dashboard_columns = _columns(bind, "dashboard_settings")
    if dashboard_columns and "min_client_install_version" not in dashboard_columns:
        with op.batch_alter_table("dashboard_settings") as batch_op:
            batch_op.add_column(
                sa.Column("min_client_install_version", sa.Integer(), nullable=False, server_default=sa.text("0"))
            )


def downgrade() -> None:
    bind = op.get_bind()
    dashboard_columns = _columns(bind, "dashboard_settings")
    if "min_client_install_version" in dashboard_columns:
        with op.batch_alter_table("dashboard_settings") as batch_op:
            batch_op.drop_column("min_client_install_version")
