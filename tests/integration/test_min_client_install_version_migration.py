from __future__ import annotations

from pathlib import Path

import pytest
from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text

from app.db.migrate import _build_alembic_config, check_schema_drift, run_upgrade

pytestmark = pytest.mark.integration

PARENT = "20261031_000000_add_account_reserved_api_key"
REVISION = "20261210_000000_add_min_client_install_version"
COLUMN = "min_client_install_version"


def test_min_client_install_version_migration_backfill_downgrade_reupgrade_and_single_head(tmp_path: Path) -> None:
    database = tmp_path / "min-client-install-version.db"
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
            assert connection.execute(text(f"SELECT {COLUMN} FROM dashboard_settings")).scalar_one() == 0
            connection.execute(text(f"UPDATE dashboard_settings SET {COLUMN} = 2 WHERE id = 1"))
        # Re-running upgrade must preserve an operator's configured minimum version.
        run_upgrade(url, "head", bootstrap_legacy=False)
        with engine.connect() as connection:
            assert connection.execute(text(f"SELECT {COLUMN} FROM dashboard_settings")).scalar_one() == 2
        command.downgrade(config, PARENT)
        with engine.connect() as connection:
            assert COLUMN not in {column["name"] for column in inspect(connection).get_columns("dashboard_settings")}
            assert connection.execute(text("SELECT prohibit_fast_mode FROM dashboard_settings")).scalar_one() == 1
        run_upgrade(url, "head", bootstrap_legacy=False)
        with engine.connect() as connection:
            assert connection.execute(text(f"SELECT {COLUMN} FROM dashboard_settings")).scalar_one() == 0
            assert connection.execute(text("SELECT prohibit_fast_mode FROM dashboard_settings")).scalar_one() == 1
        assert check_schema_drift(url) == ()
    finally:
        engine.dispose()
