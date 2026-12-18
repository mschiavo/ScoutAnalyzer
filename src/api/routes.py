import os
import hashlib
import logging
import json
import sqlite3
import re
import tempfile
from typing import Dict, Any, List, Literal, Optional
from fastapi import APIRouter, HTTPException, Query, Body, File, UploadFile, Depends, Request, Form
from fastapi.responses import StreamingResponse
from urllib.parse import quote
import io
import re
from datetime import datetime
from pydantic import BaseModel

from src.dvw_parser import DVWParser
from src.ingestion_manager import DuplicateMatch, IngestionManager, UnknownRoster
from src.state_engine import MatchStateEngine
from src.roster_manager import RosterManager
from src.api.auth import (User, get_current_user, require_admin, require_upload_access,
                          load_user_access_scope, verify_password, create_access_token)
from src.timecode_alignment import DEFAULT_ALIGNMENT_SETTINGS, analyze_alignment, rewrite_dvw_timecodes
from src.calendar_manager import CALENDAR_FEEDS, sync_official_calendars

router = APIRouter(prefix="/api", tags=["ScoutAnalyzer API"])
logger = logging.getLogger(__name__)

from src.db import DEFAULT_CONFIG_PATH, get_db_connection, get_sqlite_path as get_db_path, scout_filename_metadata

class LoginRequest(BaseModel):
    username: str
    password: str

class AuditFileRequest(BaseModel):
    file_path: str
    campionato: Optional[str] = None
    categoria: Optional[str] = None
    girone: Optional[str] = None
    giornata: Optional[str] = None
    create_new: bool = False
    roster_policy: Literal["ask", "add", "skip"] = "ask"
    combination_mappings: Optional[str] = None

class RosterSyncRequest(BaseModel):
    team_code: Optional[str] = None
    download: bool = False

class TimecodeAlignmentSettings(BaseModel):
    serve_reception_set_enabled: bool = True
    set_attack_block_defense_enabled: bool = True

def verify_match_access(match_id: int, current_user: User = Depends(get_current_user)) -> User:
    if current_user.role == "ADMIN":
        return current_user

    conn = get_db_connection()
    c = conn.cursor()
    c.execute("SELECT home_team_id, away_team_id FROM matches WHERE id = ?", (match_id,))
    m_row = c.fetchone()
    conn.close()

    if not m_row:
        raise HTTPException(status_code=404, detail="Partita non trovata.")

    h_id = m_row["home_team_id"]
    a_id = m_row["away_team_id"]
    if h_id not in current_user.team_ids and a_id not in current_user.team_ids:
        raise HTTPException(
            status_code=403,
            detail="Accesso negato: non sei autorizzato a consultare i dati di questa partita."
        )
    return current_user


def verify_timecode_alignment_access(match_id: int, current_user: User = Depends(get_current_user)) -> User:
    if current_user.role not in ("ADMIN", "SUPER_SCOUT"):
        raise HTTPException(status_code=403, detail="Allineamento riservato ad ADMIN e SUPER SCOUT.")
    return verify_match_access(match_id, current_user)

@router.post("/auth/login")
def login(payload: LoginRequest, request: Request):
    ip_addr = request.headers.get("X-Forwarded-For") or (request.client.host if request.client else "127.0.0.1")
    user_agent = request.headers.get("User-Agent", "")

    conn = get_db_connection()
    c = conn.cursor()
    c.execute("SELECT id, username, password_hash, email, role, is_active FROM users WHERE username = ?", (payload.username,))
    row = c.fetchone()

    if not row or not verify_password(payload.password, row["password_hash"]):
        c.execute("""
            INSERT INTO user_logins (user_id, username, ip_address, user_agent, login_status)
            VALUES (?, ?, ?, ?, 'FAILED')
        """, (row["id"] if row else None, payload.username, ip_addr, user_agent))
        conn.commit()
        conn.close()
        raise HTTPException(status_code=401, detail="Nome utente o password non corretti.")

    user_id = row["id"]
    if row["is_active"] != 1:
        c.execute("""
            INSERT INTO user_logins (user_id, username, ip_address, user_agent, login_status)
            VALUES (?, ?, ?, ?, 'FAILED')
        """, (user_id, payload.username, ip_addr, user_agent))
        conn.commit()
        conn.close()
        raise HTTPException(status_code=401, detail="Utenza disabilitata. Contatta l'amministratore.")

    # Accesso riuscito
    c.execute("""
        INSERT INTO user_logins (user_id, username, ip_address, user_agent, login_status)
        VALUES (?, ?, ?, ?, 'SUCCESS')
    """, (user_id, payload.username, ip_addr, user_agent))

    scope = load_user_access_scope(c, user_id)

    conn.commit()
    conn.close()

    is_local = (request.client.host in ("127.0.0.1", "localhost", "::1")) if request.client else False
    token = create_access_token(user_id=user_id, username=row["username"], role=row["role"], is_local=is_local)

    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "id": user_id,
            "username": row["username"],
            "role": row["role"],
            "email": row["email"],
            **scope
        }
    }

@router.get("/auth/me")
def get_me(current_user: User = Depends(get_current_user)):
    return current_user.model_dump()

