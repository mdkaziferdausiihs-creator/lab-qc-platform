import pandas as pd

from qc_platform.rules import across_levels, evaluate_results, westgard


def flags_at(z, index, **kwargs):
    return westgard(z, **kwargs)[index]


def build(rows):
    """rows: (control_id, level, run_label, value, mean, sd[, voided])"""
    records = []
    for i, row in enumerate(rows):
        control_id, level, run, value, mean, sd, *rest = row
        records.append({"id": i, "control_id": control_id, "level": level, "run_label": run,
                        "value": value, "mean": mean, "sd": sd,
                        "voided": rest[0] if rest else 0})
    return pd.DataFrame(records)


def test_in_control_series_has_no_violations():
    assert all(f == [] for f in westgard([0.1, -0.4, 0.8, -0.2, 0.5]))


def test_1_3s_single_outlier():
    assert "1-3s" in flags_at([0, 0, 3.5], 2)
    assert "1-3s" in flags_at([0, 0, -3.5], 2)


def test_2_2s_two_consecutive_same_side():
    assert "2-2s" in flags_at([0, 2.2, 2.4], 2)
    assert "2-2s" in flags_at([0, -2.2, -2.4], 2)


def test_r_4s_opposite_sides_and_can_be_disabled():
    flags = flags_at([0, 2.4, -2.5], 2)
    assert "R-4s" in flags and "2-2s" not in flags
    assert "R-4s" not in flags_at([0, 2.4, -2.5], 2, r4s=False)


def test_4_1s_needs_four_in_a_row():
    assert "4-1s" in flags_at([1.2, 1.3, 1.1, 1.4], 3)
    assert "4-1s" not in flags_at([1.2, 1.3, 1.1], 2)
    assert "4-1s" not in flags_at([1.2, 1.3, 0.5, 1.4], 3)


def test_10x_needs_ten_on_same_side():
    assert "10x" in flags_at([0.1] * 10, 9)
    assert "10x" not in flags_at([0.1] * 9 + [-0.1], 9)


def test_across_levels_rules():
    assert across_levels([(0.1, -0.2)]) == [[]]
    assert across_levels([(2.4, 2.6)]) == [["2-2s (levels)"]]
    assert across_levels([(2.4, -2.6)]) == [["R-4s (levels)"]]
    flags = across_levels([(1.2, 1.3), (1.1, 1.4)])
    assert flags[0] == [] and flags[1] == ["4-1s (levels)"]


def test_single_level_statuses():
    frame = build([(1, "L1", "a", 100.0, 100, 2), (1, "L1", "b", 105.0, 100, 2),
                   (1, "L1", "c", 107.0, 100, 2)])
    assert list(evaluate_results(frame)["status"]) == ["OK", "WARNING", "REJECT"]


def test_two_levels_cross_level_r_4s_flags_both_results():
    frame = build([(1, "Level 1", "r1", 105.0, 100, 2), (2, "Level 2", "r1", 238.0, 250, 5)])
    result = evaluate_results(frame)
    assert list(result["status"]) == ["REJECT", "REJECT"]
    assert all("R-4s (levels)" in v for v in result["violations"])


def test_two_levels_do_not_use_consecutive_r_4s_within_a_level():
    frame = build([(1, "Level 1", "r1", 104.8, 100, 2), (2, "Level 2", "r1", 250.0, 250, 5),
                   (1, "Level 1", "r2", 95.2, 100, 2), (2, "Level 2", "r2", 250.0, 250, 5)])
    assert list(evaluate_results(frame)["status"]) == ["WARNING", "OK", "WARNING", "OK"]


def test_voided_results_are_ignored_by_the_rules():
    frame = build([(1, "L1", "a", 100.0, 100, 2), (1, "L1", "b", 110.0, 100, 2, 1),
                   (1, "L1", "c", 100.0, 100, 2)])
    assert list(evaluate_results(frame)["status"]) == ["OK", "VOID", "OK"]


def test_new_control_lot_restarts_the_series():
    frame = build([(1, "Level 1", "a", 104.8, 100, 2), (2, "Level 1", "b", 104.8, 100, 2)])
    result = evaluate_results(frame)
    assert list(result["violations"]) == ["", ""]  # no 2-2s across different lots


def test_empty_frame():
    assert evaluate_results(build([])).empty
