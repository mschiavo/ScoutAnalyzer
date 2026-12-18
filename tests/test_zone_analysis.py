import sqlite3

from fastapi.testclient import TestClient

from database.setup_db import create_database
from src.api.auth import User, get_current_user
from src.api.zone_analysis import _attack_category, _metrics, _rally_groups, _rally_winner, _rotation_observation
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
        def event(mid, aid, idx, side, shirt, skill, ev=None, zone=None, lineup=(1,2,3,5,6,7), marker=None, combo=None):
            columns = ','.join(f'{"home" if side == "*" else "away"}_pos{i}' for i in range(1,7))
            marker_column = 'home_setter_pos' if side == '*' else 'away_setter_pos'
            c.execute(f"""INSERT INTO events(match_id,set_id,action_id,event_index,team_code,shirt_number,skill,evaluation,start_zone,combo_code,{marker_column},{columns})
                VALUES (?,?,?,?,?,?,?,?,?,?,?, ?,?,?,?,?,?)""", (mid,mid,aid,idx,side,shirt,skill,ev,zone,combo,marker,*lineup))
        home_action = action(1,'*')
        event(1,home_action,1,'*',2,'A','#',9)
        aid = action(2,'*')  # Selected team is away and receives.
        event(2,aid,1,'a',2,'R','+')
        event(2,aid,2,'a',1,'E','+')
        event(2,aid,3,'a',2,'A','#',8)
        event(2,aid,4,'*',2,'D','+')
        event(2,aid,5,'a',2,'A','=',9,(4,2,3,5,6,7))  # New setter identity at the same rotation, still the second attack.
        aid2 = action(3,'a')
        event(3,aid2,1,'a',2,'A','#',7)
        event(3,aid2,2,'*',2,'D','+')
        event(3,aid2,3,'a',3,'A','/',5,combo='PR')
        event(3,aid2,4,'a',1,'A','#',1)
        event(3,aid2,5,'a',2,'A','+',None, (None,)*6)
        event(3,aid2,6,'a',2,'A','+',2, (4,2,3,5,6,7))  # Setter substitution at the same rotation position.
        event(3,aid2,7,'a',2,'E','+',None, (1,2,3,5,6,7))
        event(3,aid2,8,'a',2,'A','#',4, (1,2,3,5,6,7))  # Attack after a non-setter's set.
        aid3 = action(2,'a')  # Selected team serves; a later R in the rally is not Cambio palla.
        event(2,aid3,9,'a',1,'S','+',None)
        event(2,aid3,10,'*',2,'A','-',None)
        event(2,aid3,11,'a',2,'R','+',None)
        event(2,aid3,12,'a',1,'E','+',None)
        event(2,aid3,13,'a',2,'A','#',3)
        aid4 = action(3,'a')
        event(3,aid4,9,'a',2,'A','#',None,(None,)*6)  # A missing row inherits the reliable set rotation.
        event(3,aid4,10,'a',4,'A','#',2,(4,1,2,3,5,6),marker=1,combo='P2')  # P2 overrides setter and physical zone.
        c.execute("UPDATE events SET action_id=NULL WHERE match_id=2 AND event_index BETWEEN 1 AND 5")
    app.dependency_overrides[get_current_user] = lambda: User(id=1,username='admin',role='ADMIN')
    try:
        client = TestClient(app)
        games = client.get('/api/team-stats/1/games').json()
        assert client.get('/api/team-stats/1/zones/attacks').status_code == 409
        choices = [{'key':games[0]['key'],'match_id':2,'file_hash':'a1'},
                   {'key':games[1]['key'],'match_id':3,'file_hash':'a2'}]
        assert client.post('/api/team-stats/1/choices',json={'choices':choices}).status_code == 200
        data = client.get('/api/team-stats/1/zones/attacks').json()
        assert data['games'] == 2 and data['total']['attacks'] == 11
        assert len(data['events']) == data['total']['attacks']
        assert all(event['set_number'] == 1 for event in data['events'])
        assert all(isinstance(event['code'], str) for event in data['events'])
        assert data['setter_attribution_counts'] == {'setter': 2, 'direct': 2, 'other': 1, 'unknown': 6}
        assert len([event for event in data['events'] if event['setter_attribution'] == 'direct' and event['set_by_setter']]) == 2
        assert len([event for event in data['events'] if event['setter_attribution'] == 'setter' and event['set_by_setter']]) == 2
        assert len([event for event in data['events'] if event['category'] == '3']) == data['total']['cells']['3']['count']
        assert len(data['undetermined_events']) == data['undetermined']
        assert data['total']['cells']['8']['count'] == 1
        assert data['total']['cells']['9']['count'] == 1
        assert data['total']['cells']['7']['count'] == 1
        assert data['total']['cells']['3']['count'] == 1
        assert data['total']['cells']['sets']['count'] == 1
        assert data['total']['cells']['rigore']['count'] == 1
        assert data['total']['cells']['other']['count'] == 1
        assert data['total']['cells']['unknown']['count'] == 2
        assert data['total']['cells']['2']['count'] == 1
        assert data['total']['cells']['4']['count'] == 1
        assert data['undetermined'] == 0
        p2 = next(event for event in data['events'] if event['match_id'] == 3 and event['event_index'] == 10)
        assert p2['category'] == 'other' and p2['combo_code'] == 'P2'
        pr = next(event for event in data['events'] if event['match_id'] == 3 and event['event_index'] == 3)
        assert pr['category'] == 'rigore' and pr['combo_code'] == 'PR'
        for key in ('rigore', 'other'):
            assert sum(event['category'] == key for event in data['events']) == data['total']['cells'][key]['count']
        inherited = next(event for event in data['events'] if event['match_id'] == 3 and event['event_index'] == 9)
        assert inherited['rotation'] == 1 and inherited['rotation_source'] == 'formazione'
        change = client.get('/api/team-stats/1/zones/attacks?phase=change&rotations=true').json()
        counterattack = client.get('/api/team-stats/1/zones/attacks?phase=counterattack&rotations=true').json()
        rotated_total = client.get('/api/team-stats/1/zones/attacks?rotations=true').json()
        assert change['total']['attacks'] == 1 and counterattack['total']['attacks'] == 10
        assert rotated_total['total']['attacks'] == change['total']['attacks'] + counterattack['total']['attacks']
        for rotation in map(str, range(1, 7)):
            assert rotated_total['rotations'][rotation]['attacks'] == change['rotations'][rotation]['attacks'] + counterattack['rotations'][rotation]['attacks']
        assert client.get('/api/team-stats/1/zones/attacks?phase=change&setter_sets=true').json()['total']['attacks'] == 1
        assert client.get('/api/team-stats/1/zones/attacks?phase=break').status_code == 422
        assert client.get('/api/team-stats/1/zones/attacks?setter=setter').json()['total']['attacks'] == 8
        assert client.get('/api/team-stats/1/zones/attacks?setter=second').json()['total']['attacks'] == 3
        assert client.get('/api/team-stats/1/zones/attacks?setter=second&phase=change').json()['total']['attacks'] == 0
        assert client.get('/api/team-stats/1/zones/attacks?setter=second&phase=counterattack').json()['total']['attacks'] == 3
        assert 'sostituita' in client.get('/api/team-stats/1/zones/attacks?phase=break').json()['detail']
        setter_only = client.get('/api/team-stats/1/zones/attacks?setter_sets=true').json()
        assert setter_only['total']['attacks'] == 4
        assert {event['setter_attribution'] for event in setter_only['events']} == {'setter', 'direct'}
        assert setter_only['setter_attribution_counts'] == data['setter_attribution_counts']
        assert rotated_total['rotations']['1']['attacks'] == 11
        assert rotated_total['rotations']['4']['attacks'] == 0
        assert client.get('/api/team-stats/1/zones/attacks',params={'games':games[0]['key']}).json()['total']['attacks'] == 3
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


