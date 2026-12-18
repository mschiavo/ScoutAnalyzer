"""On-demand zone summaries over the confirmed team history."""
from collections import Counter, defaultdict
import json
import re

from fastapi import APIRouter, Depends, HTTPException, Query

from src.api.auth import User, get_current_user
from src.api.team_stats import _access, _games
from src.db import get_db_connection
from src.db import scout_filename_metadata

router = APIRouter(prefix="/api/team-stats", tags=["Zone analysis"])
PHYSICAL_ZONES = tuple(str(i) for i in range(1, 10))
COMPARISON_CATEGORIES = PHYSICAL_ZONES + ("sets", "rigore")
ZONES = COMPARISON_CATEGORIES + ("other", "unknown")
ROLE = {"1": "L", "2": "S", "3": "O", "4": "C", "5": "P"}


def _role(row):
    value = "L" if row["is_libero"] else row["role_code"]
    return ROLE.get(str(value), value)


def _attack_category(combo_code, player_role, start_zone):
    """Assign one display category, applying exact DVW combination overrides first."""
    if combo_code == "P2":
        return "other"
    if combo_code == "PR":
        return "rigore"
    if player_role == "P":
        return "sets"
    if player_role == "C":
        return "3"
    if isinstance(start_zone, int) and 1 <= start_zone <= 9:
        return str(start_zone)
    return "unknown"


def _rotation_observation(event, side, roster, lineup_state):
    """Resolve a rotation from the DVW rotation marker or the live six-player line-up."""
    marker = event.get(f"{side}_setter_pos")
    marker = marker if isinstance(marker, int) and 1 <= marker <= 6 else None
    # *P<n> identifies a setter shirt, not rotation position. The adjacent
    # position column can still hold the previous/default value at such rows.
    raw_code = event.get("extended_code") or ""
    if re.fullmatch(r"(?:\*|a)[pP]\d+(?:>LUP)?", raw_code, re.IGNORECASE):
        marker = None
    lineup = [event.get(f"{side}_pos{i}") or event.get(f"rotation_pos{i}") for i in range(1, 7)]
    if all(shirt is not None for shirt in lineup):
        lineup_state[side] = lineup
    elif not any(lineup):
        lineup = lineup_state.get(side)
    else:
        lineup = None
    positions = [position for position, shirt in enumerate(lineup or [], 1)
                 if roster.get(shirt, {}).get("role") == "P"]
    lineup_pos = positions[0] if len(positions) == 1 else None
    conflict = bool(marker and positions and marker not in positions)
    if marker:
        return marker, lineup, conflict, "marcatore DVW" if not conflict else "marcatore DVW; formazione incoerente"
    if len(positions) == 1:
        return lineup_pos, lineup, False, "formazione"
    if len(positions) > 1:
        return None, lineup, True, "più palleggiatrici nella formazione"
    return None, lineup, False, "rotazione non ricostruibile"


def _next_rotation(position):
    """Clockwise side-out rotation for the setter's position (1 -> 6 -> 5...)."""
    return 6 if position == 1 else position - 1


def _rally_groups(events):
    """Use reconstructed actions when present; otherwise preserve full DVW sequences."""
    current = []
    current_action = None
    current_set = None

    def flush():
        nonlocal current, current_action
        if current:
            yield current
        current, current_action = [], None

    for event in events:
        action_id = event.get("action_id")
        set_id = event.get("set_id")
        if current and (set_id != current_set or action_id != current_action):
            yield from flush()
        if not current:
            current_set = set_id
            current_action = action_id
        current.append(event)
        if action_id is None:
            raw = event.get("extended_code") or ""
            if "$$&" in raw or re.fullmatch(r"(?:\*|a)[pP]\d+:\d+", raw):
                yield from flush()
    yield from flush()


def _rally_winner(rally):
    winner = next((event.get("winning_team") for event in rally if event.get("winning_team") in ("*", "a")), None)
    if winner:
        return winner
    for event in reversed(rally):
        raw = event.get("extended_code") or ""
        if "$$&H" in raw:
            team = "a" if raw.startswith("a") else "*"
            if "#" in raw:
                return team
            if "=" in raw:
                return "*" if team == "a" else "a"
        if re.fullmatch(r"(?:\*|a)[pP]\d+:\d+", raw):
            return "a" if raw.startswith("a") else "*"
    return None


def _rally_rotation(rally, side, roster):
    observations = []
    for event in rally:
        position, _, conflict, _ = _rotation_observation(event, side, roster, {"home": None, "away": None})
        observations.append((event, position, conflict))
    serve_index = next((event["event_index"] for event in rally if event.get("skill") == "S"), None)
    in_play = [item for item in observations if serve_index is None or item[0]["event_index"] >= serve_index]
    candidates = [(position, conflict) for _, position, conflict in in_play if position is not None]
    if candidates:
        positions = {position for position, _ in candidates}
        conflict = len(positions) > 1 or any(is_conflict for _, _, is_conflict in in_play)
        return (next(iter(positions)) if len(positions) == 1 else None), conflict
    if serve_index is not None:
        setup = [(position, conflict) for event, position, conflict in observations
                 if event["event_index"] < serve_index and position is not None]
        if setup:
            position, conflict = setup[-1]
            return position, conflict
    return None, any(conflict for _, _, conflict in observations)


