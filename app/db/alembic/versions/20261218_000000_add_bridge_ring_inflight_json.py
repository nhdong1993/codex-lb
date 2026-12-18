"""Add bridge_ring_members.inflight_json.

Revision ID: 20261218_000000_add_bridge_ring_inflight_json
Revises: 20261210_000000_add_min_client_install_version
Create Date: 2026-12-18
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "20261218_000000_add_bridge_ring_inflight_json"
down_revision = "20261210_000000_add_min_client_install_version"
branch_labels = None
depends_on = None

_TABLE = "bridge_ring_members"
_COLUMN = "inflight_json"


def _columns(bind: sa.engine.Connection) -> set[str]:
    return {column["name"] for column in sa.inspect(bind).get_columns(_TABLE)}


def upgrade() -> None:
    if _COLUMN not in _columns(op.get_bind()):
        with op.batch_alter_table(_TABLE) as batch_op:
            batch_op.add_column(sa.Column(_COLUMN, sa.Text(), nullable=True))


def downgrade() -> None:
    if _COLUMN in _columns(op.get_bind()):
        with op.batch_alter_table(_TABLE) as batch_op:
            batch_op.drop_column(_COLUMN)
