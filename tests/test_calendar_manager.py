import json
import sqlite3

from src import calendar_manager


class _FakeResponse:
    def __init__(self, payload: dict):
        self._raw = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


def _seed_teams(db_path):
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "INSERT INTO teams (code, name) VALUES (?, ?), (?, ?)",
        ("VIC26", "Volley Vicenza", "CRT26", "Cortina Volley"),
    )
    conn.commit()
    conn.close()


def test_sync_official_calendars_inserts_and_upserts_fixtures(isolated_test_env, monkeypatch):
    _seed_teams(isolated_test_env)

    feeds = [
        {
            "season": "2026-2027",
            "category": "B1F",
            "group": "B",
            "url": "https://example.test/b1f.json",
        },
    ]
    monkeypatch.setattr(calendar_manager, "CALENDAR_FEEDS", feeds)

    payload_v1 = {
        "data": {
            "matches": [
                {
                    "id": "M001",
                    "giornata": 1,
                    "date": "18/10/2026",
                    "team1": {"id": "10704", "name": "Volley Vicenza"},
                    "team2": {"id": "99999", "name": "Ospite Sconosciuta"},
                },
                {
                    "ng": "M002",
                    "giornata": 2,
                    "date": "25/10/2026",
                    "team1": {"id": "", "name": "Cortina Volley"},
                    "team2": {"id": "10704", "name": "Vicenza"},
                },
            ]
        }
    }

    requested_urls = []

    def fake_urlopen(request, timeout=30):
        requested_urls.append(request.full_url)
        return _FakeResponse(payload_v1)

    monkeypatch.setattr(calendar_manager, "urlopen", fake_urlopen)

    summary = calendar_manager.sync_official_calendars(str(isolated_test_env))
    assert requested_urls == ["https://example.test/b1f.json"]
    assert len(summary) == 1
    assert summary[0]["fixtures"] == 2
    assert summary[0]["unmapped_teams"] == ["Ospite Sconosciuta"]

    conn = sqlite3.connect(str(isolated_test_env))
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT * FROM calendar_fixtures ORDER BY external_match_id"
    ).fetchall()
    teams = {
        row["code"]: row["id"]
        for row in conn.execute("SELECT id, code FROM teams").fetchall()
    }
    conn.close()

    assert len(rows) == 2
    assert rows[0]["external_match_id"] == "M001"
    assert rows[0]["round_number"] == 1
    assert rows[0]["scheduled_date"] == "2026-10-18"
    assert rows[0]["home_team_id"] == teams["VIC26"]
    assert rows[0]["away_team_id"] is None
    assert rows[0]["home_external_id"] == "10704"
    assert rows[0]["away_external_id"] == "99999"

    assert rows[1]["external_match_id"] == "M002"
    assert rows[1]["home_team_id"] == teams["CRT26"]
    assert rows[1]["away_team_id"] == teams["VIC26"]
    assert rows[1]["scheduled_date"] == "2026-10-25"

    # Re-syncing with updated date/round updates in place instead of duplicating.
    payload_v2 = {
        "data": {
            "matches": [
                {
                    "id": "M001",
                    "giornata": 3,
                    "date": "01/11/2026",
                    "team1": {"id": "10704", "name": "Volley Vicenza"},
                    "team2": {"id": "99999", "name": "Ospite Sconosciuta"},
                },
            ]
        }
    }
    monkeypatch.setattr(
        calendar_manager,
        "urlopen",
        lambda request, timeout=30: _FakeResponse(payload_v2),
    )

    summary_v2 = calendar_manager.sync_official_calendars(str(isolated_test_env))
    assert summary_v2[0]["fixtures"] == 1

    conn = sqlite3.connect(str(isolated_test_env))
    conn.row_factory = sqlite3.Row
    updated = conn.execute(
        "SELECT round_number, scheduled_date FROM calendar_fixtures WHERE external_match_id = 'M001'"
    ).fetchone()
    total = conn.execute("SELECT COUNT(*) FROM calendar_fixtures").fetchone()[0]
    conn.close()

    assert total == 2
    assert updated["round_number"] == 3
    assert updated["scheduled_date"] == "2026-11-01"
