"""Streamlit dashboard. Starts the FastAPI backend and talks to it over HTTP.

Run through the launcher (``python run.py``) or directly with
``streamlit run src/qc_platform/dashboard.py``.
"""

import hmac
import os
import sys
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # allow running without install

import pandas as pd
import requests
import streamlit as st

from qc_platform.api import start_background
from qc_platform.config import API_URL

TEMPLATE_CSV = (
    "test,level,value,measured_at,operator,run_label,lot,comment\n"
    "Glucose,Level 1,100.4,2026-12-14 08:00,A. Rahman,,,\n"
    "Glucose,Level 2,249.8,2026-12-14 08:00,A. Rahman,,,\n"
)
STATUS_ICON = {"OK": "🟢", "WARNING": "🟠", "REJECT": "🔴", "VOID": "⚪"}


@st.cache_resource
def _start_api() -> bool:
    """Start the API once per server process."""
    return start_background()


# --------------------------------------------------------------------------- helpers
def api_get(path: str, **params):
    response = requests.get(API_URL + path, params=params or None, timeout=30)
    response.raise_for_status()
    return response.json()


def api_send(method: str, path: str, payload: dict) -> tuple[bool, dict | list | str]:
    """Send JSON to the API. Returns (ok, data-or-error-message)."""
    try:
        response = requests.request(method, API_URL + path, json=payload, timeout=60)
    except requests.RequestException as error:
        return False, f"Could not reach the API: {error}"
    if response.ok:
        return True, response.json()
    try:
        detail = response.json().get("detail", response.text)
    except ValueError:
        detail = response.text
    if isinstance(detail, list):  # pydantic validation errors
        detail = "; ".join(f"{'.'.join(map(str, d['loc'][1:]))}: {d['msg']}" for d in detail)
    return False, str(detail)


def flash(kind: str, message: str) -> None:
    """Remember a message to show at the top of the next page render (survives st.rerun)."""
    st.session_state["flash"] = (kind, message)


def show_flash() -> None:
    kind, message = st.session_state.pop("flash", (None, None))
    if kind:
        {"success": st.success, "warning": st.warning, "error": st.error}[kind](message)


def report(ok: bool, reply, success_message: str) -> bool:
    """Flash a success message (or show the error) for an API reply and return ``ok``.

    The caller should call ``st.rerun()`` when this returns True.
    """
    if ok:
        flash("success", success_message)
    else:
        st.error(reply)
    return ok


def check_password() -> None:
    """Optional shared password: set the QC_PASSWORD environment variable to enable."""
    expected = os.environ.get("QC_PASSWORD")
    if not expected or st.session_state.get("authenticated"):
        return
    st.title("🧪 Lab QC Platform")
    entered = st.text_input("Password", type="password")
    if entered:
        if hmac.compare_digest(entered.encode(), expected.encode()):
            st.session_state["authenticated"] = True
            st.rerun()
        else:
            st.error("Wrong password")
    st.stop()


# --------------------------------------------------------------------------- sidebar
def render_sidebar(tests: list[dict], health: dict) -> tuple[str | None, str]:
    with st.sidebar:
        if health.get("demo"):
            st.warning("DEMO MODE: synthetic data only")
        st.caption(f"Database: `{health.get('database', '?')}`")
        operator = st.text_input("Your name (operator)", key="operator",
                                 placeholder="e.g. A. Rahman")
        if not tests:
            st.info("No tests yet. Use the form on the right to add your first test and controls.")
            return None, operator
        test = st.selectbox("Test", [t["name"] for t in tests], key="selected_test")
        info = next(t for t in tests if t["name"] == test)
        st.markdown(f"**Unit:** {info['unit'] or '-'}  \n**TEa:** {info['tea_pct']}%  \n"
                    f"**Bias:** {info['bias_pct']}%")
        if info["controls"]:
            st.markdown("**Active controls**")
            for control in info["controls"]:
                st.caption(f"{control['level']}: lot {control['lot']} | "
                           f"mean {control['mean']:g}, SD {control['sd']:g}")
        else:
            st.warning("No control lots for this test. Add them under Setup.")
    return test, operator


def render_metrics(summary: dict) -> None:
    counts = summary["counts"]
    cols = st.columns(6)
    cols[0].metric("Results", summary["n"])
    cols[1].metric("Rejected", counts.get("REJECT", 0))
    cols[2].metric("Warnings", counts.get("WARNING", 0))
    cols[3].metric("Needs action", summary["pending_actions"])
    cols[4].metric("Sigma", summary["sigma"] if summary["sigma"] is not None else "n/a")
    latest = summary["latest_status"]
    cols[5].metric("Latest", f"{STATUS_ICON.get(latest, '')} {latest}" if latest else "none")


