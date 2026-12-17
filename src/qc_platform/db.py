"""SQLite persistence: tests, control lots, results, corrective actions and audit log.

Results are never deleted. A wrong result is *voided* with a reason, and every change
is written to ``audit_log``.
"""

import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import pandas as pd

SCHEMA = """
CREATE TABLE IF NOT EXISTS tests (
    name TEXT PRIMARY KEY,
    unit TEXT NOT NULL DEFAULT '',
    tea_pct REAL NOT NULL,
    bias_pct REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS controls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    test TEXT NOT NULL REFERENCES tests(name),
    level TEXT NOT NULL,
    lot TEXT NOT NULL,
    mean REAL NOT NULL,
    sd REAL NOT NULL CHECK (sd > 0),
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    UNIQUE (test, level, lot)
);
CREATE TABLE IF NOT EXISTS results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    control_id INTEGER NOT NULL REFERENCES controls(id),
    value REAL NOT NULL,
    measured_at TEXT NOT NULL,
    run_label TEXT NOT NULL,
    operator TEXT NOT NULL,
    comment TEXT,
    corrective_action TEXT,
    action_by TEXT,
    action_at TEXT,
    voided INTEGER NOT NULL DEFAULT 0,
    void_reason TEXT,
    voided_by TEXT,
    voided_at TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_results_control ON results(control_id, measured_at);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL,
    operator TEXT,
    event TEXT NOT NULL,
    detail TEXT
);
"""

RESULT_COLUMNS = [
    "id", "test", "level", "lot", "control_id", "mean", "sd", "value", "measured_at",
    "run_label", "operator", "comment", "corrective_action", "action_by", "action_at",
    "voided", "void_reason",
]


class QCError(ValueError):
    """Base class for problems caused by the data the user supplied."""


class NotFoundError(QCError):
    """A test, control or result does not exist."""


class DuplicateError(QCError):
    """The record already exists."""


_initialised: set[str] = set()


def get_db_path() -> Path:
    return Path(os.environ.get("QC_DB_PATH") or Path.cwd() / "data" / "qc.db")


def now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    """Open a connection, creating the database and schema on first use."""
    path = get_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    if str(path) not in _initialised:
        conn.executescript(SCHEMA)
        _initialised.add(str(path))
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@contextmanager
def _use(conn: sqlite3.Connection | None) -> Iterator[sqlite3.Connection]:
    if conn is not None:
        yield conn
    else:
        with connect() as new_conn:
            yield new_conn


def log_event(event: str, detail: str = "", operator: str | None = None,
              conn: sqlite3.Connection | None = None) -> None:
    with _use(conn) as c:
        c.execute("INSERT INTO audit_log (at, operator, event, detail) VALUES (?, ?, ?, ?)",
                  (now(), operator, event, detail))


# ----------------------------------------------------------------------------- tests
def resolve_test(name: str, conn: sqlite3.Connection | None = None) -> str:
    """Return the stored (canonical) test name, matching case-insensitively."""
    with _use(conn) as c:
        row = c.execute("SELECT name FROM tests WHERE name = ? COLLATE NOCASE",
                        (name.strip(),)).fetchone()
    if row is None:
        raise NotFoundError(f"Unknown test '{name}'. Add it under Setup first.")
    return row["name"]


def add_test(name: str, unit: str, tea_pct: float, bias_pct: float = 0.0,
             operator: str | None = None, conn: sqlite3.Connection | None = None) -> dict:
    name = name.strip()
    if not name:
        raise QCError("Test name is required")
    if tea_pct <= 0:
        raise QCError("Allowable total error (TEa %) must be greater than zero")
    with _use(conn) as c:
        if c.execute("SELECT 1 FROM tests WHERE name = ? COLLATE NOCASE", (name,)).fetchone():
            raise DuplicateError(f"Test '{name}' already exists")
        c.execute("INSERT INTO tests (name, unit, tea_pct, bias_pct, created_at) "
                  "VALUES (?, ?, ?, ?, ?)", (name, unit.strip(), tea_pct, bias_pct, now()))
        log_event("test_added", f"{name} ({unit}), TEa {tea_pct}%, bias {bias_pct}%", operator, c)
        return get_test(name, c)


