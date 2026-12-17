"""On-demand zone summaries over the confirmed team history."""
from collections import Counter, defaultdict

from fastapi import APIRouter, Depends, HTTPException, Query

from src.api.auth import User, get_current_user
from src.api.team_stats import _access, _games
from src.db import get_db_connection
from src.db import scout_filename_metadata

router = APIRouter(prefix="/api/team-stats", tags=["Zone analysis"])
ZONES = tuple(str(i) for i in range(1, 10)) + ("sets", "unknown")
ROLE = {"1": "L", "2": "S", "3": "O", "4": "C", "5": "P"}


def _role(row):
    value = "L" if row["is_libero"] else row["role_code"]
    return ROLE.get(str(value), value)


def _metrics(events):
    counts = {key: Counter() for key in ZONES}
    for event in events:
        counts[event["category"]][event["evaluation"]] += 1
    total = len(events)
    positive = [sum(counts[key].values()) for key in ZONES[:-1] if sum(counts[key].values())]
    high, low = (max(positive), min(positive)) if positive else (None, None)
    cells = {}
    for key in ZONES:
        evaluations = counts[key]
        n = sum(evaluations.values())
        cells[key] = dict(count=n, distribution=round(100*n/total, 1) if total else None,
                          point=round(100*evaluations["#"]/n, 1) if n else None,
                          efficiency=round(100*(evaluations["#"]-evaluations["="]-evaluations["/"])/n, 1) if n else None,
                          highlight=("max" if n == high else "min" if n == low else None)
                          if key != "unknown" and n and high != low else None)
    return dict(attacks=total, cells=cells)


def _match_attacks(cursor, match_id, team_id):
    cursor.execute("""SELECT m.home_team_id,m.away_team_id,COALESCE(m.giornata,cf.round_number) giornata,
        m.match_code,m.source_match_code,m.storage_path,
        h.name home_name,a.name away_name FROM matches m JOIN teams h ON h.id=m.home_team_id
        JOIN teams a ON a.id=m.away_team_id LEFT JOIN calendar_fixtures cf ON cf.id=m.fixture_id WHERE m.id=?""", (match_id,))
    match = cursor.fetchone()
    if not match or team_id not in match:
        return [], {}
    side = "home" if match["home_team_id"] == team_id else "away"
    source_name = match["source_match_code"] or match["match_code"] or ""
    if source_name.lower().endswith(".dvw"): source_name = source_name[:-4]
    round_no, scout_user = scout_filename_metadata(source_name, match["storage_path"])
    round_no = match["giornata"] or round_no
    code = "*" if side == "home" else "a"
    cursor.execute("""SELECT shirt_number,player_code,first_name,last_name,role_code,is_libero
        FROM match_roster_players WHERE match_id=? AND team_side=?""", (match_id, code))
    roster = {r["shirt_number"]: dict(id=r["player_code"] or f'{r["last_name"]}:{r["first_name"]}',
                                      name=f'{r["last_name"]} {r["first_name"]}'.strip(), role=_role(r))
              for r in cursor.fetchall()}
    setters = {p["id"]: p["name"] for p in roster.values() if p["role"] == "P"}
    rotation_columns = ','.join(f'r.{side}_pos{i} AS rotation_pos{i}' for i in range(1,7))
    cursor.execute(f"""SELECT e.*,ms.set_number,a.serving_team,{rotation_columns} FROM events e
        JOIN match_sets ms ON ms.id=e.set_id
        LEFT JOIN actions a ON a.id=e.action_id LEFT JOIN rotations r ON r.id=e.rotation_id
        WHERE e.match_id=? ORDER BY e.set_id,e.event_index""", (match_id,))
    events = [dict(r) for r in cursor.fetchall()]
    # An action is a rally. An unassigned event cannot inherit another rally's context.
    groups = defaultdict(list)
    for event in events:
        if event["action_id"] is not None:
            groups[event["action_id"]].append(event)
        elif event["skill"] == "A" and event["team_code"] == code:
            groups[("unassigned", event["id"])].append(event)
    output = []
    for rally in groups.values():
        serving = rally[0]["serving_team"]
        reception = next((e["evaluation"] for e in rally if e["team_code"] == code and e["skill"] == "R"), None)
        reception_index = next((e["event_index"] for e in rally if e["team_code"] == code and e["skill"] == "R"), None)
        first_attack = next((e["id"] for e in rally if e["team_code"] == code and e["skill"] == "A"
                             and reception_index is not None and e["event_index"] > reception_index), None)
        last_set = None
        for event in rally:
            if event["team_code"] != code:
                # The ball crossed to the opponent; a former set cannot serve a later attack.
                if event["skill"] in ("R", "A", "E", "D", "F", "B"):
                    last_set = None
                continue
            if event["skill"] == "E":
                last_set = roster.get(event["shirt_number"], {}).get("role")
                continue
            if event["skill"] != "A":
                # The set belongs to the immediately following same-team attack
                # in this rally sequence; an intervening contact invalidates it.
                if event["skill"] in ("R", "D", "B", "F", "S"):
                    last_set = None
                continue
            player = roster.get(event["shirt_number"], {})
            lineup = {position: event.get(f"{side}_pos{position}") or event.get(f"rotation_pos{position}")
                      for position in range(1, 7)}
            present = [(position, roster.get(shirt)) for position, shirt in lineup.items()
                       if shirt is not None and roster.get(shirt, {}).get("role") == "P"]
            setter = present[0][1]["id"] if len(present) == 1 else None
            rotation = present[0][0] if len(present) == 1 else None
            rotation_cause = ("posizione della palleggiatrice mancante" if not present
                              else "dato di formazione incoerente" if len(present) > 1 else None)
            direct_setter_attack = player.get("role") == "P" and setter == player.get("id")
            setter_attribution = ("direct" if direct_setter_attack else "setter" if last_set == "P"
                                  else "other" if last_set is not None else "unknown")
            zone = event["start_zone"]
            category = ("sets" if player.get("role") == "P" else "3" if player.get("role") == "C"
                        else str(zone) if isinstance(zone, int) and 1 <= zone <= 9 else "unknown")
            output.append(dict(id=event["id"], match_id=match_id, round=round_no, home=match["home_name"], away=match["away_name"],
                               scout_user=scout_user or "—", set_number=event["set_number"],
                               event_index=event["event_index"], category=category, evaluation=event["evaluation"], setter=setter,
                               rotation=rotation, phase="break" if serving == code else "change" if serving in ("*", "a") else None,
                               first=event["id"] == first_attack, reception=reception,
                               cause=rotation_cause,
                               player=player.get("name", ""), shirt=event["shirt_number"],
                               code=event.get("extended_code") or "",
                               setter_attribution=setter_attribution,
                               set_by_setter=last_set == "P" or direct_setter_attack))
            last_set = None
    return output, setters


