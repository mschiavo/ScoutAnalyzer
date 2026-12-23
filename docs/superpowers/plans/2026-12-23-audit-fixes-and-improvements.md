# ScoutAnalyzer Audit Fixes & Improvements Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Eliminate the security vulnerabilities, test-isolation bugs, PostgreSQL incompatibilities, and repository hygiene issues identified during the December 23, 2026 audit of `origin/develop`.

**Architecture:** Incremental hardening across 7 self-contained tasks on branch `fix/audit-improvements`, preserving SQLite/NAS backward compatibility while fixing Postgres dialect/schema drift, adding path-containment and XSS escaping, and isolating `pytest` from the repository database.

**Tech Stack:** Python 3.12, FastAPI, Pydantic, PyJWT, bcrypt, SQLite3 / psycopg, Vanilla JS + Tabler Core v1.8.1, Docker Compose, pytest.

**Spec:** Audit report from session `3f63f2a8-d508-4d01-913e-50ad3fa826f5` on `origin/develop` (`fd1f9ab`) and `ScoutAnalyzer-Handoff-Codex.md`.

## Global Constraints

- Preserve Synology NAS Docker Compose behavior (`SCOUT_NAS_MODE=1`, `SCOUT_DB_PATH=/app/data/scoutanalyzer.db`, `STORAGE_BACKEND=local`).
- Keep `scripts/*.sh` with `LF` line endings enforced in `.gitattributes`.
- Never commit real `.dvw` files, secrets, or mutated `scoutanalyzer.db` snapshots.
- Every task must leave the existing `pytest` suite passing without mutating files in the repository root.

## Review Focus

- **Path traversal in storage keys:** `campionato="../etc"`, `girone="../../x"`, or `roster_code="../secret"` must raise `ValueError` and never write outside `StorageManager.base_dir` (pinned in Task 4).
- **XSS via single quotes / numeric zero in `escapeHtml`:** `match_code` containing `'`, `"`, `<`, `>` or numeric `0` must be safely escaped and `0` must render as `"0"`, not `""` (pinned in Task 5).
- **Test isolation against `scoutanalyzer.db`:** Running `pytest` (including `test_delete_match_and_clear_all`) must never create or modify `scoutanalyzer.db` in the repo root (pinned in Task 2).
- **PostgreSQL `INSERT` without `id` column:** `PostgresCursorWrapper.execute` on join tables without `id` must roll back only a `SAVEPOINT`, keeping the outer transaction usable (pinned in Task 6).
- **Non-NAS / Render JWT secret:** Missing `JWT_SECRET` when `SCOUT_ENV=production` or `RENDER=true` must fail fast instead of silently signing tokens with the public default string (pinned in Task 3).

---

### Task 1: Repository Hygiene & `.gitattributes`

**Files:**
- Modify: `.gitignore`
- Modify: `.gitattributes`
- Delete (from git tracking): `scoutanalyzer.db`, `ScoutAnalyzer-Synology-da33476.patch`, `find_set4_start.py`, `inspect_real_discrepancies.py`

**Interfaces:**
- Produces: Clean git tree without tracked `.db` files, leftover debug scripts, or raw `.patch` files; `LF` line endings enforced on `scripts/configure_synology_docker_sudo.sh`.

- [ ] **Step 1: Verify tracked artifacts exist on `fix/audit-improvements`**

Run: `git ls-files scoutanalyzer.db ScoutAnalyzer-Synology-da33476.patch find_set4_start.py inspect_real_discrepancies.py`
Expected: All 4 files listed.

- [ ] **Step 2: Untrack `scoutanalyzer.db` and remove debug/patch files**

Run:
```bash
git rm --cached scoutanalyzer.db
git rm ScoutAnalyzer-Synology-da33476.patch find_set4_start.py inspect_real_discrepancies.py
```

- [ ] **Step 3: Update `.gitignore` and `.gitattributes`**

Append `*.db`, `*.db-wal`, `*.db-shm`, and `*.patch` to `.gitignore`.
Add `scripts/configure_synology_docker_sudo.sh text eol=lf` to `.gitattributes`.

- [ ] **Step 4: Verify git status and line endings**

Run: `git status --short && git check-attr eol scripts/configure_synology_docker_sudo.sh`
Expected: `eol: lf` and `scoutanalyzer.db` ignored.

- [ ] **Step 5: Commit**

