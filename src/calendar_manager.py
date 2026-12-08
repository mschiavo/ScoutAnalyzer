"""Import and query official league fixture calendars."""
import json
import re
import unicodedata
from datetime import datetime
from urllib.request import Request, urlopen

from src.db import get_db_connection

CALENDAR_FEEDS = [
    {
        "season": "2026-2027", "category": "B1F", "group": "B",
        "url": "https://media.myvolley.net/public/json/2026/B1/F/B/calendario.json",
    },
    {
        "season": "2026-2027", "category": "A3F", "group": "B",
        "url": "https://media.myvolley.net/public/json/2026/A3/F/B/calendario.json",
    },
]

# FIPAV team IDs from the project mapping sheet. Unmapped teams remain visible
# in the calendar and can be linked later without inventing a DB team.
FIPAV_TEAM_CODES = {
    "11513": "BLU26", "11688": "BRE26", "8675": "CRT26", "11685": "ACA26",
    "10904": "GPS26", "10945": "IDR26", "11517": "IPA26", "10778": "ISU26",
    "11520": "NUO26", "11617": "PAD26", "11689": "DON26", "8471": "ROT26",
    "11615": "VIV26", "10704": "VIC26", "11488": "AZI26", "11492": "BAN26",
    "11496": "COG26", "11499": "OLY26", "11486": "SMA26", "11504": "TON26",
    "11494": "ZER26",
}


def _norm(value):
    value = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "", value)


def _team_id(cursor, external_id, name):
    code = FIPAV_TEAM_CODES.get(str(external_id or ""))
    if code:
        cursor.execute("SELECT id FROM teams WHERE code = ?", (code,))
        row = cursor.fetchone()
        if row:
            return row["id"]
    cursor.execute("SELECT id, name FROM teams")
    wanted = _norm(name)
    for row in cursor.fetchall():
        actual = _norm(row["name"])
        if actual and (actual == wanted or actual in wanted or wanted in actual):
            return row["id"]
    return None


def sync_official_calendars(db_path=None):
    conn = get_db_connection(db_path)
    cursor = conn.cursor()
    summary = []
    try:
        for feed in CALENDAR_FEEDS:
            request = Request(feed["url"], headers={"User-Agent": "ScoutAnalyzer/1.0"})
            with urlopen(request, timeout=30) as response:
                payload = json.loads(response.read().decode("utf-8"))
            matches = payload.get("data", {}).get("matches", [])
            inserted_or_updated = 0
            unmapped = set()
            for match in matches:
                home = match.get("team1") or {}
                away = match.get("team2") or {}
                home_ext = str(home.get("id") or home.get("code") or "")
                away_ext = str(away.get("id") or away.get("code") or "")
                home_name = str(home.get("name") or home.get("title") or "Squadra casa")
                away_name = str(away.get("name") or away.get("title") or "Squadra ospite")
                home_id = _team_id(cursor, home_ext, home_name)
                away_id = _team_id(cursor, away_ext, away_name)
                if home_id is None:
                    unmapped.add(home_name)
                if away_id is None:
                    unmapped.add(away_name)
                date_value = str(match.get("date") or "")
                try:
                    date_value = datetime.strptime(date_value, "%d/%m/%Y").date().isoformat()
                except ValueError:
                    pass
                cursor.execute("""
                    INSERT INTO calendar_fixtures (
                        season, category_code, group_code, external_match_id, round_number,
                        home_team_id, away_team_id, home_external_id, away_external_id,
                        home_name, away_name, scheduled_date, source_url
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(season, category_code, group_code, external_match_id) DO UPDATE SET
                        round_number = excluded.round_number,
                        home_team_id = excluded.home_team_id,
                        away_team_id = excluded.away_team_id,
                        home_external_id = excluded.home_external_id,
                        away_external_id = excluded.away_external_id,
                        home_name = excluded.home_name,
                        away_name = excluded.away_name,
                        scheduled_date = excluded.scheduled_date,
                        source_url = excluded.source_url,
                        updated_at = CURRENT_TIMESTAMP
                """, (
                    feed["season"], feed["category"], feed["group"],
                    str(match.get("id") or match.get("ng") or ""),
                    int(match.get("giornata") or 0), home_id, away_id, home_ext, away_ext,
                    home_name, away_name, date_value, feed["url"],
                ))
                inserted_or_updated += 1
            summary.append({**feed, "fixtures": inserted_or_updated, "unmapped_teams": sorted(unmapped)})
        conn.commit()
        return summary
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