# ---------------------------------------------------------------------------- tabs
def tab_enter(test: str, info: dict, operator: str) -> None:
    controls = info["controls"]
    if not controls:
        st.info("Add at least one control lot for this test under **Setup** first.")
        return
    st.caption("Enter the control results of one analytical run. Leave a level blank to skip it.")
    st.session_state.setdefault("entry_date", date.today())
    st.session_state.setdefault(
        "entry_time", datetime.now().time().replace(second=0, microsecond=0))
    use_now = st.checkbox("Use the current date and time", value=True)
    if not use_now:
        left, right = st.columns(2)
        left.date_input("Date", key="entry_date")
        right.time_input("Time", key="entry_time")

    with st.form(f"run_form_{test}", clear_on_submit=True):
        entered = {}
        cols = st.columns(len(controls))
        for col, control in zip(cols, controls, strict=True):
            entered[control["level"]] = col.number_input(
                f"{control['level']} ({info['unit']})", value=None,
                step=float(control["sd"]) / 4, format="%.3f",
                help=f"Lot {control['lot']}, mean {control['mean']:g}, SD {control['sd']:g}",
                key=f"val_{test}_{control['level']}",
            )
        run_label = st.text_input("Run label (optional)",
                                  help="Results with the same label count as one run, "
                                       "which matters for cross-level rules.")
        comment = st.text_input("Comment (optional)")
        submitted = st.form_submit_button("Save and evaluate", type="primary")

    if not submitted:
        return
    values = {level: v for level, v in entered.items() if v is not None}
    if not operator.strip():
        st.error("Enter your name in the sidebar first.")
        return
    if not values:
        st.error("Enter at least one control value.")
        return
    payload = {"test": test, "values": values, "operator": operator, "comment": comment or None,
               "run_label": run_label or None}
    if not use_now:
        payload["measured_at"] = datetime.combine(
            st.session_state["entry_date"], st.session_state["entry_time"]).isoformat()
    ok, reply = api_send("POST", "/qc/run", payload)
    if not ok:
        st.error(reply)
        return
    lines = "  \n".join(
        f"{STATUS_ICON[r['status']]} **{r['level']}**: {r['value']:g} (z = {r['z']}) "
        f"{r['status']}" + (f" ({r['violations']})" if r["violations"] else "")
        for r in reply["results"])
    message = f"{lines}\n\n{reply['action']}"
    if reply["overall_status"] == "REJECT":
        flash("error", message + "\n\nRecord the corrective action in **Results & actions**.")
    elif reply["overall_status"] == "WARNING":
        flash("warning", message)
    else:
        flash("success", message)
    st.rerun()


def tab_charts(test: str) -> None:
    st.image(requests.get(f"{API_URL}/qc/{test}/chart", timeout=60).content)
    st.caption("Charts show the active control lot of each level. When a new lot is added the "
               "rules start again for that lot; earlier lots stay in the results table.")


def _label(row: pd.Series) -> str:
    return f"#{row['id']}  {row['measured_at']}  {row['level']}  {row['value']:g}  {row['status']}"


def tab_results(test: str, operator: str) -> None:
    results = pd.DataFrame(api_get(f"/qc/{test}/results"))
    if results.empty:
        st.info("No results yet for this test.")
        return
    show_void = st.checkbox("Include voided results")
    only_bad = st.checkbox("Only warnings and rejections")
    view = results if show_void else results[~results["voided"]]
    if only_bad:
        view = view[view["status"].isin(["WARNING", "REJECT"])]
    st.dataframe(view.iloc[::-1], hide_index=True)

    live = results[~results["voided"]]
    pending = live[(live["status"] == "REJECT") & live["corrective_action"].isna()]
    with st.expander(f"Record a corrective action ({len(pending)} rejected result(s) waiting)",
                     expanded=len(pending) > 0):
        candidates = pending if len(pending) else live[live["status"].isin(["WARNING", "REJECT"])]
        if candidates.empty:
            st.write("Nothing to act on.")
        else:
            with st.form("action_form", clear_on_submit=True):
                chosen = st.selectbox(
                    "Result", candidates["id"],
                    format_func=lambda i: _label(candidates[candidates["id"] == i].iloc[0]))
                action = st.text_area(
                    "What was done? (e.g. reran control, new reagent, recalibrated)")
                whole_run = st.checkbox("Apply to every rejected result of the same run",
                                        value=True)
                if st.form_submit_button("Save corrective action"):
                    ids = [chosen]
                    if whole_run:
                        run = candidates[candidates["id"] == chosen].iloc[0]["run_label"]
                        same_run = pending[pending["run_label"] == run]
                        ids = sorted({chosen, *same_run["id"]})
                    for result_id in ids:
                        ok, reply = api_send("POST", f"/qc/results/{result_id}/action",
                                             {"action": action, "operator": operator})
                        if not ok:
                            break
                    if report(ok, reply, f"Corrective action saved for {len(ids)} result(s)."):
                        st.rerun()

    with st.expander("Void a wrong result (it is kept in the record, but excluded from QC)"):
        with st.form("void_form", clear_on_submit=True):
            chosen = st.selectbox(
                "Result ", live["id"],
                format_func=lambda i: _label(live[live["id"] == i].iloc[0]))
            reason = st.text_input("Reason (required)")
            if st.form_submit_button("Void result"):
                ok, reply = api_send("POST", f"/qc/results/{chosen}/void",
                                     {"reason": reason, "operator": operator})
                if report(ok, reply, "Voided."):
                    st.rerun()


