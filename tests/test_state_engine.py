import sqlite3
import json
from database.setup_db import create_database
from src.ingestion_manager import IngestionManager
from src.state_engine import MatchStateEngine

def test_native_lineup_serving_check(tmp_path):
    db_file = str(tmp_path / "test.db")
    create_database(db_file)

    ingester = IngestionManager()
    ingester.db_path = db_file
    mock_data = {
        "match_info": {"match_code": "VB_TEST1", "date": "2026-10-15"},
        "teams": {"home_code": "H", "home_name": "Home", "away_code": "A", "away_name": "Away"},
        "sets": [{"set_number": 1, "home_score": 25, "away_score": 20, "duration_minutes": 25, "winning_team": "*"}],
        "players_home": [{"number": "18", "name": "H18"}, {"number": "15", "name": "H15"}],
        "players_visiting": [{"number": "9", "name": "A9"}],
        "events": [
            {
                "event_index": 1, "set_number": 1, "team_code": "*", "shirt_number": 18,
                "skill": "S", "skill_type": "M", "evaluation": "+", "extended_code": "*18SM+~~~58B",
                "is_valid": 1, "home_setter_pos": 2, "away_setter_pos": 1,
                "home_lineup": [18, 15, 1, 5, 7, 4], "away_lineup": [9, 8, 2, 1, 11, 13]
            }
        ]
    }
    res = ingester.ingest_dvw(mock_data)

    engine = MatchStateEngine(match_id=res["match_id"])
    engine.db_path = db_file
    status = engine.process_match()
    assert status["issues_found"] == 0

def test_libero_serving_rule(tmp_path):
    db_file = str(tmp_path / "test.db")
    create_database(db_file)

    # Inseriamo un'atleta con ruolo Libero (role_id 1 o special L)
    ingester = IngestionManager()
    ingester.db_path = db_file
    mock_data = {
        "match_info": {"match_code": "VB_TEST_LIBERO", "date": "2026-10-15"},
        "teams": {"home_code": "H", "home_name": "Home", "away_code": "A", "away_name": "Away"},
        "sets": [{"set_number": 1, "home_score": 25, "away_score": 20, "duration_minutes": 25, "winning_team": "*"}],
        "players_home": [{"number": "1", "name": "Libero Player", "role_code": "1"}],
        "players_visiting": [{"number": "9", "name": "A9"}],
        "events": [
            {
                "event_index": 1, "set_number": 1, "team_code": "*", "shirt_number": 1,
                "skill": "S", "skill_type": "M", "evaluation": "-", "extended_code": "*01SM-",
                "is_valid": 1, "home_setter_pos": 1, "away_setter_pos": 1,
                "home_lineup": [1, 2, 3, 4, 5, 6], "away_lineup": [9, 8, 2, 1, 11, 13]
            }
        ]
    }
    res = ingester.ingest_dvw(mock_data)

    engine = MatchStateEngine(match_id=res["match_id"])
    engine.db_path = db_file
    status = engine.process_match()
    assert status["issues_found"] >= 1

    conn = sqlite3.connect(db_file)
    cur = conn.cursor()
    cur.execute("SELECT error_summary FROM validation_logs WHERE match_id = ?", (res["match_id"],))
    errors = [r[0] for r in cur.fetchall()]
    conn.close()
    assert any("Libero" in err for err in errors)

def test_max_substitutions_rule(tmp_path):
    db_file = str(tmp_path / "test.db")
    create_database(db_file)

    ingester = IngestionManager()
    ingester.db_path = db_file
    # Generiamo 9 sostituzioni per la squadra di casa nel set 1.
    events = []
    idx = 1
    for i in range(1, 10):
        events.append({
            "event_index": idx, "set_number": 1, "team_code": "*", "shirt_number": None,
            "skill": None, "skill_type": None, "evaluation": None, "extended_code": f"*c0{i}:1{i}",
            "is_valid": 1, "home_lineup": [1, 2, 3, 4, 5, 6], "away_lineup": [9, 8, 7, 10, 11, 12]
        })
        idx += 1

    mock_data = {
        "match_info": {"match_code": "VB_TEST_SUBST", "date": "2026-10-15"},
        "teams": {"home_code": "H", "home_name": "Home", "away_code": "A", "away_name": "Away"},
        "sets": [{"set_number": 1, "home_score": 25, "away_score": 20, "duration_minutes": 25, "winning_team": "*"}],
        "players_home": [], "players_visiting": [],
        "events": events
    }
    res = ingester.ingest_dvw(mock_data)

    config_path = tmp_path / "config.json"
    config_path.write_text("{}", encoding="utf-8")
    engine = MatchStateEngine(match_id=res["match_id"], config_path=str(config_path))
    engine.db_path = db_file
    status = engine.process_match()
    assert status["issues_found"] >= 1

    conn = sqlite3.connect(db_file)
    cur = conn.cursor()
    cur.execute("SELECT error_summary FROM validation_logs WHERE match_id = ?", (res["match_id"],))
    errors = [r[0] for r in cur.fetchall() if "sostituzion" in r[0].lower()]
    conn.close()
    assert len(errors) == 1 and "8 sostituzioni" in errors[0] and "effettuate: 9" in errors[0]

    config_path.write_text(json.dumps({"validation": {"max_substitutions_per_set": 9}}), encoding="utf-8")
    engine = MatchStateEngine(match_id=res["match_id"], config_path=str(config_path))
    engine.db_path = db_file
    engine.process_match()
    with sqlite3.connect(db_file) as conn:
        assert conn.execute("SELECT error_note FROM events WHERE match_id = ? AND event_index = 9",
                            (res["match_id"],)).fetchone()[0] is None