@router.get("/matches")
def list_matches(current_user: User = Depends(get_current_user)):
    conn = get_db_connection()
    c = conn.cursor()
    base_cols = """
        m.id, COALESCE(m.source_match_code, m.match_code) AS match_code, m.scheduled_date, m.home_team_id, m.away_team_id,
        m.home_sets_won, m.away_sets_won, m.final_score, m.set_scores,
        (SELECT COUNT(*) FROM match_sets ms
         WHERE ms.match_id = m.id AND ms.home_score IS NOT NULL AND ms.away_score IS NOT NULL) AS sets_count,
        m.events_count, m.logs_count,
        (SELECT COUNT(*) FROM validation_logs vl WHERE vl.match_id = m.id
         AND UPPER(COALESCE(vl.parsed_status, '')) = 'ERROR') AS errors_count,
        (SELECT COUNT(*) FROM validation_logs vl WHERE vl.match_id = m.id
         AND UPPER(COALESCE(vl.parsed_status, '')) = 'WARNING'
         AND NOT (COALESCE(vl.validation_source, '') = 'ROSTER_VARIATION' AND UPPER(COALESCE(vl.parsed_status, '')) = 'OK')) AS warnings_count,
        m.scout_author, m.giornata, m.audit_scope, m.storage_path,
        ht.code as home_code, ht.name as home_name,
        at.code as away_code, at.name as away_name
    """
    if current_user.role == "ADMIN":
        c.execute(f"""
            SELECT {base_cols}
            FROM matches m
            LEFT JOIN teams ht ON m.home_team_id = ht.id
            LEFT JOIN teams at ON m.away_team_id = at.id
            ORDER BY m.id DESC
        """)
    else:
        if not current_user.team_ids:
            conn.close()
            return []
        placeholders = ",".join("?" for _ in current_user.team_ids)
        query = f"""
            SELECT {base_cols}
            FROM matches m
            LEFT JOIN teams ht ON m.home_team_id = ht.id
            LEFT JOIN teams at ON m.away_team_id = at.id
            WHERE m.home_team_id IN ({placeholders}) OR m.away_team_id IN ({placeholders})
            ORDER BY m.id DESC
        """
        c.execute(query, current_user.team_ids + current_user.team_ids)

    rows = []
    for r in c.fetchall():
        m = dict(r)
        m["final_score"] = m.get("final_score") or "0 - 0"
        m["set_scores"] = m.get("set_scores") or "N.D."
        filename_round, filename_author = scout_filename_metadata(m["match_code"], m.get("storage_path"))
        m["scout_author"] = filename_author or "—"
        stored_filename = str(m.get("storage_path") or "").replace("\\", "/").rsplit("/", 1)[-1]
        fallback_filename = str(m["match_code"] or "")
        if fallback_filename and not fallback_filename.lower().endswith(".dvw"):
            fallback_filename += ".dvw"
        m["source_filename"] = stored_filename or fallback_filename

        scope_parts = [part for part in str(m.get("audit_scope") or "").replace("\\", "/").split("/") if part]
        storage_parts = [part for part in str(m.get("storage_path") or "").replace("\\", "/").split("/") if part]
        if len(scope_parts) >= 3:
            m["categoria"] = scope_parts[-2]
            m["girone"] = scope_parts[-1]
        elif len(storage_parts) >= 5:
            m["categoria"] = storage_parts[-4]
            m["girone"] = storage_parts[-3]
        else:
            m["categoria"] = None
            m["girone"] = None
        if m.get("giornata") is None:
            if filename_round is not None:
                m["giornata"] = filename_round
            elif len(storage_parts) >= 5 and storage_parts[-2].isdigit():
                m["giornata"] = int(storage_parts[-2])
        m.pop("audit_scope", None)
        m.pop("storage_path", None)
        rows.append(m)

    conn.close()
    return rows


def _calendar_fixture_access(fixture, current_user, side=None):
    if current_user.role == "ADMIN":
        return
    allowed = set(current_user.team_ids or [])
    if side == "HOME":
        relevant = {fixture["home_team_id"]}
    elif side == "AWAY":
        relevant = {fixture["away_team_id"]}
    else:
        relevant = {fixture["home_team_id"], fixture["away_team_id"]}
    if not relevant.intersection(allowed):
        raise HTTPException(status_code=403, detail="Non hai accesso alla squadra di questo slot calendario.")


@router.get("/calendar/competitions")
def list_calendar_competitions(current_user: User = Depends(require_upload_access)):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT DISTINCT season, category_code, group_code
        FROM calendar_fixtures
        ORDER BY season DESC, category_code, group_code
    """)
    competitions = [dict(row) for row in cursor.fetchall()]
    if current_user.role != "ADMIN":
        allowed = set(current_user.team_ids or [])
        cursor.execute("""
            SELECT DISTINCT season, category_code, group_code FROM calendar_fixtures
            WHERE home_team_id IN ({}) OR away_team_id IN ({})
            ORDER BY season DESC, category_code, group_code
        """.format(",".join("?" for _ in allowed) or "NULL", ",".join("?" for _ in allowed) or "NULL"),
                    list(allowed) + list(allowed))
        competitions = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return competitions


@router.get("/calendar/rounds")
def list_calendar_rounds(season: str, category: str, group: str,
                         current_user: User = Depends(require_upload_access)):
    conn = get_db_connection()
    cursor = conn.cursor()
    scope_sql = ""
    params = [season, category, group]
    if current_user.role != "ADMIN":
        allowed = set(current_user.team_ids or [])
        marks = ",".join("?" for _ in allowed) or "NULL"
        scope_sql = f" AND (home_team_id IN ({marks}) OR away_team_id IN ({marks}))"
        params.extend(allowed)
        params.extend(allowed)
    cursor.execute(f"""
        SELECT DISTINCT round_number FROM calendar_fixtures
        WHERE season = ? AND category_code = ? AND group_code = ? {scope_sql}
        ORDER BY round_number
    """, params)
    rounds = [row["round_number"] for row in cursor.fetchall()]
    conn.close()
    return rounds


@router.get("/calendar/fixtures")
def list_calendar_fixtures(season: str, category: str, group: str, round_number: int,
                           current_user: User = Depends(require_upload_access)):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT f.*, ht.code AS home_code, at.code AS away_code,
               hm.id AS home_match_id, hm.storage_path AS home_storage_path,
               COALESCE(hm.source_match_code,hm.match_code) AS home_original_code,
               am.id AS away_match_id, am.storage_path AS away_storage_path,
               COALESCE(am.source_match_code,am.match_code) AS away_original_code
        FROM calendar_fixtures f
        LEFT JOIN teams ht ON ht.id = f.home_team_id
        LEFT JOIN teams at ON at.id = f.away_team_id
        LEFT JOIN matches hm ON hm.fixture_id = f.id AND hm.scout_side = 'HOME'
        LEFT JOIN matches am ON am.fixture_id = f.id AND am.scout_side = 'AWAY'
        WHERE f.season = ? AND f.category_code = ? AND f.group_code = ? AND f.round_number = ?
        ORDER BY f.scheduled_date, f.id
    """, (season, category, group, round_number))
    rows = [dict(row) for row in cursor.fetchall()]
    if current_user.role != "ADMIN":
        permitted = []
        for row in rows:
            if {row["home_team_id"], row["away_team_id"]}.intersection(set(current_user.team_ids or [])):
                permitted.append(row)
        rows = permitted
    for row in rows:
        for side in ("home", "away"):
            path = row.pop(f"{side}_storage_path", None)
            row[f"{side}_filename"] = path.replace("\\", "/").rsplit("/", 1)[-1] if path else None
            original_code = row.pop(f"{side}_original_code", None)
            _, reference = scout_filename_metadata(original_code, path)
            row[f"{side}_scout_reference"] = reference or "—"
    conn.close()
    return rows


