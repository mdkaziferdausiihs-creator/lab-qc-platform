"""Configuration: network settings, limits and the synthetic *demo* definitions.

Real laboratory setups (tests, control lots, means and SDs) live in the SQLite
database and are entered through the dashboard. ``DEMO_TESTS`` is only used to
fill a separate demo database when the app is started with ``--demo``.
"""

from typing import Any

API_HOST = "127.0.0.1"
API_PORT = 8765
API_URL = f"http://{API_HOST}:{API_PORT}"
DASHBOARD_PORT = 8501

MIN_POINTS_FOR_SIGMA = 10  # minimum results per control level before sigma is shown
DEMO_DAYS = 30

# Synthetic and illustrative only. Each level is simulated around its mean; ``inject``
# maps day-index -> z-score so every rule has something to catch.
# tea_pct is the allowable total error and bias_pct the bias (e.g. from EQA/PT):
# use your own laboratory's current values for anything real.
DEMO_TESTS: dict[str, dict[str, Any]] = {
    "Glucose": {
        "unit": "mg/dL", "tea_pct": 8.0, "bias_pct": 0.5,
        "levels": {
            "Level 1": {"lot": "G1-2601", "mean": 100.0, "sd": 1.3, "seed": 1,
                        "inject": {8: 3.4, 14: 2.3, 15: 2.4, 20: 1.3, 21: 1.3, 22: 1.3, 23: 1.3}},
            "Level 2": {"lot": "G2-2601", "mean": 250.0, "sd": 3.2, "seed": 1001,
                        "inject": {14: -2.3}},
        },
    },
    "Potassium": {
        "unit": "mmol/L", "tea_pct": 7.5, "bias_pct": 1.0,
        "levels": {
            "Level 1": {"lot": "K1-2601", "mean": 4.0, "sd": 0.06, "seed": 5,
                        "inject": {7: -3.3, 22: 2.2, 23: 2.3}},
            "Level 2": {"lot": "K2-2601", "mean": 6.0, "sd": 0.09, "seed": 1005,
                        "inject": {22: 2.5}},
        },
    },
    "Sodium": {
        "unit": "mmol/L", "tea_pct": 2.9, "bias_pct": 0.5,
        "levels": {
            "Level 1": {"lot": "N1-2601", "mean": 140.0, "sd": 1.4, "seed": 16,
                        "inject": {15: 2.4, 16: -2.5}},
            "Level 2": {"lot": "N2-2601", "mean": 155.0, "sd": 1.5, "seed": 1016,
                        "inject": {15: -2.4}},
        },
    },
    "Creatinine": {
        "unit": "mg/dL", "tea_pct": 10.0, "bias_pct": 2.0,
        "levels": {
            "Level 1": {"lot": "C1-2601", "mean": 1.0, "sd": 0.03, "seed": 16,
                        "inject": {10: 1.4, 11: 1.4, 12: 1.4, 13: 1.4}},
            "Level 2": {"lot": "C2-2601", "mean": 4.0, "sd": 0.11, "seed": 1016,
                        "inject": {}},
        },
    },
    "CRP": {
        "unit": "mg/L", "tea_pct": 25.0, "bias_pct": 1.5,
        "levels": {
            "Level 1": {"lot": "R1-2601", "mean": 10.0, "sd": 0.5, "seed": 16,
                        "inject": {4: -3.3, 18: 2.3, 19: 2.4}},
            "Level 2": {"lot": "R2-2601", "mean": 50.0, "sd": 2.0, "seed": 1016,
                        "inject": {}},
        },
    },
    "RBS": {
        "unit": "mg/dL", "tea_pct": 8.0, "bias_pct": 0.5,
        "levels": {
            "Level 1": {"lot": "B1-2601", "mean": 150.0, "sd": 2.6, "seed": 1,
                        "inject": {6: 3.3, 12: -2.3, 13: -2.4, 21: 1.4, 22: 1.4, 23: 1.4, 24: 1.4}},
            "Level 2": {"lot": "B2-2601", "mean": 300.0, "sd": 5.0, "seed": 1001,
                        "inject": {10: -3.2}},
        },
    },
}
