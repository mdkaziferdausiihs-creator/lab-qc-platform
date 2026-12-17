import pytest
from fastapi.testclient import TestClient

from qc_platform.api import api

client = TestClient(api)


@pytest.fixture
def setup():
    """Glucose with two levels, created through the API."""
    assert client.post("/qc/tests", json={"name": "Glucose", "unit": "mg/dL", "tea_pct": 8,
                                          "bias_pct": 0.5}).status_code == 201
    for level, lot, mean, sd in [("Level 1", "A", 100, 2), ("Level 2", "B", 250, 5)]:
        reply = client.post("/qc/controls", json={"test": "Glucose", "level": level, "lot": lot,
                                                  "mean": mean, "sd": sd})
        assert reply.status_code == 201


def run(values, **extra):
    return client.post("/qc/run", json={"test": "Glucose", "values": values,
                                        "operator": "A. Rahman", **extra})


def test_health_reports_database_and_mode():
    body = client.get("/health").json()
    assert body["ok"] is True and body["demo"] is False and body["database"] == "test.db"


def test_empty_database():
    assert client.get("/qc/tests").json() == []
    assert client.get("/qc/sigma").json() == []
    assert client.get("/qc/nope/results").status_code == 404


def test_setup_errors(setup):
    assert client.post("/qc/tests", json={"name": "glucose", "tea_pct": 8}).status_code == 409
    assert client.post("/qc/tests", json={"name": "X", "tea_pct": 0}).status_code == 422
    assert client.post("/qc/controls", json={"test": "Nope", "level": "L", "lot": "1",
                                             "mean": 1, "sd": 1}).status_code == 404
    assert client.post("/qc/controls", json={"test": "Glucose", "level": "L", "lot": "1",
                                             "mean": 1, "sd": 0}).status_code == 422


def test_update_test(setup):
    reply = client.put("/qc/tests/glucose", json={"tea_pct": 10, "bias_pct": 1.2}).json()
    assert reply["tea_pct"] == 10 and reply["bias_pct"] == 1.2 and reply["unit"] == "mg/dL"


def test_run_in_control_and_rejected(setup):
    ok = run({"Level 1": 100.0, "Level 2": 250.0}).json()
    assert ok["overall_status"] == "OK" and len(ok["results"]) == 2
    bad = run({"Level 1": 110.0}).json()
    assert bad["overall_status"] == "REJECT"
    assert "1-3s" in bad["results"][0]["violations"]


def test_run_validation(setup):
    assert run({"Level 1": 100.0}, measured_at="garbage").status_code == 422
    assert client.post("/qc/run", json={"test": "Glucose", "values": {"Level 1": 1},
                                        "operator": ""}).status_code == 422
    assert run({"Level 9": 1.0}).status_code == 404
    assert run({}).status_code == 422


def test_duplicate_run_is_conflict(setup):
    assert run({"Level 1": 100.0}, measured_at="2026-12-01T08:00:00").status_code == 200
    assert run({"Level 1": 100.0}, measured_at="2026-12-01T08:00:00").status_code == 409


def test_results_summary_and_corrective_action_flow(setup):
    run({"Level 1": 110.0})
    rows = client.get("/qc/glucose/results").json()
    assert rows[0]["status"] == "REJECT" and rows[0]["operator"] == "A. Rahman"
    assert client.get("/qc/Glucose/summary").json()["pending_actions"] == 1

    reply = client.post(f"/qc/results/{rows[0]['id']}/action",
                        json={"action": "Reran with fresh vial", "operator": "S. Akter"})
    assert reply.status_code == 200
    assert client.get("/qc/Glucose/summary").json()["pending_actions"] == 0
    updated = client.get("/qc/Glucose/results").json()[0]
    assert updated["corrective_action"] == "Reran with fresh vial"
    assert updated["action_by"] == "S. Akter"
    assert client.post("/qc/results/999/action",
                       json={"action": "x", "operator": "y"}).status_code == 404


def test_void_removes_result_from_qc(setup):
    run({"Level 1": 110.0})
    result_id = client.get("/qc/Glucose/results").json()[0]["id"]
    assert client.post(f"/qc/results/{result_id}/void",
                       json={"reason": "wrong vial", "operator": "op"}).status_code == 200
    row = client.get("/qc/Glucose/results").json()[0]
    assert row["status"] == "VOID" and row["voided"] is True
    summary = client.get("/qc/Glucose/summary").json()
    assert summary["n"] == 0 and summary["pending_actions"] == 0
    assert client.post(f"/qc/results/{result_id}/void",
                       json={"reason": "again", "operator": "op"}).status_code == 422


def test_import_endpoint(setup):
    rows = [{"test": "Glucose", "level": "Level 1", "value": 100.2,
             "measured_at": "2026-12-01 08:00"},
            {"test": "Glucose", "level": "Level 1", "value": None}]
    body = client.post("/qc/import", json={"rows": rows, "operator": "importer"}).json()
    assert body["imported"] == 1 and body["skipped"] == 1
    assert client.get("/qc/Glucose/results").json()[0]["operator"] == "importer"


def test_audit_trail_records_changes(setup):
    run({"Level 1": 100.0})
    events = [e["event"] for e in client.get("/qc/audit").json()]
    assert "run_added" in events and "test_added" in events and "control_added" in events


def test_sigma_endpoint_needs_data_then_ranks(setup):
    assert client.get("/qc/sigma").json()[0]["grade"] == "Not enough data"
    for i in range(12):
        run({"Level 1": 100 + (i % 5 - 2) * 0.8}, measured_at=f"2026-11-{i + 1:02d}T08:00:00")
    ranking = client.get("/qc/sigma").json()
    assert ranking[0]["sigma"] is not None and ranking[0]["rank"] == 1


def test_chart_and_export(setup):
    run({"Level 1": 100.0, "Level 2": 250.0})
    chart = client.get("/qc/Glucose/chart")
    assert chart.status_code == 200 and chart.content.startswith(b"\x89PNG")
    export = client.get("/qc/glucose/export.csv")
    assert export.status_code == 200
    assert export.headers["content-type"].startswith("text/csv")
    assert export.text.splitlines()[0].startswith("id,measured_at,run_label,level,lot,value")


@pytest.mark.parametrize("path", ["/scalar", "/openapi.json"])
def test_docs_endpoints(path):
    assert client.get(path).status_code == 200
