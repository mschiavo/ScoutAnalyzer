"""Riconoscimento e applicazione delle regole di allineamento DVW."""

import os
import tempfile
from typing import Any, Dict, List

from src.dvw_parser import DVWParser


DEFAULT_ALIGNMENT_SETTINGS = {
    "serve_reception_set_enabled": True,
    "set_attack_block_defense_enabled": True,
}


def _parse_dvw_bytes(content: bytes) -> Dict[str, Any]:
    suffix = ".dvw"
    file_descriptor, path = tempfile.mkstemp(suffix=suffix)
    try:
        with os.fdopen(file_descriptor, "wb") as stream:
            stream.write(content)
        return DVWParser(path).parse()
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def _is_consecutive(events: List[Dict[str, Any]], indexes: List[int]) -> bool:
    selected = [events[index] for index in indexes]
    return all(
        int(selected[offset + 1]["event_index"]) == int(selected[offset]["event_index"]) + 1
        for offset in range(len(selected) - 1)
    )


def _find_rule_groups(events: List[Dict[str, Any]], settings: Dict[str, Any]) -> List[Dict[str, Any]]:
    groups = []
    if settings.get("serve_reception_set_enabled", True):
        for start in range(max(0, len(events) - 2)):
            sequence = events[start:start + 3]
            if (
                [event.get("skill") for event in sequence] == ["S", "R", "E"]
                and sequence[0].get("team_code") != sequence[1].get("team_code")
                and sequence[1].get("team_code") == sequence[2].get("team_code")
                and _is_consecutive(events, [start, start + 1, start + 2])
            ):
                groups.append({
                    "kind": "serve_reception_set",
                    "label": "Battuta · ricezione · prima alzata",
                    "indexes": [start, start + 1, start + 2],
                    "anchor": start,
                })

    if settings.get("set_attack_block_defense_enabled", True):
        for start in range(max(0, len(events) - 1)):
            setter, attack = events[start], events[start + 1]
            if setter.get("skill") != "E" or attack.get("skill") != "A":
                continue
            if setter.get("team_code") != attack.get("team_code") or not _is_consecutive(events, [start, start + 1]):
                continue

            indexes = [start, start + 1]
            cursor = start + 2
            block = None
            if cursor < len(events) and events[cursor].get("skill") == "B":
                candidate = events[cursor]
                if candidate.get("team_code") != attack.get("team_code") and _is_consecutive(events, indexes + [cursor]):
                    if attack.get("evaluation") != "!" or candidate.get("evaluation") == "!":
                        block = candidate
                        indexes.append(cursor)
                        cursor += 1

            if cursor < len(events) and events[cursor].get("skill") == "D":
                defense = events[cursor]
                if block:
                    if attack.get("evaluation") == "!" and block.get("evaluation") == "!":
                        expected_team = attack.get("team_code")
                    elif block.get("evaluation") in {"+", "-"}:
                        expected_team = block.get("team_code")
                    else:
                        expected_team = None
                else:
                    expected_team = "a" if attack.get("team_code") == "*" else "*"
                if defense.get("team_code") == expected_team and _is_consecutive(events, indexes + [cursor]):
                    indexes.append(cursor)

            groups.append({
                "kind": "set_attack_block_defense",
                "label": "Alzata · attacco · eventuali muro/difesa",
                "indexes": indexes,
                "anchor": start,
            })

    return sorted(groups, key=lambda group: (group["indexes"][0], group["kind"]))


def analyze_alignment(content: bytes, settings: Dict[str, Any] | None = None) -> Dict[str, Any]:
    parsed = _parse_dvw_bytes(content)
    events = parsed.get("events", [])
    settings = {**DEFAULT_ALIGNMENT_SETTINGS, **(settings or {})}
    groups = _find_rule_groups(events, settings)
    new_frames = {int(event["event_index"]): event.get("video_frame") for event in events}

    for group in groups:
        anchor_index = int(events[group["anchor"]]["event_index"])
        # Le regole usano sempre il valore letto dal DVW originale come riferimento.
        # Così l'alzata della sequenza S-R-E può essere riallineata alla battuta,
        # mentre attacco/muro/difesa conservano il timecode originale dell'alzata.
        target_frame = events[group["anchor"]].get("video_frame")
        member_event_indexes = [int(events[index]["event_index"]) for index in group["indexes"]]
        for event_index in member_event_indexes:
            if event_index == anchor_index:
                # L'ancora è solo il riferimento e mantiene il valore già deciso.
                continue
            # Un timecode assente resta assente; non si inventano valori.
            if target_frame is not None:
                new_frames[event_index] = target_frame

    rows = []
    for event in events:
        event_index = int(event["event_index"])
        original = event.get("video_frame")
        corrected = new_frames.get(event_index)
        rows.append({
            "event_index": event_index,
            "set_number": event.get("set_number"),
            "team_code": event.get("team_code"),
            "shirt_number": event.get("shirt_number"),
            "skill": event.get("skill"),
            "evaluation": event.get("evaluation"),
            "extended_code": event.get("extended_code") or "",
            "original_timecode": original,
            "new_timecode": corrected,
            "changed": original != corrected,
        })

    changed_timecodes = {
        row["event_index"]: row["new_timecode"]
        for row in rows
        if row["changed"] and row["new_timecode"] is not None
    }

    return {
        "rows": rows,
        "new_timecodes": new_frames,
        "changed_timecodes": changed_timecodes,
        "parsed": parsed,
    }


def rewrite_dvw_timecodes(content: bytes, new_timecodes: Dict[int, Any]) -> bytes:
    """Sostituisce solo il campo video della sezione scout, preservando il resto."""
    try:
        text = content.decode("utf-8")
        encoding = "utf-8"
    except UnicodeDecodeError:
        text = content.decode("latin-1")
        encoding = "latin-1"

    lines = text.splitlines(keepends=True)
    section = None
    blocks = []
    for line_index, raw_line in enumerate(lines):
        body = raw_line.rstrip("\r\n")
        stripped = body.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            section = stripped[1:-1].upper()
            if section in {"3SCOUT", "SCOUT3", "SCOUT"}:
                blocks.append({"name": section, "line_indexes": []})
            continue
        if section in {"3SCOUT", "SCOUT3", "SCOUT"} and stripped:
            blocks[-1]["line_indexes"].append(line_index)

    block_names = {block["name"] for block in blocks}
    selected_name = next((name for name in ("3SCOUT", "SCOUT3", "SCOUT") if name in block_names), None)
    selected_block = next((block for block in reversed(blocks) if block["name"] == selected_name), None)
    if not selected_block:
        return content

    output = list(lines)
    for event_index, line_index in enumerate(selected_block["line_indexes"], start=1):
        if event_index not in new_timecodes or new_timecodes[event_index] is None:
            continue
        raw_line = lines[line_index]
        body = raw_line.rstrip("\r\n")
        ending = raw_line[len(body):]
        columns = body.split(";")
        if len(columns) <= 12:
            continue
        current = columns[12]
        leading = current[:len(current) - len(current.lstrip())]
        trailing = current[len(current.rstrip()):]
        columns[12] = f"{leading}{int(new_timecodes[event_index])}{trailing}"
        output[line_index] = ";".join(columns) + ending

    return "".join(output).encode(encoding)