@router.post("/admin/calendar/sync")
def sync_calendar(current_user: User = Depends(require_admin)):
    try:
        return {"status": "SUCCESS", "feeds": sync_official_calendars()}
    except Exception as error:
        logger.exception("Sincronizzazione calendario fallita")
        raise HTTPException(status_code=502, detail=f"Sincronizzazione calendario non riuscita: {error}") from error


@router.post("/audit/preview")
async def preview_audit_file(file: UploadFile = File(...), current_user: User = Depends(require_upload_access)):
    import tempfile
    filename = os.path.basename(file.filename or "match.dvw")
    content = await file.read()
    with tempfile.TemporaryDirectory() as temporary_dir:
        path = os.path.join(temporary_dir, "preview.dvw")
        with open(path, "wb") as stream:
            stream.write(content)
        try:
            parsed = DVWParser(path).parse()
        except Exception as error:
            raise HTTPException(status_code=400, detail=f"File DVW non leggibile: {error}") from error
    round_number, _ = scout_filename_metadata(filename)
    conn = get_db_connection()
    from src.combination_conversion import preview_conversion
    conversion = preview_conversion(conn, filename, parsed)
    conn.close()
    return {
        "filename": filename,
        "round": round_number,
        "teams": parsed.get("teams", {}),
        "events_count": len(parsed.get("events", [])),
        "attack_combinations": parsed.get("attack_combinations", {}),
        "setter_calls": parsed.get("setter_calls", {}),
        "combination_conversion": conversion,
    }


@router.post("/admin/combination-reference")
async def upload_combination_reference(file: UploadFile = File(...), current_user: User = Depends(require_admin)):
    filename = os.path.basename(file.filename or "reference.dvw")
    content = await file.read()
    with tempfile.TemporaryDirectory() as temporary_dir:
        path = os.path.join(temporary_dir, "reference.dvw")
        with open(path, "wb") as stream:
            stream.write(content)
        try:
            parsed = DVWParser(path).parse()
        except Exception as error:
            raise HTTPException(status_code=400, detail=f"DVW di riferimento non leggibile: {error}") from error
    from src.combination_conversion import store_reference
    conn = get_db_connection()
    try:
        version_id = store_reference(conn, parsed, filename, current_user.id)
    except ValueError as error:
        conn.close()
        raise HTTPException(status_code=422, detail=str(error)) from error
    conn.close()
    return {"reference_version_id": version_id, "fingerprint": parsed["attack_combinations"]["fingerprint"],
            "combinations_count": len(parsed["attack_combinations"]["rows"])}


@router.post("/admin/combination-conversion/preview-file")
def preview_combination_conversion_file(payload: AuditFileRequest, current_user: User = Depends(require_admin)):
    path = payload.file_path.strip().strip('"')
    if not os.path.isfile(path):
        raise HTTPException(status_code=400, detail="File DVW non trovato.")
    try:
        parsed = DVWParser(path).parse()
    except Exception as error:
        raise HTTPException(status_code=400, detail=f"File DVW non leggibile: {error}") from error
    filename = os.path.basename(path)
    conn = get_db_connection()
    from src.combination_conversion import preview_conversion
    conversion = preview_conversion(conn, filename, parsed)
    conn.close()
    return {"filename": filename, "attack_combinations": parsed.get("attack_combinations", {}),
            "setter_calls": parsed.get("setter_calls", {}), "combination_conversion": conversion}


@router.get("/admin/combination-reference")
def get_combination_reference(current_user: User = Depends(require_admin)):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT r.* FROM active_combination_reference a JOIN combination_reference_versions r ON r.id=a.reference_version_id WHERE a.singleton=1")
    row = cursor.fetchone()
    conn.close()
    return dict(row) if row else {"reference_version_id": None}


