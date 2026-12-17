import sqlite3

from fastapi.testclient import TestClient

from database.setup_db import create_database
from src.api.auth import User, get_current_user
from src.api.zone_analysis import _metrics
from src.db import scout_filename_metadata
from web_app import app


def test_zone_analysis_from_confirmed_history(tmp_path, monkeypatch):
    db = tmp_path / 'zones.db'
    monkeypatch.setenv('SCOUT_DB_PATH', str(db))
    create_database(str(db))
    with sqlite3.connect(db) as c:
        c.execute("INSERT INTO teams(code,name) VALUES ('A','Alpha'),('B','Beta')")
        c.execute("""INSERT INTO calendar_fixtures(season,category_code,group_code,external_match_id,round_number,home_team_id,away_team_id,home_name,away_name,source_url)
            VALUES ('2026','C','G','one',1,1,2,'Alpha','Beta','test'),('2026','C','G','two',2,1,2,'Alpha','Beta','test')""")
        c.executemany("""INSERT INTO matches(match_code,home_team_id,away_team_id,fixture_id,scout_side,storage_path,file_hash)
            VALUES (?,?,?,?,?,?,?)""", [('one-home',1,2,1,'HOME','one-home.dvw','h1'),
                                       ('one-away',2,1,1,'AWAY','one-away.dvw','a1'),
                                       ('two-away',2,1,2,'AWAY','two-away.dvw','a2')])
        c.executemany("INSERT INTO match_sets(match_id,set_number,home_score,away_score) VALUES (?,1,25,20)", [(1,), (2,), (3,)])
        for mid, side in ((1,'*'),(2,'a'),(3,'a')):
            c.executemany("""INSERT INTO match_roster_players(match_id,team_side,shirt_number,player_code,first_name,last_name,role_code,is_libero)
                VALUES (?,?,?,?,?,?,?,0)""", [(mid,side,1,'setter','Ada','Setter','5'),
                                                (mid,side,2,'outside','Bea','Outside','2'),
                                                (mid,side,3,'middle','Cia','Middle','4'),
                                                (mid,side,4,'second','Dia','Second','5')])
        def action(mid, serve):
            c.execute("INSERT INTO actions(match_id,set_id,azione_index,serving_team) VALUES (?,?,1,?)", (mid,mid,serve))
            return c.execute('SELECT last_insert_rowid()').fetchone()[0]
        def event(mid, aid, idx, side, shirt, skill, ev=None, zone=None, lineup=(1,2,3,5,6,7)):
            columns = ','.join(f'{"home" if side == "*" else "away"}_pos{i}' for i in range(1,7))
            c.execute(f"""INSERT INTO events(match_id,set_id,action_id,event_index,team_code,shirt_number,skill,evaluation,start_zone,{columns})
                VALUES (?,?,?,?,?,?,?,?,?, ?,?,?,?,?,?)""", (mid,mid,aid,idx,side,shirt,skill,ev,zone,*lineup))
        home_action = action(1,'*')
        event(1,home_action,1,'*',2,'A','#',9)
        aid = action(2,'*')  # Selected team is away and receives.
        event(2,aid,1,'a',2,'R','+')
        event(2,aid,2,'a',1,'E','+')
        event(2,aid,3,'a',2,'A','#',8)
        event(2,aid,4,'*',2,'D','+')
        event(2,aid,5,'a',2,'A','=',9)  # Later attack cannot replace the first.
        aid2 = action(3,'a')
        event(3,aid2,1,'a',2,'A','#',7)
        event(3,aid2,2,'*',2,'D','+')
        event(3,aid2,3,'a',3,'A','/',5)
        event(3,aid2,4,'a',1,'A','#',1)
        event(3,aid2,5,'a',2,'A','+',None, (None,)*6)
        event(3,aid2,6,'a',2,'A','+',2, (2,3,5,4,6,7))  # Setter substitution, now P4.
        event(3,aid2,7,'a',2,'E','+',None, (1,2,3,5,6,7))
        event(3,aid2,8,'a',2,'A','#',4, (1,2,3,5,6,7))  # Attack after a non-setter's set.
    app.dependency_overrides[get_current_user] = lambda: User(id=1,username='admin',role='ADMIN')
    try:
        client = TestClient(app)
        games = client.get('/api/team-stats/1/games').json()
        assert client.get('/api/team-stats/1/zones/attacks').status_code == 409
        choices = [{'key':games[0]['key'],'match_id':2,'file_hash':'a1'},
                   {'key':games[1]['key'],'match_id':3,'file_hash':'a2'}]
        assert client.post('/api/team-stats/1/choices',json={'choices':choices}).status_code == 200
        data = client.get('/api/team-stats/1/zones/attacks').json()
        assert data['games'] == 2 and data['total']['attacks'] == 8
        assert len(data['events']) == data['total']['attacks']
        assert all(event['set_number'] == 1 for event in data['events'])
        assert all(isinstance(event['code'], str) for event in data['events'])
        assert data['setter_attribution_counts'] == {'setter': 1, 'direct': 1, 'other': 1, 'unknown': 5}
        assert len([event for event in data['events'] if event['setter_attribution'] == 'direct' and event['set_by_setter']]) == 1
        assert len([event for event in data['events'] if event['setter_attribution'] == 'setter' and event['set_by_setter']]) == 1
        assert len([event for event in data['events'] if event['category'] == '3']) == data['total']['cells']['3']['count']
        assert len(data['undetermined_events']) == data['undetermined']
        assert data['total']['cells']['8']['count'] == 1
        assert data['total']['cells']['9']['count'] == 1
        assert data['total']['cells']['7']['count'] == 1
        assert data['total']['cells']['3']['count'] == 1
        assert data['total']['cells']['sets']['count'] == 1
        assert data['total']['cells']['unknown']['count'] == 1
        assert data['total']['cells']['2']['count'] == 1
        assert data['total']['cells']['4']['count'] == 1
        assert data['undetermined'] == 1
        assert client.get('/api/team-stats/1/zones/attacks?phase=change&setter_sets=true').json()['total']['attacks'] == 1
        assert client.get('/api/team-stats/1/zones/attacks?phase=break').json()['total']['attacks'] == 6
        assert client.get('/api/team-stats/1/zones/attacks?setter=setter').json()['total']['attacks'] == 6
        assert client.get('/api/team-stats/1/zones/attacks?setter=second').json()['total']['attacks'] == 1
        setter_only = client.get('/api/team-stats/1/zones/attacks?setter_sets=true').json()
        assert setter_only['total']['attacks'] == 2
        assert {event['setter_attribution'] for event in setter_only['events']} == {'setter', 'direct'}
        assert setter_only['setter_attribution_counts'] == data['setter_attribution_counts']
        assert client.get('/api/team-stats/1/zones/attacks?rotations=true').json()['rotations']['1']['attacks'] == 6
        assert client.get('/api/team-stats/1/zones/attacks?rotations=true').json()['rotations']['4']['attacks'] == 1
        assert client.get('/api/team-stats/1/zones/attacks',params={'games':games[0]['key']}).json()['total']['attacks'] == 2
        assert client.get('/api/team-stats/1/zones/attacks?games=invalid').status_code == 422
        home_choices = [{'key':games[0]['key'],'match_id':1,'file_hash':'h1'},
                        {'key':games[1]['key'],'ignore':True}]
        assert client.post('/api/team-stats/1/choices',json={'choices':home_choices}).status_code == 200
        home = client.get('/api/team-stats/1/zones/attacks').json()
        assert home['games'] == 1 and home['total']['cells']['9']['count'] == 1
        app.dependency_overrides[get_current_user] = lambda: User(id=2,username='scout',role='SCOUT',team_ids=[])
        assert client.get('/api/team-stats/1/zones/attacks').status_code == 403
    finally:
        app.dependency_overrides.clear()


def test_zone_ties_and_zero_denominators():
    blank = _metrics([])
    assert blank['cells']['1']['point'] is None
    events = [{'category':key,'evaluation':'#'} for key in ('7','8','sets')]
    tied = _metrics(events)
    assert all(tied['cells'][key]['highlight'] is None for key in ('7','8','sets'))
    events.append({'category':'7','evaluation':'='})
    ranked = _metrics(events)
    assert ranked['cells']['7']['highlight'] == 'max'
    assert ranked['cells']['8']['highlight'] == ranked['cells']['sets']['highlight'] == 'min'


def test_scout_reference_requires_the_complete_standard_suffix():
    assert scout_filename_metadata('&04_ROT-VOL_Vicenza_b1fb_26_s.dvw') == (4, 'Vicenza_b1fb_26_s')
    assert scout_filename_metadata('duplicate-import-17', 'dvw/04/&04_ROT-VOL_Vicenza_b1fb_26_s__17.dvw') == (4, 'Vicenza_b1fb_26_s')
    assert scout_filename_metadata('&04_ROT-VOL_uploaded_by_marco.dvw') == (None, None)
