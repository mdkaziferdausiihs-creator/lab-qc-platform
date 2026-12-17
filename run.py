"""One-command launcher:  python run.py"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from qc_platform.launcher import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
