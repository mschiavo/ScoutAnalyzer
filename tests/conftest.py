import pytest

from database.setup_db import create_database


@pytest.fixture(autouse=True)
def isolated_test_env(tmp_path_factory, monkeypatch):
    """Isolate every test from the repository database and local storage."""
    db_dir = tmp_path_factory.mktemp("db")
    storage_dir = tmp_path_factory.mktemp("storage")
    db_path = db_dir / "test.db"

    monkeypatch.setenv("SCOUT_DB_PATH", str(db_path))
    monkeypatch.setenv("STORAGE_DIR", str(storage_dir))
    monkeypatch.setenv("STORAGE_BACKEND", "local")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("SCOUT_NAS_MODE", raising=False)
    monkeypatch.delenv("SCOUT_ADMIN_PASSWORD", raising=False)

    create_database(str(db_path))
    return db_path
