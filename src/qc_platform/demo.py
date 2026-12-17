"""Synthetic demo data (two control levels per test) for trying the app safely."""

import numpy as np
import pandas as pd

from qc_platform import db
from qc_platform.config import DEMO_DAYS, DEMO_TESTS

OPERATORS = ("A. Rahman", "S. Akter")


def level_values(level: dict) -> np.ndarray:
    """Deterministic synthetic results for one control level, with injected problems."""
    rng = np.random.default_rng(level["seed"])
    values = rng.normal(level["mean"], level["sd"], DEMO_DAYS)
    for index, z_score in level["inject"].items():
        values[index] = level["mean"] + z_score * level["sd"]
    return values


def demo_runs(name: str, end: pd.Timestamp | None = None) -> list[dict]:
    """One run per day: {'when': 'YYYY-MM-DD 08:00:00', 'values': {level: value}}."""
    config = DEMO_TESTS[name]
    if end is None:
        end = pd.Timestamp.today().normalize() - pd.Timedelta(days=1)
    days = pd.date_range(end=end, periods=DEMO_DAYS)
    series = {lv: level_values(cfg) for lv, cfg in config["levels"].items()}
    return [
        {"when": f"{day:%Y-%m-%d} 08:00:00",
         "values": {lv: round(float(vals[i]), 3) for lv, vals in series.items()}}
        for i, day in enumerate(days)
    ]


def seed_demo() -> bool:
    """Fill an EMPTY database with demo data. Returns True if anything was added."""
    if db.list_tests():
        return False
    with db.connect() as conn:
        for name, config in DEMO_TESTS.items():
            db.add_test(name, config["unit"], config["tea_pct"], config["bias_pct"],
                        operator="demo", conn=conn)
            for level, cfg in config["levels"].items():
                db.add_control(name, level, cfg["lot"], cfg["mean"], cfg["sd"],
                               operator="demo", conn=conn)
            for day, run in enumerate(demo_runs(name)):
                operator = OPERATORS[day % len(OPERATORS)]
                for level, value in run["values"].items():
                    control = db.find_control(name, level, conn=conn)
                    db.insert_result(conn, control["id"], value, run["when"],
                                     run["when"][:16], operator, None)
        db.log_event("demo_seeded", "Synthetic demo data created", "demo", conn)
    return True