def update_test(name: str, unit: str | None, tea_pct: float | None, bias_pct: float | None,
                operator: str | None = None) -> dict:
    with connect() as c:
        canonical = resolve_test(name, c)
        current = dict(c.execute("SELECT * FROM tests WHERE name = ?", (canonical,)).fetchone())
        new = {
            "unit": current["unit"] if unit is None else unit.strip(),
            "tea_pct": current["tea_pct"] if tea_pct is None else tea_pct,
            "bias_pct": current["bias_pct"] if bias_pct is None else bias_pct,
        }
        if new["tea_pct"] <= 0:
            raise QCError("Allowable total error (TEa %) must be greater than zero")
        c.execute("UPDATE tests SET unit = ?, tea_pct = ?, bias_pct = ? WHERE name = ?",
                  (new["unit"], new["tea_pct"], new["bias_pct"], canonical))
        log_event("test_updated", f"{canonical}: {current['unit']}/{current['tea_pct']}/"
                  f"{current['bias_pct']} -> {new['unit']}/{new['tea_pct']}/{new['bias_pct']}",
                  operator, c)
        return get_test(canonical, c)


def get_test(name: str, conn: sqlite3.Connection | None = None) -> dict:
    with _use(conn) as c:
        canonical = resolve_test(name, c)
        test = dict(c.execute("SELECT * FROM tests WHERE name = ?", (canonical,)).fetchone())
        test["controls"] = [dict(r) for r in c.execute(
            "SELECT * FROM controls WHERE test = ? AND active = 1 ORDER BY level", (canonical,))]
    return test


def list_tests() -> list[dict]:
    with connect() as c:
        tests = [dict(r) for r in c.execute("SELECT * FROM tests ORDER BY rowid")]
        controls = [dict(r) for r in c.execute(
            "SELECT * FROM controls WHERE active = 1 ORDER BY level")]
    for test in tests:
        test["controls"] = [x for x in controls if x["test"] == test["name"]]
    return tests


# -------------------------------------------------------------------------- controls
def add_control(test: str, level: str, lot: str, mean: float, sd: float,
                operator: str | None = None, conn: sqlite3.Connection | None = None) -> dict:
    """Add a control lot. It becomes the active lot for that test and level."""
    level, lot = level.strip(), lot.strip()
    if not level or not lot:
        raise QCError("Level and lot number are required")
    if sd <= 0:
        raise QCError("SD must be greater than zero")
    with _use(conn) as c:
        canonical = resolve_test(test, c)
        if c.execute("SELECT 1 FROM controls WHERE test = ? AND level = ? COLLATE NOCASE "
                     "AND lot = ? COLLATE NOCASE", (canonical, level, lot)).fetchone():
            raise DuplicateError(f"Lot '{lot}' already exists for {canonical} / {level}")
        existing = c.execute("SELECT level FROM controls WHERE test = ? AND level = ? "
                             "COLLATE NOCASE LIMIT 1", (canonical, level)).fetchone()
        if existing:
            level = existing["level"]  # keep the original spelling of the level name
        c.execute("UPDATE controls SET active = 0 WHERE test = ? AND level = ? COLLATE NOCASE",
                  (canonical, level))
        cur = c.execute(
            "INSERT INTO controls (test, level, lot, mean, sd, active, created_at) "
            "VALUES (?, ?, ?, ?, ?, 1, ?)", (canonical, level, lot, mean, sd, now()))
        log_event("control_added",
                  f"{canonical} / {level} / lot {lot}: mean {mean}, SD {sd} (now active)",
                  operator, c)
        return dict(c.execute("SELECT * FROM controls WHERE id = ?", (cur.lastrowid,)).fetchone())


def list_controls(test: str | None = None) -> list[dict]:
    with connect() as c:
        if test:
            canonical = resolve_test(test, c)
            rows = c.execute("SELECT * FROM controls WHERE test = ? ORDER BY level, id",
                             (canonical,))
        else:
            rows = c.execute("SELECT * FROM controls ORDER BY test, level, id")
        return [dict(r) for r in rows]


