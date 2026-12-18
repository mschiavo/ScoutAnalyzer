import json
import sqlite3

import pytest

from src.combination_conversion import prepare_conversion, preview_conversion, store_conversion, store_reference
from src.dvw_tables import parse_definition_rows


def test_fingerprint_ignores_row_order_but_tracks_definition_fields():
    one = parse_definition_rows(["P2;2;L;T;Tempo due;;0;1;B;;", "PR;4;R;H;Rigore"])
    reordered = parse_definition_rows(["PR;4;R;H;Rigore", "P2;2;L;T;Tempo due;;0;1;B;;"])
    changed = parse_definition_rows(["P2;2;L;T;Tempo quattro;;0;1;B;;", "PR;4;R;H;Rigore"])
    assert one["fingerprint"] == reordered["fingerprint"]
    assert one["fingerprint"] != changed["fingerprint"]


def test_first_mapping_is_manual_and_confirmed_version_is_reused():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript("""
      CREATE TABLE combination_reference_versions(id INTEGER PRIMARY KEY,source_filename TEXT,fingerprint TEXT,created_by INTEGER,created_at TEXT);
      CREATE TABLE combination_reference_definitions(id INTEGER PRIMARY KEY,reference_version_id INTEGER,code TEXT,definition_hash TEXT,fields_json TEXT,raw_definition TEXT,row_ordinal INTEGER);
      CREATE TABLE active_combination_reference(singleton INTEGER PRIMARY KEY,reference_version_id INTEGER);
      CREATE TABLE combination_conversion_versions(id INTEGER PRIMARY KEY,detector_key TEXT,reference_version_id INTEGER,source_fingerprint TEXT,confirmed_by INTEGER,confirmed_at TEXT);
      CREATE TABLE combination_conversion_mappings(conversion_version_id INTEGER,source_code TEXT,source_definition_hash TEXT,destination_code TEXT);
    """)
    source = parse_definition_rows(["P2;2;L;T;Tempo due"])
    target = parse_definition_rows(["P2;2;L;T;Riferimento due"])
    parsed_ref = {"attack_combinations": target}
    reference_id = store_reference(conn, parsed_ref, "reference.dvw", 1)
    parsed = {"attack_combinations": source, "events": [{"skill": "A", "combo_code": "P2", "combo_definition_hash": source["rows"][0]["definition_hash"]}]}
    first = preview_conversion(conn, "&01_X-VOL_Vicenza_b1fb_26_s.dvw", parsed)
    assert first["reuse_conversion_version_id"] is None
    assert first["combinations"][0]["mapping_suggestion"] is None
    with pytest.raises(ValueError):
        prepare_conversion(parsed, first, "[]")
    payload = json.dumps([{"code": "P2", "definition_hash": source["rows"][0]["definition_hash"], "destination_code": "P2"}])
    prepare_conversion(parsed, first, payload)
    conversion_id = store_conversion(conn.cursor(), parsed)
    conn.commit()
    parsed_again = {"attack_combinations": source, "events": [{"skill": "A", "combo_code": "P2", "combo_definition_hash": source["rows"][0]["definition_hash"]}]}
    second = preview_conversion(conn, "&02_X-VOL_Vicenza_b1fb_26_s.dvw", parsed_again)
    assert second["reference"]["id"] == reference_id
    assert second["reuse_conversion_version_id"] == conversion_id
    assert second["combinations"][0]["mapping_suggestion"] == "P2"
    prepare_conversion(parsed_again, second, "[]")
    assert parsed_again["events"][0]["combo_destination_code"] == "P2"
    assert parsed_again["combination_conversion_version_id"] == conversion_id
    changed_source = parse_definition_rows(["P2;2;L;T;Tempo cambiato"])
    changed = {"attack_combinations": changed_source, "events": [{"skill": "A", "combo_code": "P2", "combo_definition_hash": changed_source["rows"][0]["definition_hash"]}]}
    changed_preview = preview_conversion(conn, "&03_X-VOL_Vicenza_b1fb_26_s.dvw", changed)
    assert changed_preview["reuse_conversion_version_id"] is None
    assert changed_preview["combinations"][0]["mapping_suggestion"] is None


def test_multiple_source_codes_can_share_destination():
    table = parse_definition_rows(["P2;2;L;T;A", "PR;4;R;H;B"])
    preview = {"reference": {"id": 7}, "destinations": [{"code": "P2"}],
               "source_fingerprint": table["fingerprint"], "detector": "scout_x",
               "combinations": [
                   {"code": "P2", "definition_hash": table["rows"][0]["definition_hash"], "used": True},
                   {"code": "PR", "definition_hash": table["rows"][1]["definition_hash"], "used": True},
               ]}
    parsed = {"attack_combinations": table, "events": [
        {"skill": "A", "combo_code": "P2", "combo_definition_hash": table["rows"][0]["definition_hash"]},
        {"skill": "A", "combo_code": "PR", "combo_definition_hash": table["rows"][1]["definition_hash"]},
    ]}
    choices = [{"code": row["code"], "definition_hash": row["definition_hash"], "destination_code": "P2"}
               for row in preview["combinations"]]
    prepare_conversion(parsed, preview, json.dumps(choices))
    assert [event["combo_destination_code"] for event in parsed["events"]] == ["P2", "P2"]