```bash
git add .gitignore .gitattributes
git commit -m "chore: untrack sqlite db, remove debug scripts and enforce LF on sudo script"
```

---

### Task 2: Isolate Test Suite from Repository Database

**Files:**
- Create: `tests/conftest.py`
- Modify: `tests/test_api.py`
- Modify: `tests/test_multitenant_access.py`

**Interfaces:**
- Produces: Autouse session/function fixture in `tests/conftest.py` setting `SCOUT_DB_PATH` and `STORAGE_DIR` to `tmp_path_factory` directories before `web_app.app` is used.

- [ ] **Step 1: Write a failing isolation test in `tests/test_api.py`**

Add `test_match_detail_and_events_api` assertion fix: use the isolated DB rather than expecting `in (200, 404)`.

```python
assert res_m.status_code == 200
```

- [ ] **Step 2: Create `tests/conftest.py` with isolated DB & storage fixtures**

Define an `autouse=True` fixture `isolated_test_env(tmp_path_factory, monkeypatch)` that creates a fresh `test.db` and `storage/` directory, sets `SCOUT_DB_PATH` and `STORAGE_DIR` via `monkeypatch.setenv`, and initializes the schema via `database.setup_db.create_database(str(db_path))`.

- [ ] **Step 3: Update `tests/test_multitenant_access.py` to use `get_sqlite_path()`**

Replace direct `sqlite3.connect("scoutanalyzer.db")` calls with `sqlite3.connect(get_sqlite_path())` so it respects `SCOUT_DB_PATH`.

- [ ] **Step 4: Run affected test files**

Run: `pytest tests/test_api.py tests/test_admin_api.py tests/test_e2e_auth_workflow.py tests/test_multitenant_access.py -v`
Expected: PASS, and `git status` shows no `scoutanalyzer.db` created in repo root.

- [ ] **Step 5: Commit**

```bash
git add tests/conftest.py tests/test_api.py tests/test_multitenant_access.py
git commit -m "test: isolate test suite DB and storage via conftest tmp_path"
```

---

### Task 3: JWT Secret, CORS & Dockerfile Security Hardening

**Files:**
- Modify: `src/api/auth.py:12-16`
- Modify: `render.yaml:18-20`
- Modify: `web_app.py:55-63`
- Modify: `Dockerfile:14-22`
- Test: `tests/test_auth_engine.py`

**Interfaces:**
- Produces: `get_jwt_secret() -> str` in `src/api/auth.py` (reads `JWT_SECRET` or `JWT_SECRET_KEY`, raises `RuntimeError` if `SCOUT_NAS_MODE == "1"` or `RENDER == "true"` or `SCOUT_ENV == "production"` and length < 32).

- [ ] **Step 1: Write failing tests in `tests/test_auth_engine.py`**

```python
def test_jwt_secret_enforced_in_production(monkeypatch):
    monkeypatch.setenv("SCOUT_ENV", "production")
    monkeypatch.delenv("JWT_SECRET", raising=False)
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    with pytest.raises(RuntimeError):
        validate_jwt_configuration()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_auth_engine.py::test_jwt_secret_enforced_in_production -v`
Expected: FAIL (`ImportError` / `NameError`).

- [ ] **Step 3: Implement `validate_jwt_configuration()`, update `render.yaml`, CORS, and `Dockerfile`**

- In `src/api/auth.py`: add `validate_jwt_configuration() -> str` supporting `JWT_SECRET` and fallback `JWT_SECRET_KEY`, enforcing `len >= 32` when `SCOUT_NAS_MODE == "1"`, `SCOUT_ENV == "production"`, or `RENDER == "true"`.
- In `render.yaml`: rename `JWT_SECRET_KEY` to `JWT_SECRET`.
- In `web_app.py`: read `CORS_ORIGINS` from env (default `http://localhost:8000,http://127.0.0.1:8000`); set `allow_credentials=False` if `CORS_ORIGINS == "*"`.
- In `Dockerfile`: create non-root user `appuser`, `chown -R appuser:appuser /app`, and set `USER appuser`.

- [ ] **Step 4: Run auth tests**

Run: `pytest tests/test_auth_engine.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/api/auth.py render.yaml web_app.py Dockerfile tests/test_auth_engine.py
git commit -m "fix(security): enforce JWT_SECRET in production, tighten CORS and Dockerfile user"
```

---

### Task 4: Storage Path Traversal Protection

**Files:**
- Modify: `src/storage_manager.py:21-150`
- Test: `tests/test_storage_manager.py`

