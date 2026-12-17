"""FastAPI backend: setup, result entry, evaluation, charts, sigma metrics and audit trail."""

import functools
import os
import threading
import time
from datetime import datetime
from io import BytesIO
from typing import Any

import matplotlib.pyplot as plt
import pandas as pd
import requests
import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from scalar_fastapi import get_scalar_api_reference

from qc_platform import __version__, db, demo, services
from qc_platform.charts import make_chart
from qc_platform.config import API_HOST, API_PORT
from qc_platform.rules import evaluate


class TestIn(BaseModel):
    name: str = Field(min_length=1)
    unit: str = ""
    tea_pct: float = Field(gt=0, description="Allowable total error, %")
    bias_pct: float = Field(default=0.0, description="Bias in %, e.g. from EQA / PT")
    operator: str | None = None


class TestUpdate(BaseModel):
    unit: str | None = None
    tea_pct: float | None = Field(default=None, gt=0)
    bias_pct: float | None = None
    operator: str | None = None


class ControlIn(BaseModel):
    test: str
    level: str = Field(min_length=1)
    lot: str = Field(min_length=1)
    mean: float
    sd: float = Field(gt=0)
    operator: str | None = None


class RunIn(BaseModel):
    """One analytical run: a value per control level, e.g. {"Level 1": 100.2, "Level 2": 249.8}."""

    test: str
    values: dict[str, float]
    operator: str = Field(min_length=1)
    measured_at: datetime | None = None
    run_label: str | None = None
    comment: str | None = None


class ImportIn(BaseModel):
    rows: list[dict[str, Any]]
    operator: str | None = None


class ActionIn(BaseModel):
    action: str = Field(min_length=1)
    operator: str = Field(min_length=1)


class VoidIn(BaseModel):
    reason: str = Field(min_length=1)
    operator: str = Field(min_length=1)


def _guard(func):
    """Translate database errors into HTTP errors."""

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except db.NotFoundError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        except db.DuplicateError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        except db.QCError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error

    return wrapper


def create_app() -> FastAPI:
    app = FastAPI(
        title="QC Tracker API",
        version=__version__,
        description="Laboratory quality control: Westgard multirule evaluation across two "
                    "control levels, Levey-Jennings charts, sigma metrics, corrective actions "
                    "and an audit trail. Educational project: not validated for clinical use.",
    )

    @app.get("/health", tags=["system"])
    def health() -> dict:
        return {"ok": True, "demo": os.environ.get("QC_SEED_DEMO") == "1",
                "database": db.get_db_path().name}

    # ------------------------------------------------------------------ setup
    @app.get("/qc/tests", tags=["setup"])
    def list_tests() -> list[dict]:
        return db.list_tests()

    @app.post("/qc/tests", tags=["setup"], status_code=201)
    @_guard
    def add_test(body: TestIn) -> dict:
        return db.add_test(body.name, body.unit, body.tea_pct, body.bias_pct, body.operator)

    @app.put("/qc/tests/{test}", tags=["setup"])
    @_guard
    def update_test(test: str, body: TestUpdate) -> dict:
        return db.update_test(test, body.unit, body.tea_pct, body.bias_pct, body.operator)

    @app.get("/qc/controls", tags=["setup"])
    @_guard
    def list_controls(test: str | None = None) -> list[dict]:
        return db.list_controls(test)

    @app.post("/qc/controls", tags=["setup"], status_code=201)
    @_guard
    def add_control(body: ControlIn) -> dict:
        return db.add_control(body.test, body.level, body.lot, body.mean, body.sd, body.operator)

    # ------------------------------------------------------------------ results
    @app.post("/qc/run", tags=["results"])
    @_guard
    def submit_run(body: RunIn) -> dict:
        return services.submit_run(body.test, body.values, body.operator, body.measured_at,
                                   body.run_label, body.comment)

    @app.post("/qc/import", tags=["results"])
    @_guard
    def import_rows(body: ImportIn) -> dict:
        return services.import_rows(body.rows, body.operator or "csv-import")

    @app.get("/qc/audit", tags=["audit"])
    def audit(limit: int = 200) -> list[dict]:
        return db.list_audit(min(max(limit, 1), 2000))

    @app.post("/qc/results/{result_id}/action", tags=["results"])
    @_guard
    def corrective_action(result_id: int, body: ActionIn) -> dict:
        db.add_corrective_action(result_id, body.action, body.operator)
        return {"ok": True}

    @app.post("/qc/results/{result_id}/void", tags=["results"])
    @_guard
    def void_result(result_id: int, body: VoidIn) -> dict:
        db.void_result(result_id, body.reason, body.operator)
        return {"ok": True}

    # ------------------------------------------------------------------ analysis
    @app.get("/qc/sigma", tags=["analysis"])
    def sigma_ranking() -> list[dict]:
        return services.sigma_ranking()

    @app.get("/qc/{test}/results", tags=["analysis"])
    @_guard
    def get_results(test: str) -> list[dict]:
        return services.to_records(evaluate(db.resolve_test(test)))

    @app.get("/qc/{test}/summary", tags=["analysis"])
    @_guard
    def get_summary(test: str) -> dict:
        return services.test_summary(test)

    @app.get("/qc/{test}/chart", tags=["analysis"])
    @_guard
    def get_chart(test: str) -> Response:
        fig = make_chart(test)
        buffer = BytesIO()
        fig.savefig(buffer, format="png", dpi=120)
        plt.close(fig)
        return Response(content=buffer.getvalue(), media_type="image/png")

    @app.get("/qc/{test}/export.csv", tags=["analysis"])
    @_guard
    def export_csv(test: str) -> Response:
        name = db.resolve_test(test)
        frame = services.to_records(evaluate(name))
        csv = pd.DataFrame(frame, columns=services.PUBLIC_COLUMNS).to_csv(index=False)
        return Response(content=csv, media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="{name}_qc.csv"'})

    @app.get("/scalar", include_in_schema=False)
    def scalar_docs():
        return get_scalar_api_reference(openapi_url=app.openapi_url, title=app.title)

    return app


api = create_app()


def start_background(host: str = API_HOST, port: int = API_PORT, timeout: float = 6.0) -> bool:
    """Run the API in a daemon thread and wait until it answers. Returns True when ready."""
    if os.environ.get("QC_SEED_DEMO") == "1":
        demo.seed_demo()
    server = uvicorn.Server(uvicorn.Config(api, host=host, port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True, name="qc-api").start()
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if requests.get(f"http://{host}:{port}/health", timeout=0.5).ok:
                return True
        except requests.RequestException:
            time.sleep(0.1)
    return False