@router.get("/{team_id}/zones/attacks")
def attacks(team_id: int, games: list[str] | None = Query(None), setter: str = "all",
            phase: str = "total", reception: str = "all", setter_sets: bool = False,
            rotations: bool = False, user: User = Depends(get_current_user)):
    _access(team_id, user)
    if phase not in ("total", "change", "break") or reception not in ("all", "#", "+", "!", "-", "/", "=", "positive", "negative"):
        raise HTTPException(422, "Filtro non valido")
    if reception != "all" and phase != "change":
        raise HTTPException(422, "La qualità della ricezione richiede Cambio Palla")
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        history = _games(cursor, team_id)
        if any(game["needs_decision"] for game in history):
            raise HTTPException(409, "La selezione delle gare non è completa")
        included = {game["key"]: game for game in history if game["choice"] != "ignore"}
        if games is not None and (not games or set(games) - included.keys()):
            raise HTTPException(422, "Gare fuori dallo Storico")
        chosen = [game for key, game in included.items() if games is None or key in games]
        all_events, setters = [], {}
        for game in chosen:
            match_events, match_setters = _match_attacks(cursor, int(game["choice"]), team_id)
            all_events.extend(match_events)
            setters.update(match_setters)
        if setter != "all" and setter not in setters:
            raise HTTPException(422, "Palleggiatrice non presente nello Storico")
        filtered = [event for event in all_events if
                    (setter == "all" or event["setter"] == setter) and
                    (phase == "total" or event["phase"] == phase and (phase != "change" or event["first"])) and
                    (reception == "all" or event["reception"] in ({"#", "+"} if reception == "positive" else
                     {"-", "/"} if reception == "negative" else {reception}))]
        attribution_counts = {kind: sum(event["setter_attribution"] == kind for event in filtered)
                              for kind in ("setter", "direct", "other", "unknown")}
        if setter_sets:
            filtered = [event for event in filtered if event["set_by_setter"]]
        return dict(games=len(chosen), history=len(included), events=filtered, undetermined_events=[e for e in filtered if e["rotation"] is None], setters=[dict(id=k, name=v) for k,v in sorted(setters.items(), key=lambda p:p[1])],
                    setter_attribution_counts=attribution_counts,
                    total=_metrics(filtered), rotations={str(i): _metrics([e for e in filtered if e["rotation"] == i]) for i in range(1,7)} if rotations else {},
                    undetermined=sum(e["rotation"] is None for e in filtered))
    finally:
        conn.close()
