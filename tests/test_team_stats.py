import sqlite3

from fastapi.testclient import TestClient

from database.setup_db import create_database
from src.api.auth import User, get_current_user
from src.api.team_stats import router
from web_app import app


def test_choices_and_statistics(tmp_path, monkeypatch):
    db = tmp_path / 'team_stats_test.db'
    monkeypatch.setenv('SCOUT_DB_PATH', str(db))
    create_database(str(db))
    with sqlite3.connect(db) as c:
        c.execute("INSERT INTO teams(code,name) VALUES ('A','Alpha'),('B','Beta')")
        c.execute("""INSERT INTO calendar_fixtures(season,category_code,group_code,external_match_id,round_number,home_team_id,away_team_id,home_name,away_name,source_url)
            VALUES ('2026','C','G','one',1,1,2,'Alpha','Beta','test'),('2026','C','G','two',2,1,2,'Alpha','Beta','test')""")
        c.execute("""INSERT INTO matches(match_code,home_team_id,away_team_id,fixture_id,scout_side,storage_path,file_hash)
            VALUES ('h',1,2,1,'HOME','h.dvw','hash-h'),('a',2,1,1,'AWAY','a.dvw','hash-a'),('two',1,2,2,'HOME','two.dvw','hash-two')""")
        c.execute("INSERT INTO match_sets(match_id,set_number,home_score,away_score) VALUES (2,1,25,20)")
        c.executemany("""INSERT INTO match_roster_players(match_id,team_side,shirt_number,player_code,first_name,last_name,role_code,is_libero)
            VALUES (2,'a',?,?,?,?,?,?)""", [(1,'P','Paola','Uno','5',0),(2,'S','Sara','Due','2',0),(3,'L','Lia','Tre','1',1),(9,'C','Zero','Quattro','4',0)])
        def event(idx, shirt, skill, evaluation, lineup):
            c.execute("""INSERT INTO events(match_id,set_id,event_index,team_code,shirt_number,skill,evaluation,
                away_pos1,away_pos2,away_pos3,away_pos4,away_pos5,away_pos6)
                VALUES (2,1,?,'a',?,?,?,?,?,?,?, ?,?)""", (idx, shirt, skill, evaluation, *lineup))
        event(1,1,'S','#',[1,4,5,6,7,8])
        event(2,2,'A','+',[1,2,5,6,7,8])
        event(3,3,'R','-',[1,2,5,6,7,8])
        c.execute("INSERT INTO rotations(match_id,set_id,away_libero) VALUES (2,1,3)")
    app.dependency_overrides[get_current_user] = lambda: User(id=1,username='admin',role='ADMIN')
    try:
        client = TestClient(app)
        games = client.get('/api/team-stats/1/games').json()
        assert len(games) == 2
        assert {o['id'] for o in games[0]['observations']} == {1,2}
        assert client.post('/api/team-stats/1/choices', json={'choices':[{'key':games[0]['key'],'match_id':2}]}).status_code == 422
        choices = [{'key':games[0]['key'],'match_id':2,'file_hash':'hash-a'}, {'key':games[1]['key'],'ignore':True}]
        response = client.post('/api/team-stats/1/choices', json={'choices':choices})
        assert response.status_code == 200, response.text
        table = response.json()
        assert (table['included'],table['ignored'],table['total_sets']) == (1,1,1)
        p,l,s,z = table['players']
        assert (p['role'],p['starter'],p['games']) == ('P',1,1)
        assert (l['role'],l['starter'],l['substitute']) == ('L',1,0)
        assert (s['role'],s['substitute'],s['games']) == ('S',1,1)
        assert z['games'] == 0
        assert s['skills']['A']['counts']['+'] == 1
        assert client.get('/api/team-stats/1/games').json()[0]['choice'] == 2
        assert client.get('/api/team-stats/1/games').json()[1]['choice'] == 'ignore'
        with sqlite3.connect(db) as c:
            c.execute("UPDATE matches SET file_hash='changed' WHERE id=2")
        assert client.get('/api/team-stats/1/games').json()[0]['needs_decision'] is True
        assert client.get('/api/team-stats/1/table').status_code == 409
        assert client.post('/api/team-stats/1/choices', json={'choices':choices}).status_code == 409
        with sqlite3.connect(db) as c:
            c.execute("""INSERT INTO calendar_fixtures(season,category_code,group_code,external_match_id,round_number,home_team_id,away_team_id,home_name,away_name,source_url)
                VALUES ('2026','C','G','three',3,1,2,'Alpha','Beta','test')""")
            c.execute("INSERT INTO matches(match_code,home_team_id,away_team_id,fixture_id,scout_side,storage_path,file_hash) VALUES ('three',1,2,3,'HOME','three.dvw','hash-three')")
        assert sum(g['needs_decision'] for g in client.get('/api/team-stats/1/games').json()) == 2
        all_ignored = [{'key':g['key'],'ignore':True} for g in client.get('/api/team-stats/1/games').json()]
        assert client.post('/api/team-stats/1/choices', json={'choices':all_ignored}).json()['included'] == 0
        app.dependency_overrides[get_current_user] = lambda: User(id=2,username='scout',role='SCOUT',team_ids=[])
        assert client.get('/api/team-stats/1/games').status_code == 403
    finally:
        app.dependency_overrides.clear()


def test_formation_validation_identifies_set():
    from src.ingestion_manager import IngestionManager
    import pytest
    with pytest.raises(ValueError, match='Set 2'):
        IngestionManager.validate_formations({'sets':[{'set_number':2,'home_score':25,'away_score':20}], 'events':[]})


def test_nas_schema_migration_preserves_existing_teams(tmp_path):
    db = tmp_path / 'nas_test.db'
    create_database(str(db))
    with sqlite3.connect(db) as c:
        c.execute("INSERT INTO teams(code,name) VALUES ('TEST','Test')")
        c.execute('DROP TABLE team_stat_selections')
    create_database(str(db))
    with sqlite3.connect(db) as c:
        assert c.execute("SELECT name FROM teams WHERE code='TEST'").fetchone()[0] == 'Test'
        assert c.execute("SELECT name FROM sqlite_master WHERE name='team_stat_selections'").fetchone()
        assert c.execute('PRAGMA foreign_key_check').fetchall() == []
