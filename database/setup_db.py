import sys
import os
import sqlite3
from typing import Optional

# Assicura che la radice del repository sia sempre in sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.db import get_sqlite_path
DB_PATH = get_sqlite_path()

SCHEMA_DDL = """
PRAGMA foreign_keys = ON;

-- 1. Tabella dei Campionati (es. 2026/2027)
CREATE TABLE IF NOT EXISTS championships (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT UNIQUE NOT NULL,       -- es. "2026-2027"
    name TEXT NOT NULL               -- es. "Campionato Serie B1 Femminile"
);

-- 2. Tabella dei Gironi (es. Girone B)
CREATE TABLE IF NOT EXISTS groups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    championship_id INTEGER NOT NULL,
    code TEXT NOT NULL,              -- es. "A", "B", "C", "D"
    name TEXT,                       -- es. "Girone B B1 Femminile"
    FOREIGN KEY (championship_id) REFERENCES championships(id) ON DELETE CASCADE
);

-- 3. Tabella delle Squadre
CREATE TABLE IF NOT EXISTS teams (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT UNIQUE NOT NULL,       -- Codice identificativo nel file scout (es. VIC26)
    name TEXT NOT NULL,              -- Nome completo della società
    homestadium TEXT,
    group_id INTEGER,                -- A quale girone appartiene la squadra
    roster_code TEXT,                -- Codice per il download del file .sq (es. "2761")
    FOREIGN KEY (group_id) REFERENCES groups(id) ON DELETE SET NULL
);

-- 4. Tabella dei Ruoli (con codice Data Volley nativo)
CREATE TABLE IF NOT EXISTS roles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT UNIQUE NOT NULL,       -- es. "P", "S", "C", "O", "L"
    name TEXT NOT NULL,              -- es. "Palleggiatore", "Schiacciatore", ecc.
    dv_role_code TEXT UNIQUE         -- Codice numerico Data Volley .sq (es. "1", "2", "3", "4", "5")
);

-- 5. Tabella delle Atlete (Roster generale)
CREATE TABLE IF NOT EXISTS players (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT UNIQUE NOT NULL,       -- Codice identificativo atlete nello scout o federale
    first_name TEXT NOT NULL,
    last_name TEXT NOT NULL,
    birth_year INTEGER,
    role_id INTEGER,
    FOREIGN KEY (role_id) REFERENCES roles(id) ON DELETE SET NULL
);

-- 6. Tabella di Relazione Squadra-Atleta (Roster con storico trasferimenti)
CREATE TABLE IF NOT EXISTS team_players (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    team_id INTEGER NOT NULL,
    player_id INTEGER NOT NULL,
    shirt_number INTEGER,            -- Numero di maglia in quella squadra
    valid_from TEXT,                 -- Data inizio validità tesseramento (YYYY-MM-DD)
    valid_to TEXT,                   -- Data fine validità (NULL se ancora attiva)
    FOREIGN KEY (team_id) REFERENCES teams(id) ON DELETE CASCADE,
    FOREIGN KEY (player_id) REFERENCES players(id) ON DELETE CASCADE
);

-- Fixture del calendario: indipendenti dai file scout importati.
CREATE TABLE IF NOT EXISTS calendar_fixtures (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    season TEXT NOT NULL,
    category_code TEXT NOT NULL,
    group_code TEXT NOT NULL,
    external_match_id TEXT NOT NULL,
    round_number INTEGER NOT NULL,
    home_team_id INTEGER,
    away_team_id INTEGER,
    home_external_id TEXT,
    away_external_id TEXT,
    home_name TEXT NOT NULL,
    away_name TEXT NOT NULL,
    scheduled_date TEXT,
    source_url TEXT NOT NULL,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (home_team_id) REFERENCES teams(id) ON DELETE SET NULL,
    FOREIGN KEY (away_team_id) REFERENCES teams(id) ON DELETE SET NULL,
    UNIQUE(season, category_code, group_code, external_match_id)
);
CREATE INDEX IF NOT EXISTS idx_calendar_fixtures_round
    ON calendar_fixtures(season, category_code, group_code, round_number);

-- 7. Tabella delle Partite / Calendario
CREATE TABLE IF NOT EXISTS matches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id INTEGER,                -- Riferimento al girone di appartenenza
    match_code TEXT UNIQUE,          -- Codice file match DataVolley
    giornata INTEGER,                -- Numero della giornata (es. 1, 2, ...)
    home_team_id INTEGER NOT NULL,
    away_team_id INTEGER NOT NULL,
    scheduled_date TEXT,
    status TEXT DEFAULT 'PENDING',   -- PENDING, VALIDATED, ERROR
    storage_path TEXT,               -- Percorso relativo nello storage gestito o key cloud
    file_hash TEXT,                  -- Hash MD5/SHA-256 del file DVW per verifica integrità
    scout_hash TEXT,                 -- Hash delle sole righe della sezione 3SCOUT
    home_sets_won INTEGER DEFAULT 0,
    away_sets_won INTEGER DEFAULT 0,
    final_score TEXT DEFAULT '0 - 0',
    set_scores TEXT DEFAULT '',
    sets_count INTEGER DEFAULT 0,
    events_count INTEGER DEFAULT 0,
    logs_count INTEGER DEFAULT 0,
    scout_author TEXT,
    fixture_id INTEGER REFERENCES calendar_fixtures(id) ON DELETE SET NULL,
    scout_side TEXT CHECK(scout_side IN ('HOME', 'AWAY')),
    combination_conversion_version_id INTEGER,
    FOREIGN KEY (group_id) REFERENCES groups(id) ON DELETE SET NULL,
    FOREIGN KEY (home_team_id) REFERENCES teams(id) ON DELETE CASCADE,
    FOREIGN KEY (away_team_id) REFERENCES teams(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS scout_file_revisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    match_id INTEGER NOT NULL REFERENCES matches(id) ON DELETE CASCADE,
    fixture_id INTEGER NOT NULL REFERENCES calendar_fixtures(id) ON DELETE CASCADE,
    scout_side TEXT NOT NULL CHECK(scout_side IN ('HOME', 'AWAY')),
    original_filename TEXT NOT NULL,
    storage_path TEXT NOT NULL,
    file_hash TEXT,
    combination_conversion_version_id INTEGER,
    archived_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    archived_by INTEGER REFERENCES users(id) ON DELETE SET NULL
);

-- Atlete, maglie e ruoli dichiarati nel referto della rilevazione
CREATE TABLE IF NOT EXISTS match_roster_players (
    match_id INTEGER NOT NULL REFERENCES matches(id) ON DELETE CASCADE,
    team_side TEXT NOT NULL,
    shirt_number INTEGER NOT NULL,
    player_code TEXT,
    first_name TEXT NOT NULL,
    last_name TEXT NOT NULL,
    role_code TEXT,
    is_libero INTEGER NOT NULL,
    PRIMARY KEY (match_id, team_side, shirt_number)
);

-- 8. Tabella dei Set disputati
CREATE TABLE IF NOT EXISTS match_sets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    match_id INTEGER NOT NULL,
    set_number INTEGER NOT NULL,     -- 1, 2, 3, 4, 5
    home_score INTEGER DEFAULT 0,
    away_score INTEGER DEFAULT 0,
    duration_minutes INTEGER,        -- Durata del set in minuti
    first_serve_team CHAR(1),        -- '*' (Home) o 'a' (Away)
    winning_team CHAR(1),            -- '*' (Home) o 'a' (Away)
    FOREIGN KEY (match_id) REFERENCES matches(id) ON DELETE CASCADE,
    UNIQUE(match_id, set_number)
);

-- 9. Tabella delle Azioni / Rally
CREATE TABLE IF NOT EXISTS actions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    match_id INTEGER NOT NULL,
    set_id INTEGER NOT NULL,
    azione_index INTEGER NOT NULL,
    serving_team CHAR(1) NOT NULL,
    winning_team CHAR(1),
    score_home_before INTEGER,
    score_away_before INTEGER,
    score_home_after INTEGER,
    score_away_after INTEGER,
    FOREIGN KEY (match_id) REFERENCES matches(id) ON DELETE CASCADE,
    FOREIGN KEY (set_id) REFERENCES match_sets(id) ON DELETE CASCADE
);

-- 10. Tabella Rotations (Fotografia schieramento in campo per validazione semantica)
CREATE TABLE IF NOT EXISTS rotations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    match_id INTEGER NOT NULL,
    set_id INTEGER NOT NULL,
    event_id INTEGER,
    serving_team CHAR(1),            -- '*' (Home) o 'a' (Away)
    home_setter_pos INTEGER,         -- Posizione palleggiatore Home (1-6)
    away_setter_pos INTEGER,         -- Posizione palleggiatore Away (1-6)
    home_pos1 INTEGER, home_pos2 INTEGER, home_pos3 INTEGER,
    home_pos4 INTEGER, home_pos5 INTEGER, home_pos6 INTEGER,
    away_pos1 INTEGER, away_pos2 INTEGER, away_pos3 INTEGER,
    away_pos4 INTEGER, away_pos5 INTEGER, away_pos6 INTEGER,
    home_libero INTEGER, away_libero INTEGER,
    home_libero_pos INTEGER,         -- Zona occupata dal libero Home (es. 5 o 6, o NULL se in panchina)
    away_libero_pos INTEGER,         -- Zona occupata dal libero Away (es. 5 o 6, o NULL se in panchina)
    is_subst BOOLEAN DEFAULT 0,      -- 1 se generata da una sostituzione
    FOREIGN KEY (match_id) REFERENCES matches(id) ON DELETE CASCADE,
    FOREIGN KEY (set_id) REFERENCES match_sets(id) ON DELETE CASCADE
);

-- 11. Tabella Eventi (Singolo tocco / riga scout DataVolley)
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    match_id INTEGER NOT NULL,
    set_id INTEGER NOT NULL,
    action_id INTEGER,
    rotation_id INTEGER,
    event_index INTEGER NOT NULL,
    team_code CHAR(1) NOT NULL,       -- '*' (Home) o 'a' (Away)
    shirt_number INTEGER,
    player_id INTEGER,
    skill CHAR(1),                    -- S, R, A, B, D, E, etc.
    skill_type CHAR(1),
    evaluation CHAR(1),               -- #, +, !, -, /, =
    combo_code TEXT,                  -- Codice combinazione attacco (es. K1, K2, X1)
    target_attacker TEXT,             -- Bersaglio alzata o chiamata palleggiatore
    start_zone INTEGER,
    end_zone INTEGER,
    end_subzone CHAR(1),
    extended_code TEXT,
    combo_destination_code TEXT,
    combo_definition_hash TEXT,
    setter_call_code TEXT,
    setter_call_definition_hash TEXT,
    video_frame INTEGER,              -- Secondi nel video, mantenuto col nome storico
    video_file_number INTEGER,        -- Identificativo del file video associato
    scout_entry_time TEXT,            -- Orario registrato dal software scout all'inserimento del codice
    home_setter_pos INTEGER,
    away_setter_pos INTEGER,
    home_pos1 INTEGER, home_pos2 INTEGER, home_pos3 INTEGER,
    home_pos4 INTEGER, home_pos5 INTEGER, home_pos6 INTEGER,
    away_pos1 INTEGER, away_pos2 INTEGER, away_pos3 INTEGER,
    away_pos4 INTEGER, away_pos5 INTEGER, away_pos6 INTEGER,
    is_valid BOOLEAN DEFAULT 1,
    error_note TEXT,
    FOREIGN KEY (match_id) REFERENCES matches(id) ON DELETE CASCADE,
    FOREIGN KEY (set_id) REFERENCES match_sets(id) ON DELETE CASCADE,
    FOREIGN KEY (action_id) REFERENCES actions(id) ON DELETE SET NULL,
    FOREIGN KEY (rotation_id) REFERENCES rotations(id) ON DELETE SET NULL,
    FOREIGN KEY (player_id) REFERENCES players(id) ON DELETE SET NULL
);

-- DVW tables and confirmed conversion snapshots are immutable and pinned per scout.
CREATE TABLE IF NOT EXISTS dvw_table_definitions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    match_id INTEGER NOT NULL REFERENCES matches(id) ON DELETE CASCADE,
    table_kind TEXT NOT NULL CHECK(table_kind IN ('attack_combination','setter_call')),
    source_code TEXT NOT NULL,
    definition_hash TEXT NOT NULL,
    fields_json TEXT NOT NULL,
    raw_definition TEXT NOT NULL,
    row_ordinal INTEGER NOT NULL,
    UNIQUE(match_id, table_kind, row_ordinal)
);
CREATE TABLE IF NOT EXISTS combination_reference_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_filename TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    created_by INTEGER,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS combination_reference_definitions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    reference_version_id INTEGER NOT NULL REFERENCES combination_reference_versions(id) ON DELETE CASCADE,
    code TEXT NOT NULL,
    definition_hash TEXT NOT NULL,
    fields_json TEXT NOT NULL,
    raw_definition TEXT NOT NULL,
    row_ordinal INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS combination_conversion_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    detector_key TEXT NOT NULL,
    reference_version_id INTEGER NOT NULL REFERENCES combination_reference_versions(id),
    source_fingerprint TEXT NOT NULL,
    confirmed_by INTEGER,
    confirmed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS combination_conversion_mappings (
    conversion_version_id INTEGER NOT NULL REFERENCES combination_conversion_versions(id) ON DELETE CASCADE,
    source_code TEXT NOT NULL,
    source_definition_hash TEXT NOT NULL,
    destination_code TEXT NOT NULL,
    PRIMARY KEY(conversion_version_id, source_code, source_definition_hash)
);
CREATE TABLE IF NOT EXISTS active_combination_reference (
    singleton INTEGER PRIMARY KEY CHECK(singleton = 1),
    reference_version_id INTEGER NOT NULL REFERENCES combination_reference_versions(id)
);

-- 12. Tabella Log di Validazione e Parsing
CREATE TABLE IF NOT EXISTS validation_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    match_id INTEGER NOT NULL,
    file_name TEXT NOT NULL,
    line_number INTEGER,
    raw_code TEXT,
    parsed_status TEXT CHECK(parsed_status IN ('OK', 'WARNING', 'ERROR')) DEFAULT 'OK',
    validation_source TEXT NOT NULL DEFAULT 'STATE',
    error_summary TEXT,
    validated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (match_id) REFERENCES matches(id) ON DELETE CASCADE
);

-- 13. Indici per ottimizzazione performance query analitiche
CREATE INDEX IF NOT EXISTS idx_events_match ON events(match_id, set_id, event_index);
CREATE INDEX IF NOT EXISTS idx_rotations_match ON rotations(match_id, set_id);
CREATE INDEX IF NOT EXISTS idx_logs_match ON validation_logs(match_id, line_number);

-- 14. Tabella Utenti
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    email TEXT UNIQUE,
    role TEXT CHECK(role IN ('ADMIN', 'SCOUT', 'SUPER_SCOUT')) DEFAULT 'SCOUT',
    is_active BOOLEAN DEFAULT 1,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 15. Tabella Associazioni Utente - Squadre Autorizzate (Multi-Tenancy)
CREATE TABLE IF NOT EXISTS user_teams (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    team_id INTEGER NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (team_id) REFERENCES teams(id) ON DELETE CASCADE,
    UNIQUE(user_id, team_id)
);

CREATE TABLE IF NOT EXISTS user_groups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    group_id INTEGER NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (group_id) REFERENCES groups(id) ON DELETE CASCADE,
    UNIQUE(user_id, group_id)
);

CREATE TABLE IF NOT EXISTS user_championships (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    championship_id INTEGER NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (championship_id) REFERENCES championships(id) ON DELETE CASCADE,
    UNIQUE(user_id, championship_id)
);

-- 16. Tabella Tracciamento Accessi / Audit Login
CREATE TABLE IF NOT EXISTS user_logins (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    username TEXT NOT NULL,
    ip_address TEXT,
    user_agent TEXT,
    login_status TEXT CHECK(login_status IN ('SUCCESS', 'FAILED')) DEFAULT 'SUCCESS',
    logged_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_user_teams_user ON user_teams(user_id);
CREATE INDEX IF NOT EXISTS idx_user_groups_user ON user_groups(user_id);
CREATE INDEX IF NOT EXISTS idx_user_championships_user ON user_championships(user_id);
CREATE INDEX IF NOT EXISTS idx_user_logins_user ON user_logins(user_id, logged_at);
"""

