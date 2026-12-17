"""Westgard multirule quality-control logic, within and across control levels."""

import numpy as np
import pandas as pd

from qc_platform import db


def westgard(z: list[float], r4s: bool = True) -> list[list[str]]:
    """Rules violated at each point of ONE control level's z-score series.

      1-3s  one result beyond +/-3 SD
      2-2s  two consecutive results beyond 2 SD on the same side
      R-4s  two consecutive results more than 4 SD apart (skipped when ``r4s`` is False,
            which is used when two levels are available and R-4s is checked across levels)
      4-1s  four consecutive results beyond 1 SD on the same side
      10x   ten consecutive results on the same side of the mean
    """
    flags: list[list[str]] = [[] for _ in z]
    for i in range(len(z)):
        if abs(z[i]) > 3:
            flags[i].append("1-3s")
        if i >= 1:
            if (z[i] > 2 and z[i - 1] > 2) or (z[i] < -2 and z[i - 1] < -2):
                flags[i].append("2-2s")
            if r4s and ((z[i] > 2 and z[i - 1] < -2) or (z[i] < -2 and z[i - 1] > 2)):
                flags[i].append("R-4s")
        if i >= 3:
            last4 = z[i - 3:i + 1]
            if all(v > 1 for v in last4) or all(v < -1 for v in last4):
                flags[i].append("4-1s")
        if i >= 9:
            last10 = z[i - 9:i + 1]
            if all(v > 0 for v in last10) or all(v < 0 for v in last10):
                flags[i].append("10x")
    return flags


def across_levels(pairs: list[tuple[float, float]]) -> list[list[str]]:
    """Rules across two control levels. ``pairs`` holds (z level A, z level B) per run.

      2-2s (levels)  both levels beyond 2 SD on the same side in one run
      R-4s (levels)  one level beyond +2 SD and the other beyond -2 SD in one run
      4-1s (levels)  the last two runs, both levels, all beyond 1 SD on the same side
    """
    flags: list[list[str]] = [[] for _ in pairs]
    for i, (a, b) in enumerate(pairs):
        if (a > 2 and b > 2) or (a < -2 and b < -2):
            flags[i].append("2-2s (levels)")
        if (a > 2 and b < -2) or (a < -2 and b > 2):
            flags[i].append("R-4s (levels)")
        if i >= 1:
            last4 = [pairs[i - 1][0], pairs[i - 1][1], a, b]
            if all(v > 1 for v in last4) or all(v < -1 for v in last4):
                flags[i].append("4-1s (levels)")
    return flags


def evaluate_results(frame: pd.DataFrame) -> pd.DataFrame:
    """Add ``z``, ``violations`` and ``status`` (OK / WARNING / REJECT / VOID) columns.

    ``frame`` needs: control_id, level, run_label, value, mean, sd, voided, in time order.
    Each control lot is evaluated as its own series, so rules restart when a lot changes.
    Rows sharing a ``run_label`` are treated as one analytical run for the cross-level rules.
    """
    out = frame.copy().reset_index(drop=True)
    if out.empty:
        out["z"], out["violations"], out["status"] = [], [], []
        return out
    out["z"] = (out["value"] - out["mean"]) / out["sd"]
    flags: dict[int, list[str]] = {i: [] for i in out.index}

    live = out[out["voided"] == 0]
    levels = sorted(live["level"].unique())
    multi_level = len(levels) >= 2

    for _, group in live.groupby("control_id", sort=False):
        series = westgard(list(group["z"]), r4s=not multi_level)
        for idx, found in zip(group.index, series, strict=True):
            flags[idx].extend(found)

    if multi_level:
        level_a, level_b = levels[:2]
        pairs: list[tuple[float, float]] = []
        index_pairs: list[tuple[int, int]] = []
        for label in live["run_label"].drop_duplicates():
            run = live[live["run_label"] == label]
            run_a, run_b = run[run["level"] == level_a], run[run["level"] == level_b]
            if run_a.empty or run_b.empty:
                continue
            ia, ib = run_a.index[-1], run_b.index[-1]
            pairs.append((out.at[ia, "z"], out.at[ib, "z"]))
            index_pairs.append((ia, ib))
        for (ia, ib), found in zip(index_pairs, across_levels(pairs), strict=True):
            flags[ia].extend(found)
            flags[ib].extend(found)

    out["violations"] = [", ".join(dict.fromkeys(flags[i])) for i in out.index]
    out["status"] = np.select(
        [out["voided"] == 1, out["violations"] != "", out["z"].abs() > 2],
        ["VOID", "REJECT", "WARNING"], default="OK",
    )
    return out


def evaluate(test: str) -> pd.DataFrame:
    """Evaluate every stored result of a test."""
    return evaluate_results(db.fetch_results_df(test))
