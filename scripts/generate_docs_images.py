"""Regenerate the images used in the README:  python scripts/generate_docs_images.py

Uses a temporary demo database, so it never touches your real data.
"""

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ["QC_DB_PATH"] = str(Path(tempfile.mkdtemp()) / "docs.db")

import matplotlib.pyplot as plt  # noqa: E402

from qc_platform import demo, services  # noqa: E402
from qc_platform.charts import make_chart  # noqa: E402

OUT = ROOT / "docs" / "images"
OUT.mkdir(parents=True, exist_ok=True)
demo.seed_demo()

fig = make_chart("Glucose")
fig.savefig(OUT / "levey_jennings_glucose.png", dpi=130)
plt.close(fig)

rows = [r for r in services.sigma_ranking() if r["sigma"] is not None][::-1]
fig, ax = plt.subplots(figsize=(8, 3.8))
colors = ["#d62728" if r["sigma"] < 3 else "#ff7f0e" if r["sigma"] < 4 else "#2ca02c" for r in rows]
ax.barh([r["test"] for r in rows], [r["sigma"] for r in rows], color=colors)
ax.axvline(3, color="gray", linestyle="--", linewidth=1)
ax.axvline(6, color="gray", linestyle="--", linewidth=1)
ax.set_xlabel("Sigma (lowest control level; higher is better)")
ax.set_title("Sigma metrics by test (synthetic demo data)")
fig.tight_layout()
fig.savefig(OUT / "sigma_ranking.png", dpi=130)
print("Saved images to", OUT)
