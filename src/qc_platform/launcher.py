"""Command-line launcher: starts the Streamlit dashboard (which starts the API).

Works both from source (``python run.py``) and inside a PyInstaller-built app, where
Streamlit has to run in the same process because there is no separate Python to call.
"""

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from qc_platform.config import API_URL, DASHBOARD_PORT

DASHBOARD = Path(__file__).resolve().parent / "dashboard.py"
FROZEN = bool(getattr(sys, "frozen", False))


def base_dir() -> Path:
    """Where the ``data`` folder lives: next to the app when packaged, else the cwd."""
    return Path(sys.executable).resolve().parent if FROZEN else Path.cwd()


def selftest() -> int:
    """Run the dashboard script headlessly against a temporary demo database."""
    os.environ["QC_DB_PATH"] = str(Path(tempfile.mkdtemp()) / "selftest.db")
    os.environ["QC_SEED_DEMO"] = "1"
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(DASHBOARD), default_timeout=120).run()
    problems = [str(e.value) for e in at.exception] + [str(e.value) for e in at.error]
    if problems:
        print("SELFTEST FAILED")
        print(*problems, sep="\n")
        return 1
    print(f"SELFTEST OK ({len(at.metric)} metrics, {len(at.tabs)} tabs rendered)")
    return 0


def run_streamlit(port: int, env: dict[str, str]) -> int:
    if FROZEN:
        os.environ.update(env)
        from streamlit.web import cli as stcli

        sys.argv = ["streamlit", "run", str(DASHBOARD), "--global.developmentMode=false",
                    "--server.port", str(port)]
        return stcli.main()
    command = [sys.executable, "-m", "streamlit", "run", str(DASHBOARD),
               "--server.port", str(port)]
    try:
        return subprocess.call(command, env=env)
    except KeyboardInterrupt:
        return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="qc-platform", description="Launch the Lab QC Platform.")
    parser.add_argument("--demo", action="store_true",
                        help="use a separate database filled with synthetic demo data")
    parser.add_argument("--db", help="path of the SQLite database file")
    parser.add_argument("--port", type=int, default=DASHBOARD_PORT, help="dashboard port")
    parser.add_argument("--selftest", action="store_true", help="check the install and exit")
    args = parser.parse_args(argv)

    if args.selftest:
        return selftest()

    env = dict(os.environ)
    default_name = "demo.db" if args.demo else "qc.db"
    env["QC_DB_PATH"] = str(Path(args.db or env.get("QC_DB_PATH")
                                 or base_dir() / "data" / default_name).resolve())
    if args.demo:
        env["QC_SEED_DEMO"] = "1"

    print(f"Mode:      {'DEMO (synthetic data)' if args.demo else 'REAL data'}")
    print(f"Database:  {env['QC_DB_PATH']}")
    print(f"Dashboard: http://localhost:{args.port}")
    print(f"API docs:  {API_URL}/scalar  (available once the dashboard page has been opened)")
    if env.get("QC_PASSWORD"):
        print("Password:  required (QC_PASSWORD is set)")
    print("Press Ctrl+C or close this window to stop.\n")
    return run_streamlit(args.port, env)


if __name__ == "__main__":
    raise SystemExit(main())
