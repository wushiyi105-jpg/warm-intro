import os
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

os.environ.setdefault("WARM_INTRO_DB", str(Path(tempfile.mkdtemp()) / "test.db"))

from warm_intro.adapters import db  # noqa: E402
from warm_intro.iface import web  # noqa: E402
from warm_intro.iface.settings_store import SettingsStore  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_seed_database(tmp_path, monkeypatch):
    db.init_db()
    db.reset_database()
    monkeypatch.setattr(web, "settings_store", SettingsStore(tmp_path / "settings.json"))
    yield


@pytest.fixture
def client():
    return TestClient(web.app)
