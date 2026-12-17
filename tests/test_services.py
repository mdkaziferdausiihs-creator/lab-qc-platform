import pytest

from qc_platform import db, services


def test_submit_in_control_run(lab):
    reply = services.submit_run(lab, {"Level 1": 100.0, "Level 2": 250.0}, "A. Rahman")
    assert reply["overall_status"] == "OK"
    assert len(reply["results"]) == 2
    assert reply["action"].startswith("In control")


def test_submit_rejected_run_explains_the_rule(lab):
    reply = services.submit_run(lab, {"Level 1": 110.0}, "A. Rahman")
    assert reply["overall_status"] == "REJECT"
    assert "1-3s" in reply["action"]


def test_cross_level_rule_found_when_levels_share_a_run(lab):
    reply = services.submit_run(lab, {"Level 1": 105.0, "Level 2": 238.0}, "op")
    assert reply["overall_status"] == "REJECT"
    assert "R-4s (levels)" in reply["action"]


def test_operator_is_required(lab):
    with pytest.raises(db.QCError):
        services.submit_run(lab, {"Level 1": 100.0}, "  ")
    with pytest.raises(db.QCError):
        services.submit_run(lab, {}, "op")


def test_bad_values_are_rejected(lab):
    with pytest.raises(db.QCError):
        services.submit_run(lab, {"Level 1": float("nan")}, "op")
    with pytest.raises(db.QCError):
        services.submit_run(lab, {"Level 1": 100.0}, "op", measured_at="not a date")


def test_import_rows_reports_each_problem(lab):
    rows = [
        {"test": "Glucose", "level": "Level 1", "value": 100.5,
         "measured_at": "2026-12-01 08:00", "operator": "A. Rahman"},
        {"test": "Nope", "level": "Level 1", "value": 100.0},
        {"test": "Glucose", "level": "Level 1", "value": "abc"},
        {"test": "Glucose", "level": "Level 1"},
        {"test": "Glucose", "level": "Level 7", "value": 1},
        {"test": "Glucose", "level": "Level 1", "value": 100.5,
         "measured_at": "2026-12-01 08:00"},
    ]
    summary = services.import_rows(rows)
    assert summary["imported"] == 1
    assert summary["skipped"] == 5
    assert [e["row"] for e in summary["errors"]] == [2, 3, 4, 5, 6]
    saved = db.fetch_results_df(lab).iloc[0]
    assert saved["operator"] == "A. Rahman" and saved["value"] == 100.5


def test_import_pairs_levels_by_measured_time(lab):
    rows = [
        {"test": "glucose", "level": "level 1", "value": 105.0, "measured_at": "2026-12-01 08:00"},
        {"test": "glucose", "level": "level 2", "value": 238.0, "measured_at": "2026-12-01 08:00"},
    ]
    assert services.import_rows(rows)["imported"] == 2
    summary = services.test_summary(lab)
    assert summary["counts"]["REJECT"] == 2


def test_summary_tracks_pending_actions(lab):
    services.submit_run(lab, {"Level 1": 110.0}, "op")
    assert services.test_summary(lab)["pending_actions"] == 1
    result_id = int(db.fetch_results_df(lab).iloc[0]["id"])
    db.add_corrective_action(result_id, "Recalibrated", "op")
    assert services.test_summary(lab)["pending_actions"] == 0


def test_sigma_ranking_puts_tests_without_data_last(lab):
    db.add_test("Sodium", "mmol/L", 3.0)
    ranking = services.sigma_ranking()
    assert [r["rank"] for r in ranking] == [1, 2]