def test_set_score_margin_rule(tmp_path):
    db_file = str(tmp_path / "test.db")
    create_database(db_file)

    ingester = IngestionManager()
    ingester.db_path = db_file
    mock_data = {
        "match_info": {"match_code": "VB_TEST_SET_MARGIN", "date": "2026-10-15"},
        "teams": {"home_code": "H", "home_name": "Home", "away_code": "A", "away_name": "Away"},
        # Set 1 con soli 24-23 (scarto < 2 e vincente < 25)
        "sets": [{"set_number": 1, "home_score": 24, "away_score": 23, "duration_minutes": 25, "winning_team": "*"}],
        "players_home": [{"number": str(number), "name": f"H{number}"} for number in range(1, 7)],
        "players_visiting": [{"number": str(number), "name": f"A{number}"} for number in range(7, 13)],
        # A played set needs a valid formation in order for the score rule to run.
        "events": [{
            "event_index": 1, "set_number": 1, "team_code": "*", "shirt_number": 1,
            "skill": "S", "skill_type": "M", "evaluation": "+", "extended_code": "*01SM+",
            "is_valid": 1, "home_setter_pos": 1, "away_setter_pos": 1,
            "home_lineup": [1, 2, 3, 4, 5, 6], "away_lineup": [7, 8, 9, 10, 11, 12]
        }]
    }
    res = ingester.ingest_dvw(mock_data)

    engine = MatchStateEngine(match_id=res["match_id"])
    engine.db_path = db_file
    status = engine.process_match()
    assert status["issues_found"] >= 1

    conn = sqlite3.connect(db_file)
    cur = conn.cursor()
    cur.execute("SELECT error_summary FROM validation_logs WHERE match_id = ?", (res["match_id"],))
    errors = [r[0] for r in cur.fetchall()]
    conn.close()
    assert any("Punteggio finale anomalo" in err for err in errors)

def test_correlated_attack_point_followed_by_block_net_touch(tmp_path):
    db_file = str(tmp_path / "test_corr.db")
    create_database(db_file)

    ingester = IngestionManager()
    ingester.db_path = db_file
    mock_data = {
        "match_info": {"match_code": "VB_TEST_CORR", "date": "2026-10-15"},
        "teams": {"home_code": "H", "home_name": "Home", "away_code": "A", "away_name": "Away"},
        "sets": [{"set_number": 1, "home_score": 25, "away_score": 20, "duration_minutes": 25, "winning_team": "*"}],
        "players_home": [{"number": "18", "name": "H18"}],
        "players_visiting": [{"number": "9", "name": "A9"}],
        "events": [
            # Battuta Home
            {"event_index": 1, "set_number": 1, "team_code": "*", "shirt_number": 18, "skill": "S", "skill_type": "M", "evaluation": "+", "extended_code": "*18SM+", "is_valid": 1, "home_setter_pos": 1, "away_setter_pos": 1, "home_lineup": [18, 1, 2, 3, 4, 5], "away_lineup": [9, 10, 11, 12, 13, 14]},
            # Attacco punto Home: A#
            {"event_index": 2, "set_number": 1, "team_code": "*", "shirt_number": 18, "skill": "A", "skill_type": "O", "evaluation": "#", "extended_code": "*18AO#", "is_valid": 1, "home_setter_pos": 1, "away_setter_pos": 1, "home_lineup": [18, 1, 2, 3, 4, 5], "away_lineup": [9, 10, 11, 12, 13, 14]},
            # Muro invasione Ospite: B/ correlato consentito
            {"event_index": 3, "set_number": 1, "team_code": "a", "shirt_number": 9, "skill": "B", "skill_type": "O", "evaluation": "/", "extended_code": "a09BO/", "is_valid": 1, "home_setter_pos": 1, "away_setter_pos": 1, "home_lineup": [18, 1, 2, 3, 4, 5], "away_lineup": [9, 10, 11, 12, 13, 14]},
            # Punteggio assegnato a Casa
            {"event_index": 4, "set_number": 1, "team_code": "*", "extended_code": "*p01:00", "is_valid": 1, "home_setter_pos": 1, "away_setter_pos": 1, "home_lineup": [18, 1, 2, 3, 4, 5], "away_lineup": [9, 10, 11, 12, 13, 14]},
        ]
    }
    res = ingester.ingest_dvw(mock_data)

    engine = MatchStateEngine(match_id=res["match_id"])
    engine.db_path = db_file
    status = engine.process_match()
    assert status["issues_found"] == 0
