"""Shared DVW choices and on-demand team statistics."""
import sqlite3
from collections import Counter, defaultdict
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from src.api.auth import User, get_current_user
from src.db import get_db_connection, scout_filename_metadata

router = APIRouter(prefix="/api/team-stats", tags=["Team statistics"])


def _access(team_id, user):
    if user.role != "ADMIN" and team_id not in user.team_ids:
        raise HTTPException(403, "Squadra non autorizzata")


def _games(cursor, team_id):
    cursor.execute("""SELECT m.id, m.fixture_id, m.home_team_id, m.away_team_id,
        m.giornata, m.audit_scope, m.scheduled_date, m.file_hash, m.storage_path,
        m.scout_side, m.scout_author, COALESCE(m.source_match_code,m.match_code) match_code,
        h.name home_name, a.name away_name
        FROM matches m JOIN teams h ON h.id=m.home_team_id
        JOIN teams a ON a.id=m.away_team_id
        WHERE (m.home_team_id=? OR m.away_team_id=?) AND m.storage_path IS NOT NULL
        ORDER BY m.id""", (team_id, team_id))
    games = {}
    for raw in cursor.fetchall():
        m = dict(raw)
        if m['fixture_id'] is not None:
            key = f"fixture:{m['fixture_id']}"
            cursor.execute("SELECT home_name,away_name,scheduled_date,round_number FROM calendar_fixtures WHERE id=?", (m['fixture_id'],))
            fixture = cursor.fetchone()
            if fixture:
                home, away, date, round_no = fixture
            else:
                home, away, date, round_no = m['home_name'], m['away_name'], m['scheduled_date'], m['giornata']
        else:
            pair = sorted((m['home_team_id'], m['away_team_id']))
            round_no = m['giornata'] or scout_filename_metadata(m['match_code'], m['storage_path'])[0]
            # Without a round/date a pairing is ambiguous: keep each observation separate.
            discriminator = round_no or m['scheduled_date'] or f"single:{m['id']}"
            key = f"import:{pair[0]}:{pair[1]}:{m['audit_scope'] or ''}:{discriminator}"
            home, away, date = m['home_name'], m['away_name'], m['scheduled_date']
        game = games.setdefault(key, dict(key=key, home=home, away=away, date=date,
                                          round=round_no, observations=[]))
        filename = (m['match_code'] if str(m['match_code']).lower().endswith('.dvw') else f"{m['match_code']}.dvw") if m['match_code'] else str(m['storage_path']).replace('\\', '/').rsplit('/', 1)[-1]
        _, author = scout_filename_metadata(m['match_code'], m['storage_path'])
        game['observations'].append(dict(id=m['id'], filename=filename,
            side=m['scout_side'] or ('HOME' if m['home_team_id'] == team_id else 'AWAY'),
            author=author or '—', hash=m['file_hash']))
    cursor.execute("SELECT * FROM team_stat_selections WHERE team_id=?", (team_id,))
    saved = {r['game_key']: dict(r) for r in cursor.fetchall()}
    for game in games.values():
        selection = saved.get(game['key'])
        valid = selection and (selection['ignored'] or any(
            o['id'] == selection['match_id'] and o['hash'] and o['hash'] == selection['file_hash']
            for o in game['observations']))
        game['choice'] = ('ignore' if selection['ignored'] else selection['match_id']) if valid else None
        game['needs_decision'] = not bool(valid)
        game['ambiguous'] = len({o['side'] for o in game['observations']}) < len(game['observations']) and game['key'].startswith('import:')
    return list(games.values())


@router.get('/teams')
def teams(user: User = Depends(get_current_user)):
    conn = get_db_connection(); c = conn.cursor()
    if user.role == 'ADMIN':
        c.execute('SELECT id,name FROM teams ORDER BY name')
    elif user.team_ids:
        c.execute(f"SELECT id,name FROM teams WHERE id IN ({','.join('?' for _ in user.team_ids)}) ORDER BY name", user.team_ids)
    else:
        conn.close(); return []
    rows = [dict(r) for r in c.fetchall()]; conn.close(); return rows


@router.get('/{team_id}/games')
def games(team_id: int, user: User = Depends(get_current_user)):
    _access(team_id, user)
    conn = get_db_connection()
    try: return _games(conn.cursor(), team_id)
    finally: conn.close()


class Choice(BaseModel):
    key: str
    match_id: int | None = None
    ignore: bool = False
    file_hash: str | None = None


class Selection(BaseModel):
    choices: list[Choice]


