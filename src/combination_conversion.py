"""Manual DVW attack-combination mapping with immutable conversion versions."""
import json
import uuid
from src.db import scout_filename_metadata
from src.dvw_tables import conversion_requirements


def detector_identity(filename):
    _, author = scout_filename_metadata(filename, filename)
    return author or None


def preview_conversion(conn, filename, parsed):
    cursor = conn.cursor()
    cursor.execute("SELECT r.* FROM active_combination_reference a JOIN combination_reference_versions r ON r.id=a.reference_version_id WHERE a.singleton=1")
    reference = cursor.fetchone()
    used = [event["combo_code"] for event in parsed.get("events", []) if event.get("skill") == "A" and event.get("combo_code")]
    previous = {}
    latest = None
    detector = detector_identity(filename)
    if detector:
        cursor.execute("""SELECT m.source_code,m.source_definition_hash,m.destination_code
            FROM combination_conversion_versions v JOIN combination_conversion_mappings m ON m.conversion_version_id=v.id
            WHERE v.detector_key=? ORDER BY v.id DESC""", (detector,))
        rows = cursor.fetchall()
        for row in rows:
            previous.setdefault((row["source_code"], row["source_definition_hash"]), row["destination_code"])
        cursor.execute("SELECT id,reference_version_id,source_fingerprint FROM combination_conversion_versions WHERE detector_key=? ORDER BY id DESC LIMIT 1", (detector,))
        latest = cursor.fetchone()
    requirements = conversion_requirements(parsed.get("attack_combinations", {"rows": []}),
                                            {"rows": []}, used, previous)
    destinations = []
    if reference:
        cursor.execute("SELECT code, fields_json, definition_hash FROM combination_reference_definitions WHERE reference_version_id=? ORDER BY row_ordinal", (reference["id"],))
        destinations = [{"code": r["code"], "definition": json.loads(r["fields_json"]), "definition_hash": r["definition_hash"]} for r in cursor.fetchall()]
    required = {(item["code"], item["definition_hash"] or "") for item in requirements if item["used"]}
    reuse_id = None
    prior_reference_fingerprint = None
    if latest:
        cursor.execute("SELECT fingerprint FROM combination_reference_versions WHERE id=?", (latest["reference_version_id"],))
        prior_reference = cursor.fetchone()
        prior_reference_fingerprint = prior_reference["fingerprint"] if prior_reference else None
    if detector and reference and latest and prior_reference_fingerprint == reference["fingerprint"] and latest["source_fingerprint"] == parsed.get("attack_combinations", {}).get("fingerprint"):
        cursor.execute("SELECT source_code,source_definition_hash,destination_code FROM combination_conversion_mappings WHERE conversion_version_id=?", (latest["id"],))
        mapped = {(r["source_code"], r["source_definition_hash"]): r["destination_code"] for r in cursor.fetchall()}
        ambiguous_codes = {item["code"] for item in requirements if item["used"] and item["ambiguous"]}
        ambiguous_targets = {code: {mapped.get((item["code"], item["definition_hash"] or ""))
                                    for item in requirements if item["code"] == code and item["used"]}
                             for code in ambiguous_codes}
        if required.issubset(mapped) and all(len(targets) == 1 and None not in targets for targets in ambiguous_targets.values()):
            reuse_id = latest["id"]
    return {"detector": detector, "reference": dict(reference) if reference else None,
            "destinations": destinations, "combinations": requirements,
            "source_fingerprint": parsed.get("attack_combinations", {}).get("fingerprint"),
            "reuse_conversion_version_id": reuse_id}


