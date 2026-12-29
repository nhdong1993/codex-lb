from __future__ import annotations

from pathlib import Path

import pytest
from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text

from app.db.migrate import _build_alembic_config, check_schema_drift, run_upgrade

pytestmark = pytest.mark.integration

PARENT = "20261218_000000_add_bridge_ring_inflight_json"
REVISION = "20261226_000000_add_client_app_tags"
COLUMN = "client_app_tags_json"


def test_client_app_tags_migration_backfill_downgrade_reupgrade_and_single_head(tmp_path: Path) -> None:
    database = tmp_path / "client-app-tags.db"
    url = f"sqlite+aiosqlite:///{database}"
    config = _build_alembic_config(url)
    assert ScriptDirectory.from_config(config).get_heads() == ["20261229_010000_add_api_key_allowed_image_models"]
    run_upgrade(url, PARENT, bootstrap_legacy=False)
    engine = create_engine(f"sqlite:///{database}")
    try:
        with engine.begin() as connection:
            connection.execute(text("UPDATE dashboard_settings SET prohibit_fast_mode = 1 WHERE id = 1"))
        run_upgrade(url, "head", bootstrap_legacy=False)
        with engine.begin() as connection:
            assert connection.execute(text(f"SELECT {COLUMN} FROM dashboard_settings")).scalar_one() == "[]"
            connection.execute(text(f"UPDATE dashboard_settings SET {COLUMN} = '[1]' WHERE id = 1"))
        # Re-running upgrade must preserve an operator's saved tags.
        run_upgrade(url, "head", bootstrap_legacy=False)
        with engine.connect() as connection:
            assert connection.execute(text(f"SELECT {COLUMN} FROM dashboard_settings")).scalar_one() == "[1]"
        command.downgrade(config, PARENT)
        with engine.connect() as connection:
            assert COLUMN not in {column["name"] for column in inspect(connection).get_columns("dashboard_settings")}
            assert connection.execute(text("SELECT prohibit_fast_mode FROM dashboard_settings")).scalar_one() == 1
        run_upgrade(url, "head", bootstrap_legacy=False)
        with engine.connect() as connection:
            assert connection.execute(text(f"SELECT {COLUMN} FROM dashboard_settings")).scalar_one() == "[]"
            assert connection.execute(text("SELECT prohibit_fast_mode FROM dashboard_settings")).scalar_one() == 1
        assert check_schema_drift(url) == ()
    finally:
        engine.dispose()