def tab_import_export(test: str, operator: str) -> None:
    st.subheader("Import results from a CSV file")
    st.caption("Required columns: `test`, `level`, `value`. Optional: `measured_at`, `operator`, "
               "`run_label`, `lot`, `comment`. Rows with the same run label (or the same "
               "date/time to the minute) count as one run. Tests and control lots must already "
               "exist under Setup.")
    st.download_button("Download CSV template", TEMPLATE_CSV, "qc_import_template.csv", "text/csv")
    uploaded = st.file_uploader("Choose a CSV file", type="csv")
    if uploaded is not None:
        try:
            frame = pd.read_csv(uploaded)
        except (pd.errors.ParserError, pd.errors.EmptyDataError, UnicodeDecodeError) as error:
            st.error(f"Could not read the file: {error}")
            return
        st.write(f"{len(frame)} rows found. Preview:")
        st.dataframe(frame.head(20), hide_index=True)
        if st.button("Import these rows", type="primary"):
            rows = frame.astype(object).where(frame.notna(), None).to_dict("records")
            ok, reply = api_send("POST", "/qc/import",
                                 {"rows": rows, "operator": operator or "csv-import"})
            if not ok:
                st.error(reply)
            else:
                st.success(f"Imported {reply['imported']} rows, skipped {reply['skipped']}.")
                if reply["errors"]:
                    st.warning("Some rows were not imported:")
                    st.dataframe(pd.DataFrame(reply["errors"]), hide_index=True)
    st.divider()
    st.subheader("Export")
    export = requests.get(f"{API_URL}/qc/{test}/export.csv", timeout=60).content
    st.download_button(f"Download {test} results (CSV)", export, f"{test}_qc.csv", "text/csv")


def tab_sigma() -> None:
    st.subheader("All tests ranked by sigma (best first)")
    ranking = api_get("/qc/sigma")
    if not ranking:
        st.info("No tests yet.")
        return
    frame = pd.DataFrame(ranking)
    frame["levels"] = [
        ", ".join(f"{lv['level']}: {lv['sigma'] if lv['sigma'] is not None else 'n/a'}"
                  for lv in row["levels"]) for row in ranking]
    st.dataframe(frame[["rank", "test", "sigma", "grade", "levels", "tea_pct", "bias_pct",
                        "suggestion"]], hide_index=True)
    known = frame.dropna(subset=["sigma"])
    if not known.empty:
        st.bar_chart(known.set_index("test")["sigma"])
    st.caption("Sigma = (TEa % - |bias %|) / CV %. CV is measured from your control results "
               "(at least 10 per level); bias is the value entered for the test, for example "
               "from EQA / proficiency testing. The overall sigma is the lowest level.")