def create_database(db_path: Optional[str] = None):
    """Inizializza o aggiorna il database unificato con tutte le 16 tabelle relazionali."""
    target_db = get_sqlite_path(db_path)
    os.makedirs(os.path.dirname(os.path.abspath(target_db)), exist_ok=True)
    conn = sqlite3.connect(target_db)
    cursor = conn.cursor()
    cursor.executescript(SCHEMA_DDL)
    cursor.execute("""CREATE TABLE IF NOT EXISTS team_stat_selections (
        team_id INTEGER NOT NULL REFERENCES teams(id) ON DELETE CASCADE,
        game_key TEXT NOT NULL, ignored INTEGER NOT NULL CHECK(ignored IN (0, 1)),
        match_id INTEGER REFERENCES matches(id) ON DELETE SET NULL,
        file_hash TEXT, filename TEXT, scout_author TEXT,
        confirmed_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
        confirmed_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
        PRIMARY KEY (team_id, game_key))""")
    migrate_super_scout_role_constraint(conn)

    cursor.execute("PRAGMA table_info(teams)")
    if "roster_inactive" not in {row[1] for row in cursor.fetchall()}:
        cursor.execute("ALTER TABLE teams ADD COLUMN roster_inactive INTEGER NOT NULL DEFAULT 0")

    # Migrazione colonne se la tabella events esisteva già
    cursor.execute("PRAGMA table_info(events)")
    existing_cols = {r[1] for r in cursor.fetchall()}
    new_cols = [
        ("video_file_number", "INTEGER"),
        ("scout_entry_time", "TEXT"),
        ("home_setter_pos", "INTEGER"),
        ("away_setter_pos", "INTEGER"),
        ("home_pos1", "INTEGER"), ("home_pos2", "INTEGER"), ("home_pos3", "INTEGER"),
        ("home_pos4", "INTEGER"), ("home_pos5", "INTEGER"), ("home_pos6", "INTEGER"),
        ("away_pos1", "INTEGER"), ("away_pos2", "INTEGER"), ("away_pos3", "INTEGER"),
        ("away_pos4", "INTEGER"), ("away_pos5", "INTEGER"), ("away_pos6", "INTEGER"),
        ("combo_definition_hash", "TEXT"), ("setter_call_code", "TEXT"),
        ("setter_call_definition_hash", "TEXT"), ("combo_destination_code", "TEXT"),
    ]
    for col_name, col_type in new_cols:
        if col_name not in existing_cols:
            cursor.execute(f"ALTER TABLE events ADD COLUMN {col_name} {col_type}")

    # Migrazione colonne per matches (storage_path, file_hash, metriche di riepilogo)
    cursor.execute("PRAGMA table_info(matches)")
    m_cols = {r[1] for r in cursor.fetchall()}
    if "storage_path" not in m_cols:
        cursor.execute("ALTER TABLE matches ADD COLUMN storage_path TEXT")
    if "file_hash" not in m_cols:
        cursor.execute("ALTER TABLE matches ADD COLUMN file_hash TEXT")
    if "scout_hash" not in m_cols:
        cursor.execute("ALTER TABLE matches ADD COLUMN scout_hash TEXT")

    new_match_cols = [
        ("audit_scope", "TEXT"),
        ("source_match_code", "TEXT"),
        ("home_sets_won", "INTEGER DEFAULT 0"),
        ("away_sets_won", "INTEGER DEFAULT 0"),
        ("final_score", "TEXT DEFAULT '0 - 0'"),
        ("set_scores", "TEXT DEFAULT ''"),
        ("sets_count", "INTEGER DEFAULT 0"),
        ("events_count", "INTEGER DEFAULT 0"),
        ("logs_count", "INTEGER DEFAULT 0"),
        ("scout_author", "TEXT"),
        ("fixture_id", "INTEGER REFERENCES calendar_fixtures(id) ON DELETE SET NULL"),
        ("scout_side", "TEXT"), ("combination_conversion_version_id", "INTEGER")
    ]
    for col_name, col_type in new_match_cols:
        if col_name not in m_cols:
            cursor.execute(f"ALTER TABLE matches ADD COLUMN {col_name} {col_type}")
    cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_matches_fixture_scout_side ON matches(fixture_id, scout_side) WHERE fixture_id IS NOT NULL AND scout_side IS NOT NULL")

    cursor.execute("PRAGMA table_info(calendar_fixtures)")
    fixture_cols = {row[1] for row in cursor.fetchall()}
    if fixture_cols:
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_calendar_fixtures_round ON calendar_fixtures(season, category_code, group_code, round_number)")

    cursor.execute("PRAGMA table_info(scout_file_revisions)")
    revision_cols = {row[1] for row in cursor.fetchall()}
    if "combination_conversion_version_id" not in revision_cols:
        cursor.execute("ALTER TABLE scout_file_revisions ADD COLUMN combination_conversion_version_id INTEGER")

    cursor.execute("PRAGMA table_info(validation_logs)")
    if "validation_source" not in {row[1] for row in cursor.fetchall()}:
        cursor.execute("ALTER TABLE validation_logs ADD COLUMN validation_source TEXT NOT NULL DEFAULT 'STATE'")

    # Inserimento ruoli standard pallavolo se non presenti
    standard_roles = [
        ("L", "Libero", "1"),
        ("S", "Schiacciatore", "2"),
        ("O", "Opposto", "3"),
        ("C", "Centrale", "4"),
        ("P", "Palleggiatore", "5")
    ]
    cursor.executemany("""
        INSERT OR IGNORE INTO roles (code, name, dv_role_code) VALUES (?, ?, ?)
    """, standard_roles)

    import bcrypt

    cursor.execute("SELECT id, password_hash FROM users WHERE username = 'admin'")
    admin = cursor.fetchone()
    nas_mode = os.environ.get("SCOUT_NAS_MODE") == "1"
    legacy_password = b"adminpassword"
    rotate_legacy = nas_mode and admin and bcrypt.checkpw(legacy_password, admin[1].encode("utf-8"))
    if not admin or rotate_legacy:
        password = os.environ.get("SCOUT_ADMIN_PASSWORD", "").encode("utf-8")
        if nas_mode and (not 12 <= len(password) <= 72 or password == legacy_password):
            conn.close()
            raise RuntimeError("Imposta SCOUT_ADMIN_PASSWORD con una password nuova di 12-72 byte.")
        admin_pwd_hash = bcrypt.hashpw(password or legacy_password, bcrypt.gensalt()).decode("utf-8")
        if admin:
            cursor.execute("UPDATE users SET password_hash = ? WHERE id = ?", (admin_pwd_hash, admin[0]))
        else:
            cursor.execute("""
                INSERT INTO users (username, password_hash, email, role, is_active)
                VALUES (?, ?, ?, 'ADMIN', 1)
            """, ("admin", admin_pwd_hash, "admin@scoutanalyzer.local"))

    conn.commit()
    conn.close()
    print(f"Database SQLite '{target_db}' inizializzato con successo con lo schema DDL unificato.")


def migrate_super_scout_role_constraint(conn):
    """Rebuild legacy SQLite users table so SUPER_SCOUT is accepted by its CHECK."""
    cursor = conn.cursor()
    cursor.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'users'")
    definition = cursor.fetchone()
    if not definition or "SUPER_SCOUT" in (definition[0] or ""):
        return

    conn.commit()
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("""
            CREATE TABLE users_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                email TEXT UNIQUE,
                role TEXT CHECK(role IN ('ADMIN', 'SCOUT', 'SUPER_SCOUT')) DEFAULT 'SCOUT',
                is_active BOOLEAN DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.execute("""
            INSERT INTO users_new (id, username, password_hash, email, role, is_active, created_at, updated_at)
            SELECT id, username, password_hash, email, role, is_active, created_at, updated_at FROM users
        """)
        conn.execute("DROP TABLE users")
        conn.execute("ALTER TABLE users_new RENAME TO users")
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.execute("PRAGMA foreign_keys = ON")

if __name__ == "__main__":
    import os
    if os.environ.get("DATABASE_URL"):
        from scripts.migrate_sqlite_to_postgres import setup_and_seed_postgres
        setup_and_seed_postgres()
    else:
        create_database()
