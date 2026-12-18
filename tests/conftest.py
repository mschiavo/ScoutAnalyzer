"""Keep every test's SQLite state isolated from the tracked/deployment database."""
import pytest


@pytest.fixture(autouse=True)
def isolate_default_sqlite(tmp_path, monkeypatch):
    database_path = tmp_path / "scoutanalyzer-test.sqlite"
    monkeypatch.setenv("SCOUT_DB_PATH", str(database_path))
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("SCOUT_NAS_MODE", raising=False)
    # Do not inherit credentials loaded from a developer .env file. The isolated
    # database uses the documented legacy test credential expected by fixtures.
    monkeypatch.setenv("SCOUT_ADMIN_PASSWORD", "adminpassword")

    # Keep both the database and uploaded scout archives inside pytest's temporary dir.
    from database.setup_db import create_database
    from src.storage_manager import StorageManager
    original_init = StorageManager.__init__

    def init_with_temporary_default(self, *args, **kwargs):
        if not args and "base_dir" not in kwargs:
            kwargs["base_dir"] = str(tmp_path / "dvw-storage")
        original_init(self, *args, **kwargs)

    monkeypatch.setattr(StorageManager, "__init__", init_with_temporary_default)
    create_database(str(database_path))
    yield