def tab_setup(tests: list[dict], operator: str) -> None:
    st.subheader("1. Add a test")
    with st.form("test_form", clear_on_submit=True):
        c1, c2, c3, c4 = st.columns(4)
        name = c1.text_input("Test name", placeholder="Glucose")
        unit = c2.text_input("Unit", placeholder="mg/dL")
        tea = c3.number_input("Allowable total error (TEa %)", min_value=0.01, value=10.0)
        bias = c4.number_input("Bias % (from EQA/PT)", value=0.0)
        if st.form_submit_button("Add test"):
            ok, reply = api_send("POST", "/qc/tests", {
                "name": name, "unit": unit, "tea_pct": tea, "bias_pct": bias,
                "operator": operator or None})
            if report(ok, reply, f"Added {name}."):
                st.rerun()

    st.subheader("2. Add a control lot (mean and SD from your own lab data)")
    if not tests:
        st.info("Add a test first.")
        return
    with st.form("control_form", clear_on_submit=True):
        c1, c2, c3, c4, c5 = st.columns(5)
        ctest = c1.selectbox("Test", [t["name"] for t in tests], key="control_test")
        level = c2.text_input("Level", placeholder="Level 1")
        lot = c3.text_input("Lot number")
        mean = c4.number_input("Mean", value=0.0, format="%.4f")
        sd = c5.number_input("SD", min_value=0.0, value=0.0, format="%.4f")
        if st.form_submit_button("Add control lot"):
            ok, reply = api_send("POST", "/qc/controls", {
                "test": ctest, "level": level, "lot": lot, "mean": mean, "sd": sd,
                "operator": operator or None})
            if report(ok, reply, "Control lot added and set active."):
                st.rerun()
    st.caption("Adding a new lot for an existing level makes it the active lot. "
               "The old lot and its results are kept.")

    st.subheader("Edit TEa / bias")
    with st.form("edit_form"):
        c1, c2, c3 = st.columns(3)
        etest = c1.selectbox("Test", [t["name"] for t in tests], key="edit_test")
        current = next(t for t in tests if t["name"] == etest)
        etea = c2.number_input("TEa %", min_value=0.01, value=float(current["tea_pct"]),
                               key=f"tea_{etest}")
        ebias = c3.number_input("Bias %", value=float(current["bias_pct"]), key=f"bias_{etest}")
        if st.form_submit_button("Update"):
            ok, reply = api_send("PUT", f"/qc/tests/{etest}", {
                "tea_pct": etea, "bias_pct": ebias, "operator": operator or None})
            if report(ok, reply, "Updated."):
                st.rerun()

    controls = api_get("/qc/controls")
    if controls:
        st.subheader("All control lots")
        st.dataframe(pd.DataFrame(controls)[["test", "level", "lot", "mean", "sd", "active",
                                             "created_at"]], hide_index=True)


def tab_audit() -> None:
    audit = api_get("/qc/audit", limit=500)
    if not audit:
        st.info("Nothing recorded yet.")
        return
    st.dataframe(pd.DataFrame(audit)[["at", "operator", "event", "detail"]], hide_index=True)


def tab_api() -> None:
    st.markdown(f"""
**Interactive API docs:** [{API_URL}/scalar]({API_URL}/scalar)

| Method | Endpoint | What it does |
|---|---|---|
| GET/POST | `/qc/tests` | List / add tests |
| GET/POST | `/qc/controls` | List / add control lots |
| POST | `/qc/run` | Submit one run (a value per level) and get a decision |
| POST | `/qc/import` | Import many rows |
| GET | `/qc/{{test}}/results` | Evaluated results |
| GET | `/qc/{{test}}/summary` | Counts, latest status, sigma |
| GET | `/qc/{{test}}/chart` | Levey-Jennings chart (PNG) |
| GET | `/qc/{{test}}/export.csv` | Results as CSV |
| GET | `/qc/sigma` | Sigma ranking |
| POST | `/qc/results/{{id}}/action` | Record a corrective action |
| POST | `/qc/results/{{id}}/void` | Void a result (with reason) |
| GET | `/qc/audit` | Audit trail |
""")


# ----------------------------------------------------------------------------- main
def main() -> None:
    st.set_page_config(page_title="Lab QC Platform", page_icon="🧪", layout="wide")
    check_password()
    if not _start_api():
        st.error("Could not start the API. Is port 8765 already in use?")
        st.stop()

    st.title("🧪 Lab QC Platform")
    st.caption("Westgard multirule QC, Levey-Jennings charts and sigma metrics. "
               "Educational project: not validated for clinical use.")

    tests = api_get("/qc/tests")
    test, operator = render_sidebar(tests, api_get("/health"))
    show_flash()

    if test is None:
        tab_setup(tests, operator)
        return

    info = next(t for t in tests if t["name"] == test)
    render_metrics(api_get(f"/qc/{test}/summary"))
    tabs = st.tabs(["Enter results", "Charts", "Results & actions", "Import / export", "Sigma",
                    "Setup", "Audit log", "API"])
    with tabs[0]:
        tab_enter(test, info, operator)
    with tabs[1]:
        tab_charts(test)
    with tabs[2]:
        tab_results(test, operator)
    with tabs[3]:
        tab_import_export(test, operator)
    with tabs[4]:
        tab_sigma()
    with tabs[5]:
        tab_setup(tests, operator)
    with tabs[6]:
        tab_audit()
    with tabs[7]:
        tab_api()


main()