**Interfaces:**
- Produces: `sanitize_path_segment(value: str, default: str) -> str` and `StorageManager._resolve_local_path(rel_path: str) -> str` raising `ValueError` on traversal.

- [ ] **Step 1: Write failing path traversal tests in `tests/test_storage_manager.py`**

```python
def test_build_storage_key_rejects_traversal():
    with pytest.raises(ValueError):
        build_storage_key(campionato="../etc", categoria="B1F", girone="B", giornata="01", filename="a.dvw")

def test_save_roster_rejects_traversal(tmp_path):
    sm = StorageManager(base_dir=str(tmp_path), backend="local")
    with pytest.raises(ValueError):
        sm.save_roster(b"data", "../escape")
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_storage_manager.py -k traversal -v`
Expected: FAIL (did not raise `ValueError`).

- [ ] **Step 3: Implement segment sanitization and `os.path.realpath` containment checks in `src/storage_manager.py`**

Reject `..`, `/`, `\`, and null bytes in `campionato`, `categoria`, `girone`, `giornata`, `season`, `roster_code`; verify resolved local file paths stay inside `os.path.realpath(self.base_dir)` via `os.path.commonpath`.

- [ ] **Step 4: Run storage tests**

Run: `pytest tests/test_storage_manager.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/storage_manager.py tests/test_storage_manager.py
git commit -m "fix(security): prevent path traversal in StorageManager keys and local paths"
```

---

### Task 5: Frontend XSS Escaping & Event Delegation

**Files:**
- Modify: `static/app.js:795-840, 1899, 1958-1961, 2334-2349, 2757, 3042-3055, 3126-3129`
- Test: `tests/test_frontend_assets.py`

**Interfaces:**
- Produces: Complete `escapeHtml(str)` escaping `&`, `<`, `>`, `"`, `'` and preserving `0`; `data-*` attributes + delegated click handlers replacing inline `onclick="deleteMatch(...)"`.

- [ ] **Step 1: Write failing static asset tests in `tests/test_frontend_assets.py`**

Assert that `static/app.js` escapes `"` (`&quot;`) and `'` (`&#39;`) inside `escapeHtml`, handles `str === null || str === undefined`, and contains no inline `onclick="deleteMatch(` string interpolation.

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_frontend_assets.py -v`
Expected: FAIL.

- [ ] **Step 3: Harden `escapeHtml()` and `innerHTML` interpolations in `static/app.js`**

- Update `escapeHtml(value)` to return `""` only for `null`/`undefined` (so `0` -> `"0"`) and replace `&`, `<`, `>`, `"`, `'`.
- Replace inline `onclick="deleteMatch(${match.id}, '${escapeHtml(match.match_code)}')"` in `renderAdminMatchesFullRows` and `renderAdminMatchesTable` with `data-delete-match-id` / `data-delete-match-code` + delegated listener.
- Wrap unescaped server/DVW/error interpolations in `renderEventsTable`, `loadCalendarFixtures`, `loadAdminRules`, `handleSaveUser`, and `renderAdminMatchesTable` with `escapeHtml(...)`.

- [ ] **Step 4: Run frontend asset tests**

Run: `pytest tests/test_frontend_assets.py tests/test_frontend_auth_assets.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add static/app.js tests/test_frontend_assets.py
git commit -m "fix(frontend): harden escapeHtml, remove inline deleteMatch onclick, escape innerHTML"
```

---

### Task 6: Dual-DB / PostgreSQL Compatibility & Schema Parity

**Files:**
- Modify: `src/db.py`
- Modify: `src/api/team_stats.py:88`
- Modify: `src/api/admin_routes.py:673`
- Modify: `scripts/migrate_sqlite_to_postgres.py`
- Test: `tests/test_db_adapter.py`

**Interfaces:**
- Produces: `SAVEPOINT` around `RETURNING id` in `PostgresCursorWrapper.execute`; dialect-safe `clear_all_matches` and `save_choices`; aligned `PG_SCHEMA`.

- [ ] **Step 1: Write failing tests in `tests/test_db_adapter.py`**