@router.post("/admin/combination-tables/recover-archived")
def recover_archived_combination_tables(current_user: User = Depends(require_admin)):
    """Backfill source-table provenance from immutable DVWs already in managed storage."""
    from src.storage_manager import StorageManager
    storage = StorageManager()
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""SELECT m.id,m.storage_path FROM matches m WHERE m.storage_path IS NOT NULL
        AND NOT EXISTS (SELECT 1 FROM dvw_table_definitions d WHERE d.match_id=m.id) ORDER BY m.id""")
    targets = [dict(row) for row in cursor.fetchall()]
    conn.close()
    recovered, missing, errors = [], [], []
    for target in targets:
        try:
            content = storage.get_dvw_bytes(target["storage_path"])
            with tempfile.TemporaryDirectory() as temporary_dir:
                path = os.path.join(temporary_dir, "archived-source.dvw")
                with open(path, "wb") as stream:
                    stream.write(content)
                parsed = DVWParser(path).parse()
            db = get_db_connection()
            cur = db.cursor()
            cur.execute("SELECT 1 FROM dvw_table_definitions WHERE match_id=? LIMIT 1", (target["id"],))
            if cur.fetchone():
                db.close()
                continue
            for kind, table in (("attack_combination", parsed.get("attack_combinations", {})),
                                ("setter_call", parsed.get("setter_calls", {}))):
                cur.executemany("""INSERT INTO dvw_table_definitions
                    (match_id,table_kind,source_code,definition_hash,fields_json,raw_definition,row_ordinal)
                    VALUES(?,?,?,?,?,?,?)""",
                    [(target["id"],kind,row["code"],row["definition_hash"],json.dumps(row["fields"],ensure_ascii=False),row["raw"],row["ordinal"])
                     for row in table.get("rows",[])])
            for event in parsed.get("events", []):
                cur.execute("""UPDATE events SET combo_definition_hash=?,setter_call_code=?,setter_call_definition_hash=?
                    WHERE match_id=? AND event_index=?""", (event.get("combo_definition_hash"),event.get("setter_call_code"),
                    event.get("setter_call_definition_hash"),target["id"],event["event_index"]))
            db.commit()
            db.close()
            recovered.append({"match_id":target["id"],"attack_combinations":len(parsed.get("attack_combinations",{}).get("rows",[])),
                              "setter_calls":len(parsed.get("setter_calls",{}).get("rows",[]))})
        except FileNotFoundError:
            missing.append(target["id"])
        except Exception as error:
            logger.warning("Recupero tabelle DVW fallito per gara %s",target["id"],exc_info=True)
            errors.append({"match_id":target["id"],"error":str(error)})
    return {"recovered":recovered,"missing_archives":missing,"errors":errors}


def _normalize_calendar_team(value):
    import unicodedata
    cleaned = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "", cleaned)


@router.post("/calendar/fixtures/{fixture_id}/{side}/upload")
async def upload_fixture_scout_file(
    fixture_id: int,
    side: Literal["HOME", "AWAY"],
    file: UploadFile = File(...),
    replace_existing: bool = Form(False),
    combination_mappings: Optional[str] = Form(None),
    current_user: User = Depends(require_upload_access),
):
    import tempfile
    from src.storage_manager import StorageManager, build_storage_key

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM calendar_fixtures WHERE id = ?", (fixture_id,))
    fixture = cursor.fetchone()
    if fixture is None:
        conn.close()
        raise HTTPException(status_code=404, detail="Fixture calendario non trovata.")
    try:
        _calendar_fixture_access(fixture, current_user, side)
    except Exception:
        conn.close()
        raise
    cursor.execute("SELECT id, storage_path, COALESCE(source_match_code,match_code) AS original_code, combination_conversion_version_id FROM matches WHERE fixture_id = ? AND scout_side = ?", (fixture_id, side))
    existing = cursor.fetchone()
    conn.close()
    if existing and not replace_existing:
        raise HTTPException(status_code=409, detail={
            "code": "slot_occupied", "message": "Questo slot contiene già un file.",
            "scout_reference": scout_filename_metadata(existing["original_code"], existing["storage_path"])[1] or "—",
        })

    filename = os.path.basename(file.filename or "match.dvw")
    content = await file.read()
    file_hash = hashlib.sha256(content).hexdigest()
    with tempfile.TemporaryDirectory() as temporary_dir:
        path = os.path.join(temporary_dir, "fixture-upload.dvw")
        with open(path, "wb") as stream:
            stream.write(content)
        try:
            parsed = DVWParser(path).parse()
        except Exception as error:
            raise HTTPException(status_code=400, detail=f"File DVW non leggibile: {error}") from error

    teams = parsed.get("teams", {})
    try:
        IngestionManager.validate_formations(parsed)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    home_label, away_label = teams.get("home_name") or teams.get("home_code"), teams.get("away_name") or teams.get("away_code")
    expected_names = {_normalize_calendar_team(fixture["home_name"]), _normalize_calendar_team(fixture["away_name"])}
    parsed_names = {_normalize_calendar_team(home_label), _normalize_calendar_team(away_label)}
    expected_ids = {fixture["home_team_id"], fixture["away_team_id"]} - {None}
    conn = get_db_connection()
    cursor = conn.cursor()
    code_ids = {}
    for key in ("home_code", "away_code"):
        code = teams.get(key)
        if code:
            cursor.execute("SELECT id FROM teams WHERE code = ?", (code,))
            found = cursor.fetchone()
            if found:
                code_ids[code] = found["id"]
    conn.close()
    parsed_ids = [code_ids.get(teams.get("home_code")), code_ids.get(teams.get("away_code"))]
    ids_match = len(expected_ids) == 2 and all(value in expected_ids for value in parsed_ids)
    names_match = all(parsed_names) and parsed_names == expected_names
    if expected_ids and not ids_match and not names_match:
        raise HTTPException(status_code=409, detail={
            "code": "fixture_teams_mismatch",
            "message": f"Le squadre nel DVW ({home_label} - {away_label}) non corrispondono alla fixture ({fixture['home_name']} - {fixture['away_name']}).",
        })

    from src.combination_conversion import prepare_conversion, preview_conversion
    conn = get_db_connection()
    conversion_preview = preview_conversion(conn, filename, parsed)
    conn.close()
    try:
        prepare_conversion(parsed, conversion_preview, combination_mappings)
    except ValueError as error:
        if str(error) == "combination_reference_missing":
            raise HTTPException(status_code=409, detail={"code": "combination_reference_missing", "message": "Carica prima il DVW di riferimento delle combinazioni (operazione riservata ad ADMIN)."}) from error
        raise HTTPException(status_code=409, detail={"code": "combination_mapping_required", "message": str(error), "conversion": conversion_preview}) from error
    if parsed.get("combination_conversion"):
        parsed["combination_conversion"]["confirmed_by"] = current_user.id

    resolved_ids = None
    if len(expected_ids) == 2:
        # Preserve the order used by the DVW, including away-first scouts.
        if ids_match:
            resolved_ids = tuple(parsed_ids)
        elif names_match:
            resolved_ids = (fixture["home_team_id"], fixture["away_team_id"]) if _normalize_calendar_team(home_label) == _normalize_calendar_team(fixture["home_name"]) else (fixture["away_team_id"], fixture["home_team_id"])

    season, category, group, round_number = fixture["season"], fixture["category_code"], fixture["group_code"], fixture["round_number"]
    match_code = os.path.splitext(filename)[0]
    parsed.setdefault("match_info", {})["match_code"] = match_code
    scope = build_storage_key(season, category, group, round_number, filename).rsplit("/", 2)[0]
    storage = StorageManager()
    old_storage_path = existing["storage_path"] if existing else None
    backup_path = None
    if old_storage_path:
        try:
            old_bytes = storage.get_dvw_bytes(old_storage_path)
            old_name = os.path.basename(old_storage_path)
            old_folder = os.path.dirname(old_storage_path).replace("\\", "/")
            backup_name = f"{datetime.utcnow().strftime('%Y%m%d_%H%M%S_%f')}__{old_name}"
            backup_path, old_hash = storage.save_dvw(old_bytes, backup_name, season=f"backups/{old_folder}")
            conn = get_db_connection()
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO scout_file_revisions
                    (match_id, fixture_id, scout_side, original_filename, storage_path, file_hash, combination_conversion_version_id, archived_by)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (existing["id"], fixture_id, side, old_name, backup_path, old_hash,
                  existing["combination_conversion_version_id"], current_user.id))
            conn.commit()
            conn.close()
        except Exception as error:
            raise HTTPException(status_code=500, detail=f"Backup del file corrente non riuscito: {error}") from error

    stored_at = datetime.utcnow().strftime("%Y%m%d_%H%M%S_%f")
    def save_file(cursor, match_id, separate_file):
        stored_name = f"fixture{fixture_id}_{side}_{stored_at}_{match_code[:100]}__{match_id}.dvw"
        storage_path, _ = storage.save_dvw(
            content, stored_name, campionato=season, categoria=category,
            girone=group, giornata=round_number,
        )
        cursor.execute("UPDATE matches SET storage_path = ?, file_hash = ? WHERE id = ?",
                       (storage_path, file_hash, match_id))
        return storage_path

    try:
        result = IngestionManager().ingest_dvw(
            parsed, audit_scope=scope, giornata=round_number, roster_policy="skip",
            replace_match_id=existing["id"] if existing else None,
            fixture_id=fixture_id, scout_side=side, resolved_team_ids=resolved_ids,
            defer_validation=True, file_hash=file_hash, save_file=save_file,
        )
    except Exception as error:
        logger.exception("Import fixture %s/%s non riuscito", fixture_id, side)
        raise HTTPException(status_code=500, detail=f"Importazione non riuscita: {error}") from error
    try:
        storage.backup_database_to_storage()
    except Exception:
        logger.warning("Backup database non riuscito dopo import fixture %s", fixture_id, exc_info=True)
    return {**result, "file_hash": file_hash, "backup_path": backup_path, "analysis_status": "PENDING"}

@router.get("/matches/{match_id}")
def get_match_detail(match_id: int, current_user: User = Depends(verify_match_access)):
    conn = get_db_connection()
    c = conn.cursor()
    c.execute("""
        SELECT 
            m.id, COALESCE(m.source_match_code, m.match_code) AS match_code, m.scheduled_date, m.file_hash,
            ht.code as home_code, ht.name as home_name,
            at.code as away_code, at.name as away_name
        FROM matches m
        LEFT JOIN teams ht ON m.home_team_id = ht.id
        LEFT JOIN teams at ON m.away_team_id = at.id
        WHERE m.id = ?
    """, (match_id,))
    match_row = c.fetchone()
    if not match_row:
        conn.close()
        raise HTTPException(status_code=404, detail=f"Match con ID {match_id} non trovato.")

    # Sets
    c.execute("""
        SELECT id, set_number, home_score, away_score, duration_minutes, winning_team
        FROM match_sets
        WHERE match_id = ? AND home_score IS NOT NULL AND away_score IS NOT NULL
        ORDER BY set_number
    """, (match_id,))
    sets = [dict(r) for r in c.fetchall()]

    # Atlete Casa
    c.execute("""
        SELECT p.id, p.code, p.first_name, p.last_name, tp.shirt_number, r.code as role_code, r.name as role_name
        FROM matches m
        JOIN team_players tp ON tp.team_id = m.home_team_id
        JOIN players p ON tp.player_id = p.id
        LEFT JOIN roles r ON p.role_id = r.id
        WHERE m.id = ?
        ORDER BY tp.shirt_number
    """, (match_id,))
    players_home = [dict(r) for r in c.fetchall()]

    # Atlete Ospite
    c.execute("""
        SELECT p.id, p.code, p.first_name, p.last_name, tp.shirt_number, r.code as role_code, r.name as role_name
        FROM matches m
        JOIN team_players tp ON tp.team_id = m.away_team_id
        JOIN players p ON tp.player_id = p.id
        LEFT JOIN roles r ON p.role_id = r.id
        WHERE m.id = ?
        ORDER BY tp.shirt_number
    """, (match_id,))
    players_away = [dict(r) for r in c.fetchall()]

    c.execute("""
        SELECT s.team_side, p.id, s.player_code AS code, s.first_name, s.last_name, s.shirt_number,
               CASE WHEN s.is_libero = 1 THEN 'L' ELSE COALESCE(r.code, s.role_code) END AS role_code,
               CASE WHEN s.is_libero = 1 THEN 'Libero' ELSE r.name END AS role_name
        FROM match_roster_players s
        LEFT JOIN players p ON p.code = s.player_code
        LEFT JOIN roles r ON s.role_code = r.dv_role_code OR s.role_code = r.code
        WHERE s.match_id = ?
        ORDER BY s.shirt_number
    """, (match_id,))
    roster = [dict(row) for row in c.fetchall()]
    if roster:
        players_home = [row for row in roster if row["team_side"] == "*"] or players_home
        players_away = [row for row in roster if row["team_side"] == "a"] or players_away

    conn.close()
    return {
        "match": dict(match_row),
        "sets": sets,
        "players_home": players_home,
        "players_visiting": players_away
    }

@router.delete("/matches/{match_id}")
def delete_match(match_id: int, current_user: User = Depends(require_admin)):
    conn = get_db_connection()
    c = conn.cursor()
    c.execute("SELECT id, storage_path FROM matches WHERE id = ?", (match_id,))
    row = c.fetchone()
    if not row:
        conn.close()
        raise HTTPException(status_code=404, detail=f"Partita con ID {match_id} non trovata.")

    storage_path = row["storage_path"]

    # Cascading deletes
    c.execute("DELETE FROM actions WHERE match_id = ?", (match_id,))
    c.execute("DELETE FROM rotations WHERE match_id = ?", (match_id,))
    c.execute("DELETE FROM events WHERE match_id = ?", (match_id,))
    c.execute("DELETE FROM validation_logs WHERE match_id = ?", (match_id,))
    c.execute("DELETE FROM match_sets WHERE match_id = ?", (match_id,))
    c.execute("DELETE FROM matches WHERE id = ?", (match_id,))
    conn.commit()
    conn.close()

    try:
        from src.storage_manager import StorageManager
        sm = StorageManager()
        if storage_path:
            sm.delete_dvw(storage_path)
        sm.backup_database_to_storage()
    except Exception:
        pass

    return {"status": "SUCCESS", "deleted_match_id": match_id}

@router.get("/matches/{match_id}/events")
def get_match_events(
    match_id: int,
    set_number: Optional[int] = Query(None, description="Filtra per numero di set"),
    only_errors: bool = Query(False, description="Filtra solo eventi con anomalie"),
    limit: int = Query(2500, ge=1, le=5000),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(verify_match_access)
):
    conn = get_db_connection()
    c = conn.cursor()

    query = """
        SELECT 
            e.id, e.set_id, ms.set_number, e.event_index, e.team_code, e.shirt_number,
            e.skill, e.skill_type, e.evaluation, e.combo_code, e.combo_destination_code,
            e.combo_definition_hash, e.setter_call_code, e.setter_call_definition_hash, e.target_attacker,
            e.start_zone, e.end_zone, e.end_subzone, e.extended_code, e.video_frame,
            e.video_file_number, e.scout_entry_time,
            e.home_setter_pos, e.away_setter_pos,
            e.home_pos1, e.home_pos2, e.home_pos3, e.home_pos4, e.home_pos5, e.home_pos6,
            e.away_pos1, e.away_pos2, e.away_pos3, e.away_pos4, e.away_pos5, e.away_pos6,
            e.is_valid, e.error_note
        FROM events e
        JOIN match_sets ms ON e.set_id = ms.id
        WHERE e.match_id = ?
    """
    params = [match_id]

    if set_number is not None:
        query += " AND (ms.set_number = ? OR UPPER(e.extended_code) = UPPER(?) OR UPPER(e.extended_code) = UPPER(?))"
        params.extend([set_number, f"**{set_number}set", f"**{set_number}"])

    if only_errors:
        query += " AND (e.is_valid = 0 OR e.error_note IS NOT NULL)"

    query += " ORDER BY e.event_index LIMIT ? OFFSET ?"
    params.extend([limit, offset])

    c.execute(query, params)
    events = []
    event_rows = c.fetchall()
    c.execute("SELECT table_kind,source_code,definition_hash,fields_json,raw_definition FROM dvw_table_definitions WHERE match_id=?", (match_id,))
    table_definitions = {}
    for definition in c.fetchall():
        table_definitions.setdefault((definition["table_kind"], definition["source_code"]), []).append({
            "definition_hash": definition["definition_hash"], "fields": json.loads(definition["fields_json"]),
            "raw_definition": definition["raw_definition"]})
    last_home_lineup = [None] * 6
    last_away_lineup = [None] * 6
    last_home_setter_pos = None
    last_away_setter_pos = None

    for r in event_rows:
        d = dict(r)
        end_marker = re.fullmatch(r"\*\*(\d+)(?:SET)?", d.get("extended_code") or "", re.IGNORECASE)
        if end_marker:
            d["set_number"] = int(end_marker.group(1))
        h_lineup = [d.pop(f"home_pos{i}") for i in range(1, 7)]
        a_lineup = [d.pop(f"away_pos{i}") for i in range(1, 7)]

        if any(x is not None for x in h_lineup):
            last_home_lineup = h_lineup
        if any(x is not None for x in a_lineup):
            last_away_lineup = a_lineup
        if d.get("home_setter_pos") is not None:
            last_home_setter_pos = d["home_setter_pos"]
        if d.get("away_setter_pos") is not None:
            last_away_setter_pos = d["away_setter_pos"]

        d["home_lineup"] = list(last_home_lineup)
        d["away_lineup"] = list(last_away_lineup)
        d["combo_source_definitions"] = table_definitions.get(("attack_combination", d.get("combo_code")), [])
        d["setter_call_source_definitions"] = table_definitions.get(("setter_call", d.get("setter_call_code")), [])
        if d.get("home_setter_pos") is None and last_home_setter_pos is not None:
            d["home_setter_pos"] = last_home_setter_pos
        if d.get("away_setter_pos") is None and last_away_setter_pos is not None:
            d["away_setter_pos"] = last_away_setter_pos

        events.append(d)

    conn.close()
    return events


def _timecode_alignment_settings() -> Dict[str, bool]:
    settings = dict(DEFAULT_ALIGNMENT_SETTINGS)
    try:
        with open(DEFAULT_CONFIG_PATH, "r", encoding="utf-8") as stream:
            config = json.load(stream)
        settings.update({key: bool(value) for key, value in config.get("timecode_alignment", {}).items()
                         if key in DEFAULT_ALIGNMENT_SETTINGS})
    except (OSError, ValueError, TypeError):
        pass
    return settings


def _save_timecode_alignment_settings(settings: TimecodeAlignmentSettings) -> Dict[str, bool]:
    path = DEFAULT_CONFIG_PATH
    try:
        with open(path, "r", encoding="utf-8") as stream:
            config = json.load(stream)
    except (OSError, ValueError):
        config = {}
    normalized = settings.model_dump()
    config["timecode_alignment"] = normalized
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=os.path.dirname(path) or ".",
                                         prefix=".config-", suffix=".tmp", delete=False) as stream:
            temporary_path = stream.name
            json.dump(config, stream, indent=2, ensure_ascii=False)
            stream.write("\n")
        os.replace(temporary_path, path)
    except Exception:
        if temporary_path and os.path.exists(temporary_path):
            os.remove(temporary_path)
        raise
    return normalized


def _get_match_dvw_source(match_id: int) -> tuple[str, str]:
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT COALESCE(source_match_code, match_code) AS match_code, storage_path FROM matches WHERE id = ?", (match_id,))
    match = cursor.fetchone()
    conn.close()
    if not match:
        raise HTTPException(status_code=404, detail="Gara importata non trovata.")
    if not match["storage_path"]:
        raise HTTPException(status_code=404, detail="Il file DVW sorgente non è disponibile per questa gara.")
    return match["match_code"], match["storage_path"]


def _load_match_alignment(match_id: int) -> tuple[str, str, bytes, Dict[str, Any]]:
    match_code, source_path = _get_match_dvw_source(match_id)
    from src.storage_manager import StorageManager
    try:
        source_bytes = StorageManager().get_dvw_bytes(source_path)
    except FileNotFoundError as error:
        raise HTTPException(status_code=404, detail="File DVW sorgente non trovato nello storage.") from error
    analysis = analyze_alignment(source_bytes, _timecode_alignment_settings())
    return match_code, source_path, source_bytes, analysis


def _scout_reference_for_match(match_id: int) -> str:
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT COALESCE(source_match_code, match_code),storage_path FROM matches WHERE id=?", (match_id,))
        row = cursor.fetchone()
        _, reference = scout_filename_metadata(row[0] if row else "", row[1] if row else None)
        return reference or "—"
    finally:
        conn.close()


@router.get("/timecode-alignment/settings")
def get_timecode_alignment_settings(current_user: User = Depends(get_current_user)):
    if current_user.role not in ("ADMIN", "SUPER_SCOUT"):
        raise HTTPException(status_code=403, detail="Impostazioni riservate ad ADMIN e SUPER SCOUT.")
    return _timecode_alignment_settings()


@router.put("/timecode-alignment/settings")
def update_timecode_alignment_settings(
    settings: TimecodeAlignmentSettings,
    current_user: User = Depends(get_current_user),
):
    if current_user.role != "ADMIN":
        raise HTTPException(status_code=403, detail="Solo ADMIN può modificare le regole globali di allineamento.")
    return _save_timecode_alignment_settings(settings)


@router.get("/matches/{match_id}/timecode-alignment")
def preview_timecode_alignment(
    match_id: int,
    current_user: User = Depends(verify_timecode_alignment_access),
):
    match_code, source_path, source_bytes, analysis = _load_match_alignment(match_id)
    from src.storage_manager import StorageManager
    storage = StorageManager()
    expected_output = rewrite_dvw_timecodes(source_bytes, analysis["changed_timecodes"])
    try:
        stored_output = storage.get_aligned_dvw_bytes(source_path)
        output_exists = stored_output == expected_output
    except FileNotFoundError:
        output_exists = False
    return {
        "match_id": match_id,
        "match_code": match_code,
        "scout_author": _scout_reference_for_match(match_id),
        "rows": analysis["rows"],
        "has_aligned_file": output_exists,
    }


@router.post("/matches/{match_id}/timecode-alignment")
def apply_timecode_alignment(
    match_id: int,
    current_user: User = Depends(verify_timecode_alignment_access),
):
    _, source_path, source_bytes, analysis = _load_match_alignment(match_id)
    from src.storage_manager import StorageManager
    storage = StorageManager()
    aligned_bytes = rewrite_dvw_timecodes(source_bytes, analysis["changed_timecodes"])
    output_key = storage.save_aligned_dvw(source_path, aligned_bytes)

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT event_index, video_frame FROM events WHERE match_id = ?", (match_id,))
    current_frames = {int(row["event_index"]): row["video_frame"] for row in cursor.fetchall()}
    if set(current_frames) != set(analysis["new_timecodes"]):
        conn.close()
        raise HTTPException(status_code=409, detail="Gli eventi nel database non corrispondono al file DVW sorgente; nessuna modifica applicata.")
    updates = [
        (video_frame, match_id, event_index)
        for event_index, video_frame in analysis["new_timecodes"].items()
        if event_index in current_frames and current_frames[event_index] != video_frame
    ]
    if updates:
        cursor.executemany("UPDATE events SET video_frame = ? WHERE match_id = ? AND event_index = ?", updates)
    updated = len(updates)
    conn.commit()
    conn.close()
    try:
        storage.backup_database_to_storage()
    except Exception:
        logger.warning("Backup database non riuscito dopo l'allineamento timecode della gara %s", match_id, exc_info=True)

    return {
        "status": "SUCCESS",
        "updated_events": updated,
        "scout_author": _scout_reference_for_match(match_id),
        "download_url": f"/api/matches/{match_id}/timecode-alignment/download",
    }


@router.get("/matches/{match_id}/timecode-alignment/download")
def download_aligned_dvw(
    match_id: int,
    current_user: User = Depends(verify_timecode_alignment_access),
):
    _, source_path, source_bytes, analysis = _load_match_alignment(match_id)
    from src.storage_manager import StorageManager
    try:
        content = StorageManager().get_aligned_dvw_bytes(source_path)
    except FileNotFoundError as error:
        raise HTTPException(status_code=404, detail="Il file DVW allineato non è ancora stato generato.") from error
    if content != rewrite_dvw_timecodes(source_bytes, analysis["changed_timecodes"]):
        raise HTTPException(status_code=409, detail="Le regole o la gara sono cambiate. Rigenera il DVW allineato.")
    original_name = os.path.basename(source_path)
    stem, extension = os.path.splitext(original_name)
    filename = f"{stem}_allineato{extension or '.dvw'}"
    headers = {"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"}
    return StreamingResponse(io.BytesIO(content), media_type="application/octet-stream", headers=headers)

@router.get("/matches/{match_id}/logs")
def get_match_logs(match_id: int, current_user: User = Depends(verify_match_access)):
    conn = get_db_connection()
    c = conn.cursor()
    c.execute("""
        SELECT id, match_id, file_name, line_number, raw_code, parsed_status, error_summary, validated_at, validation_source
        FROM validation_logs
        WHERE match_id = ?
        ORDER BY line_number ASC, id ASC
    """, (match_id,))
    rows = [dict(r) for r in c.fetchall()]
    conn.close()
    return rows

def _audit_dvw(content, filename, path, campionato, categoria, girone, giornata, roster_policy, create_new,
               replace_match_id=None, combination_mappings=None, user_id=None):
    from src.storage_manager import StorageManager, build_storage_key

    parsed = DVWParser(path).parse()
    match_code = os.path.splitext(filename)[0]
    match_info = parsed.setdefault("match_info", {})
    match_info["match_code"] = match_code
    from src.combination_conversion import prepare_conversion, preview_conversion
    conn = get_db_connection()
    conversion_preview = preview_conversion(conn, filename, parsed)
    conn.close()
    try:
        prepare_conversion(parsed, conversion_preview, combination_mappings)
    except ValueError as error:
        if str(error) == "combination_reference_missing":
            raise HTTPException(status_code=409, detail={"code": "combination_reference_missing", "message": "Carica prima il DVW di riferimento delle combinazioni (operazione riservata ad ADMIN)."}) from error
        raise HTTPException(status_code=409, detail={"code": "combination_mapping_required", "message": str(error), "conversion": conversion_preview}) from error
    if parsed.get("combination_conversion"):
        parsed["combination_conversion"]["confirmed_by"] = user_id
    filename_round, _ = scout_filename_metadata(match_code)
    old_storage_path = None
    if replace_match_id is not None:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT storage_path FROM matches WHERE id = ?", (replace_match_id,))
        target_match = cursor.fetchone()
        conn.close()
        if target_match is None:
            raise HTTPException(status_code=404, detail=f"Gara #{replace_match_id} non trovata.")
        old_storage_path = target_match["storage_path"]
    try:
        round_number = int(giornata) if replace_match_id is not None and giornata is not None else (
            filename_round if filename_round is not None else int(giornata or 1)
        )
    except ValueError:
        raise HTTPException(status_code=400, detail="Giornata non valida")
    if round_number < 1:
        raise HTTPException(status_code=400, detail="Giornata non valida")
    season = campionato or match_info.get("season") or "2026-2027"
    category = categoria or "B1F"
    group = girone or "B"
    scope = build_storage_key(season, category, group, round_number, filename).rsplit("/", 2)[0]
    file_hash = hashlib.sha256(content).hexdigest()
    storage = StorageManager()

    def save_file(cursor, match_id, separate_file):
        if not separate_file:
            proposed_path = build_storage_key(season, category, group, round_number, filename)
            cursor.execute("SELECT 1 FROM matches WHERE storage_path = ? LIMIT 1", (proposed_path,))
            separate_file = bool(cursor.fetchone()) or os.path.exists(os.path.join(storage.base_dir, proposed_path))
        stored_name = f"{match_code[:160]}__{match_id}.dvw" if separate_file else filename
        storage_path, _ = storage.save_dvw(
            content, stored_name, campionato=season, categoria=category, girone=group, giornata=round_number
        )
        return storage_path

    try:
        result = IngestionManager().ingest_dvw(
            parsed, audit_scope=scope, giornata=round_number,
            roster_policy=roster_policy, create_new=create_new, replace_match_id=replace_match_id,
            file_hash=file_hash, save_file=save_file
        )
    except UnknownRoster as error:
        raise HTTPException(status_code=409, detail={"code": "unknown_rosters", "teams": error.teams}) from error
    except DuplicateMatch as error:
        raise HTTPException(status_code=409, detail={
            "code": "duplicate_match",
            "message": "Esiste già una gara con le stesse squadre, giornata, girone e categoria.",
            "incoming": error.incoming,
            "matches": [{key: value for key, value in match.items() if key != "internal_code"}
                        for match in error.matches],
        }) from error

    match_id = result["match_id"]
    state_result = MatchStateEngine(match_id=match_id).process_match()
    if old_storage_path and old_storage_path != result.get("storage_path"):
        try:
            storage.delete_dvw(old_storage_path)
        except Exception:
            logger.warning("File DVW precedente non eliminato dopo il ricaricamento della gara %s", match_id, exc_info=True)
    try:
        storage.backup_database_to_storage()
    except Exception:
        logger.warning("Backup database non riuscito dopo l'import della rilevazione %s", match_id, exc_info=True)
    return {
        **result,
        "file_hash": file_hash,
        "state_issues_count": state_result["validation_issues_count"],
        "rotations_created": state_result["rotations_created"],
        "actions_created": state_result["actions_created"],
    }


@router.post("/audit/upload")
async def audit_upload(
    file: UploadFile = File(...),
    campionato: Optional[str] = Form(None),
    categoria: Optional[str] = Form(None),
    girone: Optional[str] = Form(None),
    giornata: Optional[str] = Form(None),
    create_new: bool = Form(False),
    roster_policy: Literal["ask", "add", "skip"] = Form("ask"),
    combination_mappings: Optional[str] = Form(None),
    current_user: User = Depends(require_upload_access)
):
    import tempfile
    filename = os.path.basename(file.filename or "match.dvw")
    content = await file.read()
    with tempfile.TemporaryDirectory() as temporary_dir:
        path = os.path.join(temporary_dir, "upload.dvw")
        with open(path, "wb") as stream:
            stream.write(content)
        try:
            if current_user.role == "SUPER_SCOUT":
                parsed = DVWParser(path).parse()
                match_teams = parsed.get("teams", {})
                team_codes = {match_teams.get(f"{side}_code") for side in ("home", "away")}
                team_codes.discard(None)
                conn = get_db_connection()
                cursor = conn.cursor()
                if team_codes:
                    placeholders = ",".join("?" for _ in team_codes)
                    cursor.execute(f"SELECT id FROM teams WHERE code IN ({placeholders})", list(team_codes))
                    match_team_ids = {row["id"] for row in cursor.fetchall()}
                else:
                    match_team_ids = set()
                conn.close()
                if not match_team_ids.intersection(current_user.team_ids):
                    raise HTTPException(
                        status_code=403,
                        detail="Puoi caricare solo gare che coinvolgono almeno una squadra assegnata al tuo profilo."
                    )
            return _audit_dvw(content, filename, path, campionato, categoria, girone, giornata,
                              roster_policy, create_new, combination_mappings=combination_mappings, user_id=current_user.id)
        except HTTPException:
            raise
        except Exception as error:
            raise HTTPException(status_code=500, detail=f"Errore durante l'audit del file caricato: {error}") from error


@router.post("/admin/matches/{match_id}/reload")
async def reload_match_file(
    match_id: int,
    file: UploadFile = File(...),
    roster_policy: Literal["ask", "add", "skip"] = Form("ask"),
    combination_mappings: Optional[str] = Form(None),
    current_user: User = Depends(require_admin)
):
    import tempfile
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT giornata, audit_scope, storage_path FROM matches WHERE id = ?", (match_id,))
    target = cursor.fetchone()
    conn.close()
    if target is None:
        raise HTTPException(status_code=404, detail=f"Gara #{match_id} non trovata.")

    scope = (target["audit_scope"] or "").replace("\\", "/")
    stored_path = (target["storage_path"] or "").replace("\\", "/")
    parts = [part for part in (scope or "/".join(stored_path.split("/")[:-2])).split("/") if part]
    season = parts[0] if len(parts) >= 3 else None
    category = parts[1] if len(parts) >= 3 else None
    group = parts[2] if len(parts) >= 3 else None
    round_number = target["giornata"]
    if round_number is None and len(stored_path.split("/")) >= 5:
        round_number = stored_path.split("/")[-2]

    filename = os.path.basename(file.filename or "match.dvw")
    content = await file.read()
    with tempfile.TemporaryDirectory() as temporary_dir:
        path = os.path.join(temporary_dir, "reload.dvw")
        with open(path, "wb") as stream:
            stream.write(content)
        try:
            return _audit_dvw(content, filename, path, season, category, group, round_number,
                              roster_policy, False, replace_match_id=match_id, combination_mappings=combination_mappings, user_id=current_user.id)
        except HTTPException:
            raise
        except Exception as error:
            raise HTTPException(status_code=500, detail=f"Errore durante il ricaricamento della gara: {error}") from error


@router.post("/audit/file")
def audit_file(payload: AuditFileRequest, current_user: User = Depends(require_admin)):
    path = payload.file_path.strip().strip('"')
    if not os.path.isfile(path):
        raise HTTPException(status_code=400, detail=f"File non trovato sul filesystem: {path}")
    try:
        with open(path, "rb") as stream:
            return _audit_dvw(stream.read(), os.path.basename(path), path, payload.campionato,
                              payload.categoria, payload.girone, payload.giornata,
                          payload.roster_policy, payload.create_new,
                          combination_mappings=payload.combination_mappings, user_id=current_user.id)
    except HTTPException:
        raise
    except Exception as error:
        raise HTTPException(status_code=500, detail=f"Errore durante l'audit del file: {error}") from error


@router.post("/rosters/sync")
def sync_rosters(payload: Optional[RosterSyncRequest] = None, current_user: User = Depends(require_admin)):
    try:
        mgr = RosterManager()
        if payload and payload.download:
            if payload.team_code:
                downloads = [(payload.team_code, mgr.download_roster_for_team(payload.team_code))]
            else:
                downloads = mgr.download_all_rosters()
            results = []
            for team_code, download in downloads:
                if download["status"] != "SUCCESS":
                    results.append(download)
                    continue
                synced = mgr.sync_roster_file_to_db(team_code)
                results.append({**synced, "backup_created": download.get("backup_created", False)})
            return {"status": "SUCCESS", "results": results}
        if payload and payload.team_code:
            res = mgr.sync_roster_file_to_db(payload.team_code)
            return {"status": "SUCCESS", "results": [res]}
        else:
            results = mgr.sync_all_rosters_to_db()
            return {"status": "SUCCESS", "results": results}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Errore sincronizzazione roster: {str(e)}")
