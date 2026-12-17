"""Levey-Jennings chart rendering (one panel per control level, current lot)."""

import matplotlib

matplotlib.use("Agg")  # render without a display (works on servers and in tests)
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402

from qc_platform import db  # noqa: E402
from qc_platform.rules import evaluate  # noqa: E402


def _draw_level(ax, control: dict, unit: str, frame: pd.DataFrame, show_xlabel: bool) -> None:
    mean, sd = control["mean"], control["sd"]
    ax.axhline(mean, color="green")
    for k, style, color in [(1, ":", "gray"), (2, "--", "orange"), (3, "-", "red")]:
        for sign in (1, -1):
            y = mean + sign * k * sd
            ax.axhline(y, color=color, linestyle=style)
            ax.text(1.005, y, f"{'+' if sign > 0 else '-'}{k}SD",
                    transform=ax.get_yaxis_transform(), va="center", fontsize=8)
    if frame.empty:
        ax.text(0.5, 0.5, "No results yet", transform=ax.transAxes, ha="center", va="center",
                color="gray")
    else:
        times = pd.to_datetime(frame["measured_at"])
        ax.plot(times, frame["value"], marker="o", color="black", linewidth=1)
        warn = frame["status"] == "WARNING"
        bad = frame["status"] == "REJECT"
        ax.scatter(times[warn], frame.loc[warn, "value"], color="orange", s=90, zorder=5,
                   label="Warning (1-2s)")
        ax.scatter(times[bad], frame.loc[bad, "value"], color="red", s=130, zorder=6,
                   label="Rejected")
        if warn.any() or bad.any():
            ax.legend(loc="upper left", fontsize=8)
    ax.set_ylim(mean - 3.6 * sd, mean + 3.6 * sd)
    ax.set_ylabel(unit)
    ax.set_title(f"{control['level']}  (lot {control['lot']}, mean {mean:g}, SD {sd:g})",
                 fontsize=10, loc="left")
    ax.grid(alpha=0.3)
    if not show_xlabel:
        ax.tick_params(labelbottom=False)


def make_chart(test: str) -> Figure:
    """Levey-Jennings chart for the active control lot of each level of a test."""
    info = db.get_test(test)
    controls = info["controls"]
    frame = evaluate(info["name"])
    panels = max(len(controls), 1)
    fig, axes = plt.subplots(panels, 1, figsize=(11, 3.6 * panels + 0.6), squeeze=False)
    for i, control in enumerate(controls):
        subset = frame[(frame["control_id"] == control["id"]) & (frame["voided"] == 0)]
        _draw_level(axes[i][0], control, info["unit"], subset, show_xlabel=(i == panels - 1))
    if not controls:
        axes[0][0].text(0.5, 0.5, "No control lots set up for this test", ha="center",
                        va="center", transform=axes[0][0].transAxes, color="gray")
    fig.suptitle(f"Levey-Jennings: {info['name']} ({info['unit']})", fontweight="bold")
    fig.autofmt_xdate()
    fig.tight_layout()
    return fig