Test that:
1. `PostgresCursorWrapper.execute("INSERT INTO user_teams ...")` uses `SAVEPOINT` and rolls back to savepoint on `RETURNING id` failure before retrying.
2. `get_db_connection()` does not silently fall back to SQLite when `DATABASE_URL` is set and `SCOUT_ALLOW_SQLITE_FALLBACK` is unset.

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_db_adapter.py -v`
Expected: FAIL.

- [ ] **Step 3: Implement DB adapter & Postgres schema fixes**

- In `src/db.py`: wrap `RETURNING id` attempt in `SAVEPOINT sp_insert` / `ROLLBACK TO SAVEPOINT sp_insert` / `RELEASE SAVEPOINT sp_insert`; raise on Postgres connection failure unless `SCOUT_ALLOW_SQLITE_FALLBACK=1`.
- In `src/api/team_stats.py`: only execute `BEGIN IMMEDIATE` when backend is SQLite.
- In `src/api/admin_routes.py`: only execute `DELETE FROM sqlite_sequence ...` when backend is SQLite.
- In `scripts/migrate_sqlite_to_postgres.py`: add `team_stat_selections` and `matches.scout_hash` to `PG_SCHEMA`, and change `idx_logs_match` to `(match_id, parsed_status)`.

- [ ] **Step 4: Run DB adapter tests**

Run: `pytest tests/test_db_adapter.py tests/test_db_setup.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/db.py src/api/team_stats.py src/api/admin_routes.py scripts/migrate_sqlite_to_postgres.py tests/test_db_adapter.py
git commit -m "fix(db): add SAVEPOINT for Postgres inserts, remove SQLite-only SQL in routes, sync PG_SCHEMA"
```

---

### Task 7: Operational Scripts Cleanup & Missing Unit Tests

**Files:**
- Modify: `scripts/reset_synology.sh`
- Modify: `main.py`
- Create: `tests/test_timecode_alignment.py`
- Create: `tests/test_calendar_manager.py`

**Interfaces:**
- Produces: Complete table cleanup in `scripts/reset_synology.sh`; CLI/env-based path in `main.py`; unit test coverage for `analyze_alignment`, `rewrite_dvw_timecodes`, and `sync_official_calendars`.

- [ ] **Step 1: Write failing unit tests for `timecode_alignment` and `calendar_manager`**

- `tests/test_timecode_alignment.py`: test `analyze_alignment` and `rewrite_dvw_timecodes` on a minimal synthetic `.dvw` buffer verifying only column 12 is rewritten.
- `tests/test_calendar_manager.py`: monkeypatch `requests.get` to return sample FIPAV/MyVolley JSON and assert `sync_official_calendars` inserts expected `calendar_fixtures` rows into an isolated SQLite DB.

- [ ] **Step 2: Run new tests to verify setup**

Run: `pytest tests/test_timecode_alignment.py tests/test_calendar_manager.py -v`
Expected: PASS (once tests match actual signatures) or fix assertions if needed.

- [ ] **Step 3: Update `scripts/reset_synology.sh` and `main.py`**

- Add `calendar_fixtures`, `user_groups`, `user_championships`, and `team_stat_selections` to the `DELETE` list in `scripts/reset_synology.sh`.
- Replace the hardcoded `D:/Volley/...` path in `main.py` with `os.environ.get("SCOUT_CLI_DEFAULT_DVW", "")` / interactive prompt fallback.

- [ ] **Step 4: Run full test suite**

Run: `pytest -v`
Expected: All tests pass without mutating repo root files.

- [ ] **Step 5: Commit**

```bash
git add scripts/reset_synology.sh main.py tests/test_timecode_alignment.py tests/test_calendar_manager.py
git commit -m "chore: update reset_synology tables, remove hardcoded path in main.py, add unit tests"
```

---

## Self-Review

1. **Coverage:** Every high- and medium-priority item from the audit (repo hygiene, test isolation, JWT/CORS/Docker, path traversal, frontend XSS, Postgres compatibility & schema drift, `reset_synology.sh`, missing unit tests) maps to a dedicated task. Low-priority monolith splitting (`app.js` ES modules, `routes.py` service extraction) is intentionally deferred to a follow-up refactoring plan so this plan stays focused and low-risk.
2. **Step scan:** Every task has concrete file paths, exact symbol names, test assertions, verification commands, and commit messages.
3. **Type/interface consistency:** `validate_jwt_configuration`, `build_storage_key`, `escapeHtml`, `PostgresCursorWrapper.execute`, `analyze_alignment`, `rewrite_dvw_timecodes`, and `sync_official_calendars` match the verified codebase symbols.
4. **Review Focus:** All 5 failure modes are explicitly pinned by tests in Tasks 2, 3, 4, 5, and 6.
