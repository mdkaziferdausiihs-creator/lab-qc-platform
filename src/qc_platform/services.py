"""Application logic that combines storage, rules and sigma: submitting runs, CSV import,
summaries and rankings."""

import math
from typing import Any

import pandas as pd

from qc_platform import db
from qc_platform.rules import evaluate
from qc_platform.sigma import sigma_metrics

SEVERITY = {"OK": 0, "WARNING": 1, "REJECT": 2}
PUBLIC_COLUMNS = [
    "id", "measured_at", "run_label", "level", "lot", "value", "z", "status", "violations",
    "operator", "comment", "corrective_action", "action_by", "action_at", "voided", "void_reason",
]


def format_time(value: Any = None) -> str:
    """Normalise a datetime-like value to 'YYYY-MM-DD HH:MM:SS' (now if empty)."""
    missing = value is None or (isinstance(value, float) and math.isnan(value))
    if missing or str(value).strip() == "":
        return db.now()
    try:
        return pd.Timestamp(value).strftime("%Y-%m-%d %H:%M:%S")
    except (ValueError, TypeError) as error:
        raise db.QCError(f"Cannot read date/time '{value}'") from error


def to_records(frame: pd.DataFrame) -> list[dict]:
    """JSON-safe records (NaN -> None) with a stable column set."""
    out = frame.reindex(columns=PUBLIC_COLUMNS).copy()
    out["z"] = out["z"].round(2)
    out["voided"] = out["voided"].astype(bool)
    return out.astype(object).where(pd.notna(out), None).to_dict("records")


def run_action(status: str, violations: str) -> str:
    if status == "REJECT":
        return ("STOP. Do not report patient results until the problem is investigated and a "
                f"corrective action is recorded. Rule(s) violated: {violations}.")
    if status == "WARNING":
        return "Warning (a result is beyond 2 SD). Review the recent trend before continuing."
    return "In control. OK to proceed."


def submit_run(test: str, values: dict[str, float], operator: str, measured_at: Any = None,
               run_label: str | None = None, comment: str | None = None) -> dict:
    """Record one control result per level for the same analytical run and evaluate it."""
    if not values:
        raise db.QCError("Enter at least one control value")
    operator = (operator or "").strip()
    if not operator:
        raise db.QCError("Operator name is required")
    for level, value in values.items():
        if not math.isfinite(value):
            raise db.QCError(f"Value for {level} must be a finite number")
    canonical = db.resolve_test(test)
    when = format_time(measured_at)
    label = (run_label or "").strip() or when[:16]
    ids = db.add_run(canonical, values, operator, when, label, comment)
    evaluated = evaluate(canonical)
    new_rows = evaluated[evaluated["id"].isin(ids)]
    overall = max(new_rows["status"], key=lambda s: SEVERITY.get(s, 0))
    rules = ", ".join(dict.fromkeys(v for v in new_rows["violations"] if v))
    return {
        "test": canonical, "run_label": label, "measured_at": when,
        "overall_status": overall, "action": run_action(overall, rules),
        "results": to_records(new_rows),
    }


def _cell(row: dict, key: str) -> Any:
    value = row.get(key)
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    if isinstance(value, str) and not value.strip():
        return None
    return value


def import_rows(rows: list[dict], default_operator: str = "csv-import") -> dict:
    """Import result rows (e.g. from a CSV). Valid rows are saved; bad rows are reported.

    Columns: test, level, value (required); measured_at, operator, run_label, lot, comment.
    """
    imported, errors = 0, []
    with db.connect() as conn:
        for number, raw in enumerate(rows, start=1):
            row = {str(k).strip().lower(): v for k, v in raw.items()}
            try:
                test, level = _cell(row, "test"), _cell(row, "level")
                raw_value = _cell(row, "value")
                if test is None or level is None or raw_value is None:
                    raise db.QCError("test, level and value are required")
                try:
                    value = float(raw_value)
                except (TypeError, ValueError) as error:
                    raise db.QCError(f"value '{raw_value}' is not a number") from error
                if not math.isfinite(value):
                    raise db.QCError("value must be a finite number")
                canonical = db.resolve_test(str(test), conn)
                control = db.find_control(canonical, str(level), _cell(row, "lot"), conn)
                when = format_time(_cell(row, "measured_at"))
                label = str(_cell(row, "run_label") or when[:16])
                operator = str(_cell(row, "operator") or default_operator)
                db.insert_result(conn, control["id"], value, when, label, operator,
                                 _cell(row, "comment"))
                imported += 1
            except db.QCError as error:
                errors.append({"row": number, "error": str(error)})
        db.log_event("import", f"{imported} imported, {len(errors)} rejected rows",
                     default_operator, conn)
    return {"imported": imported, "skipped": len(errors), "errors": errors}


def test_summary(test: str) -> dict:
    """Counts, latest status and sigma for a test."""
    frame = evaluate(test)
    sigma = sigma_metrics(test)
    counts = {k: int(v) for k, v in frame["status"].value_counts().items()}
    live = frame[frame["voided"] == 0]
    pending = live[(live["status"] == "REJECT") & (live["corrective_action"].isna())]
    latest = live["status"].iloc[-1] if len(live) else None
    return {
        **sigma, "n": int(len(live)), "counts": counts, "latest_status": latest,
        "pending_actions": int(len(pending)),
    }


def sigma_ranking() -> list[dict]:
    """All tests ranked by sigma, best first. Tests without enough data come last."""
    rows = [sigma_metrics(t["name"]) for t in db.list_tests()]
    rows.sort(key=lambda r: (r["sigma"] is None, -(r["sigma"] or 0)))
    for rank, row in enumerate(rows, start=1):
        row["rank"] = rank
    return rows