def _metrics(events):
    counts = {key: Counter() for key in ZONES}
    for event in events:
        counts[event["category"]][event["evaluation"]] += 1
    total = len(events)
    positive = [sum(counts[key].values()) for key in COMPARISON_CATEGORIES if sum(counts[key].values())]
    high, low = (max(positive), min(positive)) if positive else (None, None)
    cells = {}
    for key in ZONES:
        evaluations = counts[key]
        n = sum(evaluations.values())
        cells[key] = dict(count=n, distribution=round(100*n/total, 1) if total else None,
                          point=round(100*evaluations["#"]/n, 1) if n else None,
                          efficiency=round(100*(evaluations["#"]-evaluations["="]-evaluations["/"])/n, 1) if n else None,
                          highlight=("max" if n == high else "min" if n == low else None)
                          if key in COMPARISON_CATEGORIES and n and high != low else None)
    return dict(attacks=total, cells=cells)


def _match_attacks(cursor, match_id, team_id):
    cursor.execute("""SELECT m.home_team_id,m.away_team_id,COALESCE(m.giornata,cf.round_number) giornata,
        m.match_code,m.source_match_code,m.storage_path,m.combination_conversion_version_id,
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
    cursor.execute(f"""SELECT e.*,ms.set_number,a.serving_team,a.winning_team,{rotation_columns} FROM events e
        JOIN match_sets ms ON ms.id=e.set_id
        LEFT JOIN actions a ON a.id=e.action_id LEFT JOIN rotations r ON r.id=e.rotation_id
        WHERE e.match_id=? ORDER BY e.set_id,e.event_index""", (match_id,))
    events = [dict(r) for r in cursor.fetchall()]
    cursor.execute("SELECT table_kind,source_code,definition_hash,fields_json FROM dvw_table_definitions WHERE match_id=?", (match_id,))
    table_definitions = defaultdict(list)
    for row in cursor.fetchall():
        table_definitions[(row["table_kind"], row["source_code"])].append({
            "definition_hash": row["definition_hash"], "fields": json.loads(row["fields_json"])})
    # Prefer the stored action boundaries; imported DVWs without them are grouped
    # from their score markers so setter and serve contacts remain in the sequence.
    output = []
    rotation_state = {"home": None, "away": None}
    lineup_state = {"home": None, "away": None}
    current_set = None
    ordered_rallies = _rally_groups(events)
    for rally in ordered_rallies:
        if rally[0]["set_id"] != current_set:
            current_set = rally[0]["set_id"]
            rotation_state = {"home": None, "away": None}
            lineup_state = {"home": None, "away": None}
        serving = next((event["serving_team"] for event in rally if event["serving_team"] in ("*", "a")), None)
        if serving is None:
            serving = next((event["team_code"] for event in rally if event["skill"] == "S"), None)
        reception = next((e["evaluation"] for e in rally if e["team_code"] == code and e["skill"] == "R"), None)
        reception_index = next((e["event_index"] for e in rally if e["team_code"] == code and e["skill"] == "R"), None)
        first_attack = (next((e["id"] for e in rally if e["team_code"] == code and e["skill"] == "A"
                              and reception_index is not None and e["event_index"] > reception_index), None)
                        if serving != code else None)
        rally_rotation, rally_conflict = _rally_rotation(rally, side, roster)
        if rally_rotation is not None:
            rotation_state[side] = rally_rotation
        pending_setter_role = None
        for event in rally:
            for lineup_side in ("home", "away"):
                _rotation_observation(event, lineup_side, roster if lineup_side == side else {}, lineup_state)
            if event["team_code"] != code:
                # The ball crossed to the opponent; a former set cannot serve a later attack.
                if event["skill"] is not None:
                    pending_setter_role = None
                continue
            if event["skill"] == "E":
                pending_setter_role = roster.get(event["shirt_number"], {}).get("role")
                continue
            if event["skill"] != "A":
                if event["skill"] is not None:
                    pending_setter_role = None
                continue
            player = roster.get(event["shirt_number"], {})
            marker = event.get(f"{side}_setter_pos")
            marker = marker if isinstance(marker, int) and 1 <= marker <= 6 else None
            event_lineup = [event.get(f"{side}_pos{position}") or event.get(f"rotation_pos{position}")
                            for position in range(1, 7)]
            lineup = event_lineup if all(shirt is not None for shirt in event_lineup) else lineup_state.get(side)
            present = [(position, roster.get(shirt)) for position, shirt in enumerate(lineup or [], 1)
                       if shirt is not None and roster.get(shirt, {}).get("role") == "P"]
            lineup_rotation = present[0][0] if len(present) == 1 else None
            if marker:
                rotation, rotation_source = marker, "marcatore DVW"
            elif lineup_rotation:
                rotation, rotation_source = lineup_rotation, "formazione"
            elif not rally_conflict and rally_rotation:
                rotation, rotation_source = rally_rotation, "altri eventi dello scambio"
            else:
                rotation, rotation_source = rotation_state[side], "stato del set" if rotation_state[side] else None
            active_setter = next((entry for entry in present if entry[0] == rotation), None)
            setter = active_setter[1]["id"] if active_setter else None
            own_conflict = bool(marker and present and not active_setter)
            rotation_cause = ("marcatore DVW e formazione discordanti" if own_conflict else
                              "rotazioni discordanti nello scambio" if rally_conflict else
                              "più palleggiatrici nella formazione" if len(present) > 1 and not active_setter else
                              "posizione della palleggiatrice non determinabile" if rotation is None else None)
            direct_setter_attack = player.get("role") == "P" and setter == player.get("id")
            setter_attribution = ("direct" if direct_setter_attack else "setter" if pending_setter_role == "P"
                                  else "other" if pending_setter_role is not None else "unknown")
            zone = event["start_zone"]
            mapped_combo = (event.get("combo_destination_code") if match["combination_conversion_version_id"]
                            else event.get("combo_code"))
            category = _attack_category(mapped_combo, player.get("role"), zone)
            conversion_incomplete = bool(match["combination_conversion_version_id"] and event.get("combo_code")
                                         and not event.get("combo_destination_code"))
            output.append(dict(id=event["id"], match_id=match_id, round=round_no, home=match["home_name"], away=match["away_name"],
                               scout_user=scout_user or "—", set_number=event["set_number"],
                               event_index=event["event_index"], category=category, combo_code=event.get("combo_code"),
                               combo_destination_code=event.get("combo_destination_code"),
                               combo_definition_hash=event.get("combo_definition_hash"),
                               combo_source_definitions=table_definitions[("attack_combination", event.get("combo_code"))],
                               setter_call_code=event.get("setter_call_code"),
                               setter_call_definition_hash=event.get("setter_call_definition_hash"),
                               setter_call_source_definitions=table_definitions[("setter_call", event.get("setter_call_code"))],
                               classification_incomplete=conversion_incomplete,
                               classification_reason=("Combinazione senza associazione confermata" if conversion_incomplete else None),
                               evaluation=event["evaluation"], setter=setter,
                               rotation=rotation, phase="change" if event["id"] == first_attack else "counterattack",
                               first=event["id"] == first_attack, reception=reception,
                               cause=rotation_cause,
                               player=player.get("name", ""), shirt=event["shirt_number"],
                               code=event.get("extended_code") or "",
                               rotation_source=rotation_source,
                               setter_attribution=setter_attribution,
                               set_by_setter=pending_setter_role == "P" or direct_setter_attack))
            pending_setter_role = None
        winning_team = _rally_winner(rally)
        if winning_team in ("*", "a") and serving in ("*", "a") and winning_team != serving:
            rotated_side = "home" if winning_team == "*" else "away"
            old_rotation = rotation_state[rotated_side]
            if old_rotation is not None:
                rotation_state[rotated_side] = _next_rotation(old_rotation)
    return output, setters


@router.get("/{team_id}/zones/attacks")
def attacks(team_id: int, games: list[str] | None = Query(None), setter: str = "all",
            phase: str = "total", reception: str = "all", setter_sets: bool = False,
            rotations: bool = False, user: User = Depends(get_current_user)):
    _access(team_id, user)
    if phase == "break":
        raise HTTPException(422, "La fase Break Point è stata sostituita da Contrattacco; seleziona di nuovo la fase")
    if phase not in ("total", "change", "counterattack") or reception not in ("all", "#", "+", "!", "-", "/", "=", "positive", "negative"):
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
                    (phase == "total" or event["phase"] == phase) and
                    (reception == "all" or event["reception"] in ({"#", "+"} if reception == "positive" else
                     {"-", "/"} if reception == "negative" else {reception}))]
        attribution_counts = {kind: sum(event["setter_attribution"] == kind for event in filtered)
                              for kind in ("setter", "direct", "other", "unknown")}
        if setter_sets:
            filtered = [event for event in filtered if event["set_by_setter"]]
        return dict(games=len(chosen), history=len(included), events=filtered, undetermined_events=[e for e in filtered if e["rotation"] is None],
                    rotation_diagnostics=[dict(round=e["round"], home=e["home"], away=e["away"], set_number=e["set_number"], code=e["code"], cause=e["cause"])
                                          for e in filtered if e["cause"]],
                    setters=[dict(id=k, name=v) for k,v in sorted(setters.items(), key=lambda p:p[1])],
                    setter_attribution_counts=attribution_counts,
                    total=_metrics(filtered), rotations={str(i): _metrics([e for e in filtered if e["rotation"] == i]) for i in range(1,7)} if rotations else {},
                    undetermined=sum(e["rotation"] is None for e in filtered))
    finally:
        conn.close()
