import json
import sqlite3

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text


def _config(db_path):
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path}")
    return cfg


def test_upgrade_old_records_only_database(tmp_path):
    db_path = tmp_path / "old.db"
    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        CREATE TABLE records (
            id VARCHAR(24) PRIMARY KEY, kind VARCHAR(48), status VARCHAR(16),
            fields JSON, result JSON, created_at VARCHAR(40), updated_at VARCHAR(40)
        );
        INSERT INTO records VALUES (
            'legacy-1', 'warm-intro', 'ok', '{}',
            '{"summary": "旧记录"}', '2026-11-01T10:00:00+08:00', '2026-11-01T10:00:00+08:00'
        );
        """
    )
    conn.commit()
    conn.close()
    cfg = _config(db_path)
    command.stamp(cfg, "0001")
    command.upgrade(cfg, "head")
    engine = create_engine(f"sqlite:///{db_path}")
    names = set(inspect(engine).get_table_names())
    assert {"records", "members", "matches", "consents", "intro_drafts"} <= names
    with engine.connect() as connection:
        row = connection.execute(text("SELECT result FROM records WHERE id='legacy-1'")).scalar_one()
        version = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
    assert json.loads(row)["summary"] == "旧记录"
    assert version == "0002"
