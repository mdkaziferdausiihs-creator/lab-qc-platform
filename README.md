# Lab QC Platform

[![CI](https://github.com/mdkaziferdausiihs-creator/lab-qc-platform/actions/workflows/ci.yml/badge.svg)](https://github.com/mdkaziferdausiihs-creator/lab-qc-platform/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)

A laboratory quality-control (QC) tool built by a medical technologist: enter daily control results, get an instant **Westgard multirule** decision across **two control levels**, see **Levey-Jennings charts** and **sigma metrics**, and keep a record of **who ran what, with which lot, and what was done about failures**. A **FastAPI** backend, a **Streamlit** dashboard and a **SQLite** database, all in one project.

> **Not validated for clinical use.** This is an educational / portfolio project. Before relying on it for real decisions, your laboratory director or quality manager must validate it against your own procedures and accreditation requirements. Never enter patient identifiers: QC data does not need them.

![Levey-Jennings chart, two levels](docs/images/levey_jennings_glucose.png)

<!-- Add a screenshot of the dashboard here: docs/images/dashboard.png -->

## Features

- **Two control levels** per test, with Westgard rules **within** each level (1-3s, 2-2s, 4-1s, 10x) and **across** levels in the same run (2-2s, R-4s, 4-1s), plus a 1-2s warning.
- **Real data entry**: enter a whole run (both levels) in one form, or **import a CSV** (e.g. an analyzer or LIS export).
- **Control lots**: set each lot's mean and SD from your own data. Adding a new lot restarts the rules for that lot; old lots and results are kept.
- **Traceability**: every result stores operator, date/time, lot, comment and run label. Rejected runs are flagged *Needs action* until a **corrective action** is recorded.
- **No silent edits**: results are never deleted. A wrong result is **voided** with a reason, and every change is written to an **audit log**.
- **Levey-Jennings charts** (one panel per level) and **sigma metrics** with a ranking of all your tests.
- **Persistent SQLite database**, CSV export, optional shared password, and a documented REST API ([Scalar](https://scalar.com) docs).
- **Demo mode** with synthetic data, safely separate from your real database.
- Tested (pytest), linted (ruff) and checked by GitHub Actions on Python 3.10-3.12.

## Quick start

```bash
git clone https://github.com/mdkaziferdausiihs-creator/lab-qc-platform.git
cd lab-qc-platform

python -m venv .venv
# Windows:  .venv\Scripts\activate        macOS/Linux:  source .venv/bin/activate

pip install -r requirements.txt
python run.py --demo      # explore with synthetic data
python run.py             # your real data (stored in data/qc.db)
```

Open **http://localhost:8501**. The API docs are at http://127.0.0.1:8765/scalar (open the dashboard page first, because it starts the API). Stop with `Ctrl+C`.

| Command | What it does |
|---|---|
| `python run.py --demo` | Demo mode: 6 tests, 2 levels, 30 days of synthetic data in `data/demo.db` |
| `python run.py` | Real mode: your own data in `data/qc.db` (starts empty) |
| `python run.py --db D:\lab\qc.db` | Use a database file at a path of your choice |
| `python run.py --port 8600` | Use a different dashboard port |

## Setting up your own lab (first time)

1. Run `python run.py` and open the dashboard. Type **your name** in the sidebar (stored with every result).
2. **Setup → Add a test**: name, unit, allowable total error (TEa %) and bias % (for example from EQA / proficiency testing).
3. **Setup → Add a control lot**: test, level (e.g. `Level 1`), lot number, and the **mean and SD established in your own laboratory** for that lot. Repeat for each level.
4. **Enter results**: type the value for each level of the run and press *Save and evaluate*. You get OK / WARNING / REJECT immediately, with the rule that fired and what to do.
5. If a run is rejected, record what was done under **Results & actions → Record a corrective action**.

### Importing a CSV

Download the template from **Import / export**. Required columns: `test`, `level`, `value`. Optional: `measured_at`, `operator`, `run_label`, `lot`, `comment`.

```csv
test,level,value,measured_at,operator,run_label,lot,comment
Glucose,Level 1,100.4,2026-12-14 08:00,A. Rahman,,,
Glucose,Level 2,249.8,2026-12-14 08:00,A. Rahman,,,
```

Rows with the same `run_label` (or, if blank, the same date/time to the minute) are treated as one run for the cross-level rules. Valid rows are saved and invalid rows are reported with the reason; duplicates are skipped.

### Backups, sharing and security

- Everything lives in **one file** (`data/qc.db`). Back it up by copying it. The `data/` folder is git-ignored so lab data is never committed.
- To use it from other computers on a trusted network, run it on one PC and open the *Network URL* the terminal prints. Set a shared password first:
  - Windows PowerShell: `$env:QC_PASSWORD="choose-a-password"; python run.py`
  - macOS/Linux: `QC_PASSWORD=choose-a-password python run.py`
- The password is a basic shared gate, not user management. The API listens on `127.0.0.1` only.

## Run it as an app

| Option | Needs Python? | Best for |
|---|---|---|
| **A. Double-click `start.bat`** | Yes, installed once | You and colleagues on Windows |
| **B. Standalone Windows app (`LabQC.exe`)** | No | Computers where you can't install Python |
| **C. Build the app yourself** | On the build PC only | Developers |

**A. `start.bat`.** Install Python 3.10+ once (tick *Add Python to PATH*), then double-click `start.bat` (real data) or `start_demo.bat` (synthetic data). The first run sets itself up in a minute or two; after that it starts in seconds.

**B. Standalone app.** A Windows `.exe` has to be built on Windows, so this repository builds it for you on GitHub:

1. Push the project to GitHub, open the **Actions** tab, choose **Build Windows app**, and click **Run workflow**. (Pushing a tag such as `v0.2.0` also builds it and attaches the zip to a GitHub Release.)
2. When it finishes, download **LabQC-windows.zip** from the run's *Artifacts*, unzip it anywhere, and double-click `LabQC\LabQC.exe`. A console window opens (closing it stops the app) and your browser opens the dashboard.
3. Your data is saved in the `data` folder **next to `LabQC.exe`**. To update the app, replace the program files but keep that `data` folder. Back it up by copying it.

Good to know: the app is about 450 MB because it contains Python and all libraries. Windows SmartScreen may say *"Windows protected your PC"* because the app is not code-signed; choose **More info → Run anyway** (your IT team can sign it if needed). Some antivirus tools are suspicious of apps built this way. Pass options through a shortcut: `LabQC.exe --demo`, or `--port 8600`. If something looks wrong, run `LabQC.exe --selftest` in a terminal to check the install.

**C. Build it yourself** (on the OS you want to run it on):

```bash
pip install -r requirements.txt pyinstaller
python scripts/build_app.py       # creates dist/LabQC/
```

## How it works

```mermaid
flowchart LR
    B[Browser] --> D[Streamlit dashboard :8501]
    D -- HTTP --> A[FastAPI :8765]
    A --> R[Westgard rules<br/>within + across levels]
    A --> S[Sigma metrics]
    A --> C[Charts]
    R --> X[(SQLite<br/>data/qc.db)]
    S --> X
    A --> X
```

The dashboard never touches the database directly. It calls the API over HTTP, so any other client can use the same endpoints.

### Westgard rules

| Rule | Triggers when | Error type |
|---|---|---|
| 1-3s | one result beyond ±3 SD | random |
| 2-2s | two consecutive results beyond 2 SD on the same side | systematic |
| 4-1s | four consecutive results beyond 1 SD on the same side | systematic |
| 10x | ten consecutive results on the same side of the mean | systematic |
| 2-2s (levels) | both levels beyond 2 SD on the same side in one run | systematic |
| R-4s (levels) | one level beyond +2 SD and the other beyond −2 SD in one run | random |
| 4-1s (levels) | the last two runs, both levels, all beyond 1 SD on the same side | systematic |

A result beyond 2 SD that breaks none of these is a **warning**. With a single level, R-4s is checked between consecutive results instead. Cross-level rules use the first two levels (alphabetically) of a test.

### Sigma metric

```
sigma = (allowable total error % − |bias %|) / CV %
```

CV is measured from your control results (at least 10 per level, for the active lot); bias is the value you enter for the test. The overall sigma is the lowest level.

| Sigma | Performance |
|---|---|
| ≥ 6 | World class |
| 5 – 6 | Excellent |
| 4 – 5 | Good |
| 3 – 4 | Marginal |
| < 3 | Poor |

![Sigma ranking](docs/images/sigma_ranking.png)

## API

Interactive docs at http://127.0.0.1:8765/scalar. Main endpoints:

| Method | Endpoint | Description |
|---|---|---|
| GET / POST | `/qc/tests` | List / add tests |
| GET / POST | `/qc/controls` | List / add control lots |
| POST | `/qc/run` | Submit one run (a value per level) and get a decision |
| POST | `/qc/import` | Import many rows |
| GET | `/qc/{test}/results` | Evaluated results |
| GET | `/qc/{test}/summary` | Counts, latest status, pending actions, sigma |
| GET | `/qc/{test}/chart` | Levey-Jennings chart (PNG) |
| GET | `/qc/{test}/export.csv` | Results as CSV |
| GET | `/qc/sigma` | Sigma ranking |
| POST | `/qc/results/{id}/action` | Record a corrective action |
| POST | `/qc/results/{id}/void` | Void a result (reason required) |
| GET | `/qc/audit` | Audit trail |

```bash
curl -X POST http://127.0.0.1:8765/qc/run -H "Content-Type: application/json" \
  -d '{"test": "Glucose", "operator": "A. Rahman", "values": {"Level 1": 105.0, "Level 2": 238.0}}'
```

## Project structure

```
lab-qc-platform/
├── src/qc_platform/
│   ├── config.py        # ports, limits, demo-data definitions
│   ├── db.py            # SQLite storage, audit log
│   ├── rules.py         # Westgard rules (within and across levels)
│   ├── sigma.py         # sigma metrics
│   ├── services.py      # runs, CSV import, summaries
│   ├── demo.py          # synthetic demo data
│   ├── charts.py        # Levey-Jennings charts
│   ├── api.py           # FastAPI application
│   ├── dashboard.py     # Streamlit dashboard
│   └── launcher.py      # command-line launcher
├── tests/               # pytest suite
├── scripts/             # build_app.py (standalone app), README images
├── docs/images/
├── .github/workflows/   # CI: lint + tests on Python 3.10-3.12
├── run.py               # one-command entry point
├── start.bat            # Windows double-click launcher
├── start_demo.bat
├── pyproject.toml
└── requirements.txt
```

## Development

```bash
pip install -e ".[dev]"
pytest          # tests use a temporary database, never your real one
ruff check .    # lint
```

## Limitations and roadmap

- Two levels per test are evaluated together; a third level is stored but not used in cross-level rules.
- One shared password, no individual user accounts or electronic signatures.
- No direct analyzer / LIS connection yet (CSV import only).
- Planned: reagent lot-change analysis, CUSUM / moving-average drift detection, PDF monthly QC reports.

## License

MIT. See [LICENSE](LICENSE).
