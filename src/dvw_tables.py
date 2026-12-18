"""Stable snapshots and manual conversion helpers for DataVolley tables."""
import hashlib
import json


def _digest(value):
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def parse_definition_rows(lines):
    rows = []
    for ordinal, raw in enumerate(lines or [], 1):
        # Parser sections are line-ending-free. Keep every semicolon field verbatim.
        fields = raw.split(";")
        code = fields[0].strip() if fields else ""
        if not code:
            continue
        rows.append({"ordinal": ordinal, "code": code, "fields": fields, "raw": raw,
                     "definition_hash": _digest(fields)})
    canonical = sorted((row["code"], row["definition_hash"]) for row in rows)
    return {"rows": rows, "fingerprint": _digest(canonical)}


def conversion_requirements(source, reference, used_codes, previous=None):
    """Return code/definition choices; suggestions only for unchanged exact definitions."""
    source_by_code = {}
    for row in source["rows"]:
        source_by_code.setdefault(row["code"], []).append(row)
    usage = {}
    for code in used_codes:
        usage[code] = usage.get(code, 0) + 1
    previous = previous or {}
    result = []
    for code, rows in source_by_code.items():
        variants = {}
        for row in rows:
            variants.setdefault(row["definition_hash"], row)
        for fingerprint, row in variants.items():
            old = previous.get((code, fingerprint))
            result.append({"code": code, "definition": row["fields"], "definition_hash": fingerprint,
                           "usage_count": usage.get(code, 0), "used": usage.get(code, 0) > 0,
                           "ambiguous": len(variants) > 1, "mapping_suggestion": old,
                           "missing_definition": False})
    for code, count in usage.items():
        if code not in source_by_code:
            result.append({"code": code, "definition": None, "definition_hash": None,
                           "usage_count": count, "used": True, "ambiguous": True,
                           "mapping_suggestion": None, "missing_definition": True})
    return result