def test_attack_combination_overrides_role_and_zone_exactly():
    assert _attack_category('P2', 'P', 4) == 'other'
    assert _attack_category('P2', 'C', 8) == 'other'
    assert _attack_category('PR', 'P', 4) == 'rigore'
    assert _attack_category('PR', 'C', None) == 'rigore'
    assert _attack_category('PL', 'P', 4) == 'sets'
    assert _attack_category('V3', 'C', 8) == '3'
    assert _attack_category('P2X', 'P', 4) == 'sets'
    assert _attack_category('p2', 'C', 8) == '3'


def test_rigore_and_palleggi_are_compared_but_altro_and_unknown_are_not():
    events = ([{'category':'1','evaluation':'#'}] * 2 +
              [{'category':'rigore','evaluation':'#'}, {'category':'sets','evaluation':'#'}] +
              [{'category':'other','evaluation':'#'}] +
              [{'category':'unknown','evaluation':'#'}] * 2)
    metrics = _metrics(events)
    assert metrics['attacks'] == 7
    assert metrics['cells']['other']['distribution'] == 14.3
    assert metrics['cells']['unknown']['count'] == 2
    assert metrics['cells']['1']['highlight'] == 'max'
    assert metrics['cells']['rigore']['highlight'] == metrics['cells']['sets']['highlight'] == 'min'
    assert metrics['cells']['other']['highlight'] is None
    assert metrics['cells']['unknown']['highlight'] is None


