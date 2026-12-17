"""Build a standalone app (no Python needed to run it) with PyInstaller.

    pip install pyinstaller
    python scripts/build_app.py

Output: dist/LabQC/  (run LabQC.exe on Windows). Build on the operating system you want
to run it on: a Windows .exe has to be built on Windows.
"""

import os
import sys
from pathlib import Path

import PyInstaller.__main__

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"
DASHBOARD = ROOT / "src" / "qc_platform" / "dashboard.py"

# Every module of the package, listed explicitly: dashboard.py is loaded by Streamlit at
# run time, so PyInstaller cannot discover what it imports on its own.
MODULES = sorted(f"qc_platform.{path.stem}" for path in (ROOT / "src" / "qc_platform").glob("*.py")
                 if path.stem != "__main__")

PyInstaller.__main__.run([
    str(ROOT / "run.py"),
    "--name", "LabQC",
    "--noconfirm",
    "--onedir",
    "--paths", str(ROOT / "src"),
    "--specpath", str(BUILD),
    "--workpath", str(BUILD / "work"),
    "--distpath", str(ROOT / "dist"),
    # Streamlit runs dashboard.py from source, so ship it as a data file ...
    "--add-data", f"{DASHBOARD}{os.pathsep}qc_platform",
    # ... and make sure everything it imports is bundled.
    *[arg for module in MODULES for arg in ("--hidden-import", module)],
    "--collect-submodules", "uvicorn",
    "--collect-all", "streamlit",
    "--copy-metadata", "streamlit",
    "--collect-all", "scalar_fastapi",
])
print("\nBuilt:", ROOT / "dist" / "LabQC", file=sys.stderr)