def prepare_conversion(parsed, preview, raw_mappings):
    if not preview["reference"]:
        has_combo_data = bool(parsed.get("attack_combinations", {}).get("rows")) or any(
            event.get("skill") == "A" and event.get("combo_code") for event in parsed.get("events", []))
        if not has_combo_data:
            return
        raise ValueError("combination_reference_missing")
    if preview.get("reuse_conversion_version_id"):
        # Exact source and reference snapshots: reuse the pinned conversion without a second prompt.
        mapping = {}
        for item in preview["combinations"]:
            suggested = item.get("mapping_suggestion")
            if item["used"] and suggested:
                mapping[(item["code"], item["definition_hash"] or "")] = suggested
        for event in parsed.get("events", []):
            if event.get("skill") == "A":
                key = (event.get("combo_code") or "", event.get("combo_definition_hash") or "")
                dest = mapping.get(key)
                if key[1] == "":
                    candidates = {v for (code, _), v in mapping.items() if code == key[0]}
                    dest = next(iter(candidates)) if len(candidates) == 1 else None
                event["combo_destination_code"] = dest
        parsed["combination_conversion_version_id"] = preview["reuse_conversion_version_id"]
        return
    try:
        decoded = json.loads(raw_mappings or "[]")
    except (TypeError, json.JSONDecodeError) as error:
        raise ValueError("Mappatura combinazioni non valida.") from error
    if isinstance(decoded, dict):
        if str(decoded.get("reference_version_id")) != str(preview["reference"]["id"]):
            raise ValueError("La tabella di riferimento è cambiata durante la conferma. Riapri le associazioni.")
        mappings = decoded.get("mappings", [])
    else:
        mappings = decoded
    valid_dest = {item["code"] for item in preview["destinations"]}
    normalized = {}
    for item in mappings:
        key = (str(item.get("code", "")), str(item.get("definition_hash", "")))
        destination = str(item.get("destination_code", ""))
        if destination and destination not in valid_dest:
            raise ValueError(f"Destinazione non presente nella tabella: {destination}")
        if destination:
            normalized[key] = destination
    required = {(item["code"], item["definition_hash"] or "") for item in preview["combinations"] if item["used"]}
    missing = required - set(normalized)
    if missing:
        raise ValueError("Conferma una destinazione per ogni combinazione usata; codice/definizione mancanti o ambigui inclusi.")
    by_code_hash = normalized
    for event in parsed.get("events", []):
        if event.get("skill") == "A":
            code = event.get("combo_code") or ""
            definition_hash = event.get("combo_definition_hash") or ""
            destination = by_code_hash.get((code, definition_hash))
            if definition_hash == "":
                candidates = {value for (source_code, _), value in by_code_hash.items() if source_code == code}
                destination = next(iter(candidates)) if len(candidates) == 1 else None
            event["combo_destination_code"] = destination
    # Unknown detector identities deliberately get a non-reusable conversion key.
    detector = preview["detector"] or f"unknown:{uuid.uuid4().hex}"
    parsed["combination_conversion"] = {
        "detector_key": detector, "reference_version_id": preview["reference"]["id"],
        "source_fingerprint": preview["source_fingerprint"], "mappings": normalized,
    }


def store_conversion(cursor, parsed, user_id=None):
    if parsed.get("combination_conversion_version_id"):
        return parsed["combination_conversion_version_id"]
    data = parsed.get("combination_conversion")
    if not data:
        return None
    cursor.execute("""INSERT INTO combination_conversion_versions
        (detector_key,reference_version_id,source_fingerprint,confirmed_by)
        VALUES(?,?,?,?)""", (data["detector_key"], data["reference_version_id"], data["source_fingerprint"],
                                user_id if user_id is not None else data.get("confirmed_by")))
    version_id = cursor.lastrowid
    cursor.executemany("""INSERT INTO combination_conversion_mappings
        (conversion_version_id,source_code,source_definition_hash,destination_code) VALUES(?,?,?,?)""",
        [(version_id, code, definition_hash, destination) for (code, definition_hash), destination in data["mappings"].items()])
    return version_id


def store_reference(conn, parsed, filename, user_id=None):
    table = parsed.get("attack_combinations", {"rows": [], "fingerprint": None})
    if not table.get("rows"):
        raise ValueError("Il DVW selezionato non contiene [3ATTACKCOMBINATION].")
    cur = conn.cursor()
    cur.execute("INSERT INTO combination_reference_versions(source_filename,fingerprint,created_by) VALUES(?,?,?)",
                (filename, table["fingerprint"], user_id))
    version_id = cur.lastrowid
    cur.executemany("""INSERT INTO combination_reference_definitions
        (reference_version_id,code,definition_hash,fields_json,raw_definition,row_ordinal) VALUES(?,?,?,?,?,?)""",
        [(version_id, r["code"], r["definition_hash"], json.dumps(r["fields"], ensure_ascii=False), r["raw"], r["ordinal"]) for r in table["rows"]])
    cur.execute("INSERT INTO active_combination_reference(singleton,reference_version_id) VALUES(1,?) ON CONFLICT(singleton) DO UPDATE SET reference_version_id=excluded.reference_version_id", (version_id,))
    conn.commit()
    return version_id
