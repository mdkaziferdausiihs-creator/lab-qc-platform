import pytest

from qc_platform import db


@pytest.fixture(autouse=True)
def isolated_db(tmp_path, monkeypatch):
    """Every test gets its own empty database."""
    monkeypatch.setenv("QC_DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.delenv("QC_SEED_DEMO", raising=False)


@pytest.fixture
def lab():
    """A Glucose test with two control levels."""
    db.add_test("Glucose", "mg/dL", tea_pct=8.0, bias_pct=0.5)
    db.add_control("Glucose", "Level 1", "LOT-A", mean=100.0, sd=2.0)
    db.add_control("Glucose", "Level 2", "LOT-B", mean=250.0, sd=5.0)
    return "Glucose"