def find_control(test: str, level: str, lot: str | None = None,
                 conn: sqlite3.Connection | None = None) -> dict:
    """The active control for a test/level, or the control with the given lot number."""
    with _use(conn) as c:
        canonical = resolve_test(test, c)
        if lot:
            row = c.execute("SELECT * FROM controls WHERE test = ? AND level = ? COLLATE NOCASE "
                            "AND lot = ? COLLATE NOCASE", (canonical, level.strip(), lot.strip()))
        else:
            row = c.execute("SELECT * FROM controls WHERE test = ? AND level = ? COLLATE NOCASE "
                            "AND active = 1", (canonical, level.strip()))
        found = row.fetchone()
    if found is None:
        what = f"lot '{lot}'" if lot else "an active control"
        raise NotFoundError(f"No {what} for {canonical} / {level}. Add one under Setup first.")
    return dict(found)


# --------------------------------------------------------------------------- results
def insert_result(conn: sqlite3.Connection, control_id: int, value: float, measured_at: str,
                  run_label: str, operator: str, comment: str | None) -> int:
    duplicate = conn.execute(
        "SELECT 1 FROM results WHERE control_id = ? AND measured_at = ? AND value = ? "
        "AND voided = 0", (control_id, measured_at, value)).fetchone()
    if duplicate:
        raise DuplicateError(f"A result of {value} at {measured_at} was already recorded")
    cur = conn.execute(
        "INSERT INTO results (control_id, value, measured_at, run_label, operator, comment, "
        "created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (control_id, value, measured_at, run_label, operator, comment or None, now()))
    return int(cur.lastrowid)


def add_run(test: str, values: dict[str, float], operator: str, measured_at: str,
            run_label: str, comment: str | None = None) -> list[int]:
    """Insert one result per level in a single transaction (all or nothing)."""
    ids = []
    with connect() as c:
        for level, value in values.items():
            control = find_control(test, level, conn=c)
            ids.append(insert_result(c, control["id"], value, measured_at, run_label,
                                     operator, comment))
        log_event("run_added", f"{test} run '{run_label}' result ids {ids}", operator, c)
    return ids


def fetch_results_df(test: str) -> pd.DataFrame:
    """All results of a test (including voided) joined with their control's mean/SD."""
    with connect() as c:
        canonical = resolve_test(test, c)
        rows = c.execute(
            "SELECT r.id, c.test, c.level, c.lot, c.id AS control_id, c.mean, c.sd, r.value, "
            "r.measured_at, r.run_label, r.operator, r.comment, r.corrective_action, "
            "r.action_by, r.action_at, r.voided, r.void_reason "
            "FROM results r JOIN controls c ON c.id = r.control_id WHERE c.test = ? "
            "ORDER BY r.measured_at, r.id", (canonical,)).fetchall()
    frame = pd.DataFrame([tuple(r) for r in rows], columns=RESULT_COLUMNS)
    return frame.reset_index(drop=True)


def _get_result(conn: sqlite3.Connection, result_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM results WHERE id = ?", (result_id,)).fetchone()
    if row is None:
        raise NotFoundError(f"Result {result_id} does not exist")
    return row


def add_corrective_action(result_id: int, action: str, operator: str) -> None:
    if not action.strip() or not operator.strip():
        raise QCError("Action text and operator are required")
    with connect() as c:
        _get_result(c, result_id)
        c.execute("UPDATE results SET corrective_action = ?, action_by = ?, action_at = ? "
                  "WHERE id = ?", (action.strip(), operator.strip(), now(), result_id))
        log_event("corrective_action", f"result {result_id}: {action.strip()}", operator, c)


def void_result(result_id: int, reason: str, operator: str) -> None:
    if not reason.strip() or not operator.strip():
        raise QCError("A reason and an operator are required to void a result")
    with connect() as c:
        row = _get_result(c, result_id)
        if row["voided"]:
            raise QCError(f"Result {result_id} is already voided")
        c.execute("UPDATE results SET voided = 1, void_reason = ?, voided_by = ?, voided_at = ? "
                  "WHERE id = ?", (reason.strip(), operator.strip(), now(), result_id))
        log_event("result_voided", f"result {result_id}: {reason.strip()}", operator, c)


def list_audit(limit: int = 200) -> list[dict]:
    with connect() as c:
        rows = c.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,))
        return [dict(r) for r in rows]