@router.post('/{team_id}/choices')
def save_choices(team_id: int, payload: Selection, user: User = Depends(get_current_user)):
    _access(team_id, user)
    conn = get_db_connection(); c = conn.cursor()
    try:
        if isinstance(conn, sqlite3.Connection):
            c.execute('BEGIN IMMEDIATE')
        game_rows = _games(c, team_id)
        by_key = {g['key']: g for g in game_rows}
        choices = {v.key: v for v in payload.choices}
        if len(choices) != len(payload.choices) or set(choices) != set(by_key):
            raise HTTPException(422, 'Occorre decidere ogni gara disponibile una sola volta')
        for key, choice in choices.items():
            game = by_key[key]
            if choice.ignore == (choice.match_id is not None):
                raise HTTPException(422, f'Scelta non valida per {key}')
            selected = next((o for o in game['observations'] if o['id'] == choice.match_id), None)
            if not choice.ignore and (not selected or not selected['hash']):
                raise HTTPException(422, f'DVW mancante o privo di hash per {key}')
            if selected and choice.file_hash != selected['hash']:
                raise HTTPException(409, f'Il DVW di {key} è cambiato: riapri la selezione')
            c.execute("""INSERT INTO team_stat_selections
                (team_id,game_key,ignored,match_id,file_hash,filename,scout_author,confirmed_by)
                VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(team_id,game_key) DO UPDATE SET
                ignored=excluded.ignored,match_id=excluded.match_id,file_hash=excluded.file_hash,
                filename=excluded.filename,scout_author=excluded.scout_author,
                confirmed_at=CURRENT_TIMESTAMP,confirmed_by=excluded.confirmed_by""",
                (team_id, key, int(choice.ignore), choice.match_id,
                 selected['hash'] if selected else None, selected['filename'] if selected else None,
                 selected['author'] if selected else None, user.id))
        conn.commit()
        return calculate(team_id, user)
    except Exception:
        conn.rollback(); raise
    finally: conn.close()


def _percent(n, d):
    return round(100 * n / d, 1) if d else 0


@router.get('/{team_id}/table')
def calculate(team_id: int, user: User = Depends(get_current_user)):
    _access(team_id, user)
    conn = get_db_connection(); c = conn.cursor()
    try:
        games = _games(c, team_id)
        if any(g['needs_decision'] for g in games):
            raise HTTPException(409, 'La selezione delle gare non è completa')
        included = [(g, next(o for o in g['observations'] if o['id'] == g['choice']))
                    for g in games if g['choice'] != 'ignore']
        rows = {}
        total_sets = 0
        for game, observation in included:
            mid = observation['id']
            c.execute('SELECT home_team_id FROM matches WHERE id=?', (mid,))
            side = 'home' if c.fetchone()[0] == team_id else 'away'
            code = '*' if side == 'home' else 'a'
            c.execute('SELECT set_number,id FROM match_sets WHERE match_id=? AND home_score IS NOT NULL AND away_score IS NOT NULL', (mid,))
            sets = {r['id']: r['set_number'] for r in c.fetchall()}
            total_sets += len(sets)
            c.execute("""SELECT shirt_number,player_code,first_name,last_name,role_code,is_libero
                FROM match_roster_players WHERE match_id=? AND team_side=?""", (mid, code))
            roster = {}
            for r in c.fetchall():
                r = dict(r); role = 'L' if r['is_libero'] else r['role_code']
                role = {'1':'L','2':'S','3':'O','4':'C','5':'P'}.get(str(role), role)
                ident = r['player_code'] or f"{r['last_name']}:{r['first_name']}"
                player = rows.setdefault(ident, dict(name=f"{r['last_name']} {r['first_name']}".strip(), role=role or '',
                    games=0, starter=0, substitute=0, skills={s: Counter() for s in 'RSAB'}))
                roster[r['shirt_number']] = (ident, player)
            c.execute("""SELECT * FROM events WHERE match_id=? ORDER BY set_id,event_index""", (mid,))
            by_set = defaultdict(list)
            for e in c.fetchall():
                if e['set_id'] in sets: by_set[e['set_id']].append(e)
            seen_game = set()
            for sid, events in by_set.items():
                first = next((e for e in events if all(e[f'{side}_pos{i}'] is not None for i in range(1,7))), None)
                starters = {first[f'{side}_pos{i}'] for i in range(1,7)} if first else set()
                present = set(starters)
                for e in events:
                    present.update(e[f'{side}_pos{i}'] for i in range(1,7) if e[f'{side}_pos{i}'] is not None)
                    if e['team_code'] == code and e['shirt_number'] is not None and e['skill'] != 'E':
                        present.add(e['shirt_number'])
                    if e['team_code'] == code and e['shirt_number'] in roster and e['skill'] in ('R','S','A','B') and e['evaluation'] in ('#','+','!','-','/','='):
                        roster[e['shirt_number']][1]['skills'][e['skill']][e['evaluation']] += 1
                # Libero can be recorded only in rotations, without an ordinary substitution.
                c.execute(f'SELECT {side}_libero FROM rotations WHERE set_id=? AND {side}_libero IS NOT NULL', (sid,))
                present.update(r[0] for r in c.fetchall())
                for shirt in present:
                    if shirt not in roster: continue
                    ident, player = roster[shirt]
                    seen_game.add(ident)
                    if player['role'] == 'L' or shirt in starters: player['starter'] += 1
                    else: player['substitute'] += 1
            for ident in seen_game: rows[ident]['games'] += 1
        result = []
        for p in rows.values():
            p['games_pct'] = _percent(p['games'], len(included))
            p['starter_pct'] = _percent(p['starter'], total_sets)
            p['substitute_pct'] = _percent(p['substitute'], total_sets)
            p['skills'] = {skill: dict(counts=p['skills'][skill], total=sum(p['skills'][skill].values())) for skill in 'RSAB'}
            result.append(p)
        result.sort(key=lambda p: (['P','L','S','O','C'].index(p['role']) if p['role'] in ['P','L','S','O','C'] else 5, p['name'].casefold()))
        return dict(included=len(included), ignored=len(games)-len(included), total_sets=total_sets, players=result)
    finally: conn.close()
