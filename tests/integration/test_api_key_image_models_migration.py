from __future__ import annotations

from pathlib import Path

import pytest
from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text

from app.db.migrate import _build_alembic_config, check_schema_drift, run_upgrade

pytestmark = pytest.mark.integration

PARENT = "20261229_000000_add_images_default_model"
REVISION = "20261229_010000_add_api_key_allowed_image_models"
COLUMN = "allowed_image_models"
MODELS = '["gpt-5.6-luna","gpt-image-2"]'


def test_api_key_image_models_migration_keeps_keys_downgrades_and_reupgrades(tmp_path: Path) -> None:
    database = tmp_path / "api-key-image-models.db"
    url = f"sqlite+aiosqlite:///{database}"
    config = _build_alembic_config(url)
    script = ScriptDirectory.from_config(config)
    (head,) = script.get_heads()
    assert REVISION in {revision.revision for revision in script.iterate_revisions(head, "base")}
    assert script.get_revision(REVISION).down_revision == PARENT
    run_upgrade(url, PARENT, bootstrap_legacy=False)
    engine = create_engine(f"sqlite:///{database}")
    stored = text(f"SELECT allowed_models, {COLUMN} FROM api_keys")
    try:
        with engine.begin() as connection:
            # The columns DShop writes; the rest comes from server defaults.
            connection.execute(
                text(
                    "INSERT INTO api_keys (id, name, key_hash, key_prefix, allowed_models, is_active, created_at) "
                    "VALUES ('k', 'k', 'h', 'sk', :models, 1, '2026-12-29 00:00:00')"
                ),
                {"models": MODELS},
            )
        run_upgrade(url, "head", bootstrap_legacy=False)
        with engine.begin() as connection:
            assert tuple(connection.execute(stored).one()) == (MODELS, None)
            connection.execute(text(f"UPDATE api_keys SET {COLUMN} = '[]'"))
        run_upgrade(url, "head", bootstrap_legacy=False)
        with engine.connect() as connection:
            assert tuple(connection.execute(stored).one()) == (MODELS, "[]")
        command.downgrade(config, PARENT)
        with engine.connect() as connection:
            assert COLUMN not in {column["name"] for column in inspect(connection).get_columns("api_keys")}
            assert connection.execute(text("SELECT allowed_models FROM api_keys")).scalar_one() == MODELS
        run_upgrade(url, "head", bootstrap_legacy=False)
        with engine.connect() as connection:
            assert tuple(connection.execute(stored).one()) == (MODELS, None)
        assert check_schema_drift(url) == ()
    finally:
        engine.dispose()
