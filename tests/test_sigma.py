import pytest

from qc_platform import db
from qc_platform.sigma import calculate_sigma, grade, sigma_metrics


def test_calculate_sigma_basic():
    assert calculate_sigma(tea_pct=8, bias_pct=0, cv_pct=2) == 4


def test_calculate_sigma_uses_absolute_bias():
    assert calculate_sigma(10, 2, 2) == calculate_sigma(10, -2, 2) == 4


def test_calculate_sigma_rejects_non_positive_cv():
    with pytest.raises(ValueError):
        calculate_sigma(8, 0, 0)


@pytest.mark.parametrize("sigma, label", [
    (6.5, "World class"), (5.0, "Excellent"), (4.0, "Good"), (3.0, "Marginal"),
    (2.9, "Poor"), (None, "Not enough data"),
])
def test_grade_thresholds(sigma, label):
    assert grade(sigma)[0] == label


def test_sigma_needs_enough_data(lab):
    metrics = sigma_metrics(lab)
    assert metrics["sigma"] is None
    assert metrics["grade"] == "Not enough data"


def test_sigma_from_observed_cv(lab):
    level_1 = [99.0, 101.5, 100.2, 98.7, 102.1, 100.9, 99.4, 101.0, 100.3, 99.8, 100.6, 99.1]
    for i, value in enumerate(level_1):
        db.add_run(lab, {"Level 1": value}, "tester", f"2026-12-{i + 1:02d} 08:00:00",
                   f"run{i}")
    metrics = sigma_metrics(lab)
    level = next(lv for lv in metrics["levels"] if lv["level"] == "Level 1")
    import numpy as np
    cv = float(np.std(level_1, ddof=1) / np.mean(level_1) * 100)
    assert level["sigma"] == round(calculate_sigma(8.0, 0.5, cv), 2)
    other = next(lv for lv in metrics["levels"] if lv["level"] == "Level 2")
    assert other["sigma"] is None
    assert metrics["sigma"] == level["sigma"]
