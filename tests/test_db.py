import pytest

from qc_platform import db


def test_resolve_test_is_case_insensitive(lab):
    assert db.resolve_test("glucose") == "Glucose"


def test_unknown_test(lab):
    with pytest.raises(db.NotFoundError):
        db.resolve_test("nope")


def test_duplicate_test_and_lot(lab):
    with pytest.raises(db.DuplicateError):
        db.add_test("GLUCOSE", "mg/dL", 8)
    with pytest.raises(db.DuplicateError):
        db.add_control("Glucose", "level 1", "lot-a", 100, 2)


def test_validation(lab):
    with pytest.raises(db.QCError):
        db.add_test("X", "", tea_pct=0)
    with pytest.raises(db.QCError):
        db.add_control("Glucose", "Level 1", "NEW", 100, 0)


def test_new_lot_becomes_active_and_old_lot_is_kept(lab):
    db.add_control("Glucose", "level 1", "LOT-C", mean=101.0, sd=2.2)
    controls = db.list_controls("Glucose")
    level_1 = [c for c in controls if c["level"] == "Level 1"]
    assert {c["lot"]: c["active"] for c in level_1} == {"LOT-A": 0, "LOT-C": 1}
    assert db.find_control("Glucose", "Level 1")["lot"] == "LOT-C"
    assert db.find_control("Glucose", "Level 1", lot="lot-a")["id"] == level_1[0]["id"]


def test_add_run_is_all_or_nothing(lab):
    with pytest.raises(db.NotFoundError):
        db.add_run(lab, {"Level 1": 100.0, "Level 9": 1.0}, "op", "2026-12-01 08:00:00", "r1")
    assert db.fetch_results_df(lab).empty


def test_duplicate_result_is_rejected(lab):
    db.add_run(lab, {"Level 1": 100.0}, "op", "2026-12-01 08:00:00", "r1")
    with pytest.raises(db.DuplicateError):
        db.add_run(lab, {"Level 1": 100.0}, "op", "2026-12-01 08:00:00", "r1")


def test_corrective_action_void_and_audit(lab):
    [result_id] = db.add_run(lab, {"Level 1": 120.0}, "op", "2026-12-01 08:00:00", "r1")
    db.add_corrective_action(result_id, "Reran control with fresh vial", "A. Rahman")
    row = db.fetch_results_df(lab).iloc[0]
    assert row["corrective_action"] == "Reran control with fresh vial"
    assert row["action_by"] == "A. Rahman"

    db.void_result(result_id, "Wrong vial", "A. Rahman")
    assert db.fetch_results_df(lab).iloc[0]["voided"] == 1
    with pytest.raises(db.QCError):
        db.void_result(result_id, "again", "A. Rahman")
    with pytest.raises(db.QCError):
        db.void_result(result_id + 1, "x", "A. Rahman")

    events = [e["event"] for e in db.list_audit()]
    assert {"test_added", "control_added", "run_added", "corrective_action",
            "result_voided"} <= set(events)


def test_results_are_never_deleted(lab):
    [result_id] = db.add_run(lab, {"Level 1": 100.0}, "op", "2026-12-01 08:00:00", "r1")
    db.void_result(result_id, "test", "op")
    assert len(db.fetch_results_df(lab)) == 1
