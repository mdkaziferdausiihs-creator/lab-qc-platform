import pytest

from qc_platform import db, demo, services
from qc_platform.config import DEMO_DAYS, DEMO_TESTS
from qc_platform.rules import evaluate


def test_demo_runs_are_deterministic():
    first = demo.demo_runs("Glucose")
    assert first == demo.demo_runs("Glucose")
    assert len(first) == DEMO_DAYS and set(first[0]["values"]) == {"Level 1", "Level 2"}


def test_seed_demo_fills_an_empty_database_once():
    assert demo.seed_demo() is True
    assert demo.seed_demo() is False
    assert [t["name"] for t in db.list_tests()] == list(DEMO_TESTS)


@pytest.mark.parametrize("name", list(DEMO_TESTS))
def test_each_demo_test_starts_in_control_with_some_failures(name):
    demo.seed_demo()
    frame = evaluate(name)
    assert len(frame) == DEMO_DAYS * 2
    assert services.test_summary(name)["latest_status"] == "OK"
    assert (frame["status"] == "REJECT").sum() >= 2
    assert services.test_summary(name)["sigma"] is not None


def test_demo_shows_a_cross_level_rejection():
    demo.seed_demo()
    assert evaluate("Glucose")["violations"].str.contains(r"R-4s \(levels\)").any()
    assert evaluate("Sodium")["violations"].str.contains(r"R-4s \(levels\)").any()


def test_demo_flag_is_reported_by_the_api(monkeypatch):
    from fastapi.testclient import TestClient

    from qc_platform.api import api
    monkeypatch.setenv("QC_SEED_DEMO", "1")
    assert TestClient(api).get("/health").json()["demo"] is True
