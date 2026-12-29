from __future__ import annotations

from pathlib import Path

import pytest
from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text

from app.db.migrate import _build_alembic_config, check_schema_drift, run_upgrade

pytestmark = pytest.mark.integration

PARENT = "20261226_000000_add_client_app_tags"
REVISION = "20261229_000000_add_images_default_model"
COLUMN = "images_default_model"


def test_images_default_model_migration_keeps_data_downgrades_and_reupgrades(tmp_path: Path) -> None:
    database = tmp_path / "images-default-model.db"
    url = f"sqlite+aiosqlite:///{database}"
    config = _build_alembic_config(url)
    script = ScriptDirectory.from_config(config)
    assert script.get_heads() == ["20261229_010000_add_api_key_allowed_image_models"]
    assert script.get_revision(REVISION).down_revision == PARENT
    run_upgrade(url, PARENT, bootstrap_legacy=False)
    engine = create_engine(f"sqlite:///{database}")
    try:
        with engine.begin() as connection:
            connection.execute(text("UPDATE dashboard_settings SET prohibit_fast_mode = 1 WHERE id = 1"))
        run_upgrade(url, "head", bootstrap_legacy=False)
        with engine.begin() as connection:
            # An existing row inherits the environment value: no seed, no backfill.
            assert connection.execute(text(f"SELECT {COLUMN} FROM dashboard_settings")).scalar_one() is None
            connection.execute(text(f"UPDATE dashboard_settings SET {COLUMN} = 'gpt-image-2.6-flare' WHERE id = 1"))
        run_upgrade(url, "head", bootstrap_legacy=False)
        with engine.connect() as connection:
            assert connection.execute(text(f"SELECT {COLUMN} FROM dashboard_settings")).scalar_one() == (
                "gpt-image-2.6-flare"
            )
        command.downgrade(config, PARENT)
        with engine.connect() as connection:
            assert COLUMN not in {column["name"] for column in inspect(connection).get_columns("dashboard_settings")}
            assert connection.execute(text("SELECT prohibit_fast_mode FROM dashboard_settings")).scalar_one() == 1
        run_upgrade(url, "head", bootstrap_legacy=False)
        with engine.connect() as connection:
            assert connection.execute(text(f"SELECT {COLUMN} FROM dashboard_settings")).scalar_one() is None
            assert connection.execute(text("SELECT prohibit_fast_mode FROM dashboard_settings")).scalar_one() == 1
        assert check_schema_drift(url) == ()
    finally:
        engine.dispose()
