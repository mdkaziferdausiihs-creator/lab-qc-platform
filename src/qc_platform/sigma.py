"""Sigma-metric calculations for analytical performance."""

from typing import Any

from qc_platform import db
from qc_platform.config import MIN_POINTS_FOR_SIGMA
from qc_platform.rules import evaluate


def calculate_sigma(tea_pct: float, bias_pct: float, cv_pct: float) -> float:
    """Sigma = (allowable total error % - |bias %|) / CV %."""
    if cv_pct <= 0:
        raise ValueError("CV must be positive")
    return (tea_pct - abs(bias_pct)) / cv_pct


def grade(sigma: float | None) -> tuple[str, str]:
    """Return a performance label and an illustrative QC suggestion for a sigma value."""
    if sigma is None:
        return "Not enough data", f"Need at least {MIN_POINTS_FOR_SIGMA} results per level"
    if sigma >= 6:
        return "World class", "Simple QC rule is enough (e.g. 1-3s)"
    if sigma >= 5:
        return "Excellent", "Multirule QC (1-3s / 2-2s / R-4s)"
    if sigma >= 4:
        return "Good", "Multirule QC, consider more controls per run"
    if sigma >= 3:
        return "Marginal", "Full multirule + frequent QC; reduce bias/CV"
    return "Poor", "Method needs improvement; maximum QC until fixed"


def sigma_metrics(test: str) -> dict[str, Any]:
    """Sigma per control level (current lot) and overall (the lowest level) for a test.

    CV comes from the observed results of the active control lot. Bias is the value
    entered for the test (for example from EQA / proficiency testing).
    """
    info = db.get_test(test)
    frame = evaluate(info["name"])
    levels = []
    for control in info["controls"]:
        values = frame[(frame["control_id"] == control["id"]) & (frame["voided"] == 0)]["value"]
        entry: dict[str, Any] = {"level": control["level"], "lot": control["lot"],
                                 "n": int(len(values)), "cv_pct": None, "sigma": None}
        if len(values) >= MIN_POINTS_FOR_SIGMA and values.mean() != 0:
            cv = float(values.std() / values.mean() * 100)
            entry["cv_pct"] = round(cv, 2)
            if cv > 0:
                entry["sigma"] = round(calculate_sigma(info["tea_pct"], info["bias_pct"], cv), 2)
        levels.append(entry)
    known = [lv["sigma"] for lv in levels if lv["sigma"] is not None]
    sigma = min(known) if known else None
    label, advice = grade(sigma)
    return {
        "test": info["name"], "unit": info["unit"], "tea_pct": info["tea_pct"],
        "bias_pct": info["bias_pct"], "levels": levels, "sigma": sigma,
        "grade": label, "suggestion": advice,
    }