def test_native_rotation_marker_resolves_rotation_without_lineup():
    event = {'home_setter_pos': 4, **{f'home_pos{i}': None for i in range(1, 7)}}
    position, lineup, conflict, source = _rotation_observation(event, 'home', {}, {'home': None, 'away': None})
    assert (position, lineup, conflict, source) == (4, None, False, 'marcatore DVW')


def test_setter_player_marker_is_not_a_rotation_position():
    lineup = [5, 7, 4, 18, 15, 1]
    event = {'home_setter_pos': 1, 'extended_code': '*P15>LUp',
             **{f'home_pos{i}': shirt for i, shirt in enumerate(lineup, 1)}}
    position, resolved_lineup, conflict, source = _rotation_observation(
        event, 'home', {15: {'role': 'P'}}, {'home': None, 'away': None})
    assert (position, resolved_lineup, conflict, source) == (5, lineup, False, 'formazione')


def test_unassigned_dvw_rally_keeps_set_events_and_service_context():
    rally = [
        {'id': 1, 'set_id': 1, 'event_index': 1, 'action_id': None, 'team_code': '*', 'skill': 'S', 'extended_code': '*07SM+'},
        {'id': 2, 'set_id': 1, 'event_index': 2, 'action_id': None, 'team_code': 'a', 'skill': 'R', 'extended_code': 'a02RM+'},
        {'id': 3, 'set_id': 1, 'event_index': 3, 'action_id': None, 'team_code': 'a', 'skill': 'E', 'extended_code': 'a01E+'},
        {'id': 4, 'set_id': 1, 'event_index': 4, 'action_id': None, 'team_code': 'a', 'skill': 'A', 'extended_code': 'a02A#'},
        {'id': 5, 'set_id': 1, 'event_index': 5, 'action_id': None, 'team_code': 'a', 'skill': None, 'extended_code': 'ap00:01'},
    ]
    groups = list(_rally_groups(rally))
    assert len(groups) == 1 and [event['skill'] for event in groups[0]] == ['S', 'R', 'E', 'A', None]
    assert _rally_winner(groups[0]) == 'a'


def test_scout_reference_requires_the_complete_standard_suffix():
    assert scout_filename_metadata('&04_ROT-VOL_Vicenza_b1fb_26_s.dvw') == (4, 'Vicenza_b1fb_26_s')
    assert scout_filename_metadata('duplicate-import-17', 'dvw/04/&04_ROT-VOL_Vicenza_b1fb_26_s__17.dvw') == (4, 'Vicenza_b1fb_26_s')
    assert scout_filename_metadata('&04_ROT-VOL_uploaded_by_marco.dvw') == (None, None)
