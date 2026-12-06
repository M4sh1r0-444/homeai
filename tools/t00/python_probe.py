"""Dependency compatibility smoke; no application or database connection."""
import json
import platform
import sys
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path

import pymysql
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import JSON, Column, Integer, MetaData, Table
from sqlalchemy.dialects import mysql
from sqlalchemy.schema import CreateTable


class GeometryProbe(BaseModel):
    model_config = ConfigDict(extra="forbid")
    widthCm: float = Field(gt=0, le=100000, allow_inf_nan=False)


app = FastAPI()


@app.post("/dependency-probe")
def dependency_probe(value: GeometryProbe):
    return value


client = TestClient(app)
valid = client.post("/dependency-probe", json={"widthCm": 1200})
invalid = client.post("/dependency-probe", json={"widthCm": 0})
unknown = client.post("/dependency-probe", json={"widthCm": 1, "state": {}})
assert valid.status_code == 200 and valid.json() == {"widthCm": 1200.0}
assert invalid.status_code == unknown.status_code == 422
table = Table("dependency_probe", MetaData(), Column("id", Integer, primary_key=True), Column("document", JSON))
ddl = str(CreateTable(table).compile(dialect=mysql.dialect()))
assert "JSON" in ddl and "PRIMARY KEY" in ddl
evidence = {
    "checkedAt": datetime.now(UTC).isoformat(),
    "python": platform.python_version(), "executable": sys.executable,
    "packages": {name: version(name) for name in ["fastapi", "SQLAlchemy", "pydantic", "uvicorn", "PyMySQL", "alembic", "httpx2", "pytest", "ruff"]},
    "asgiValidStatus": valid.status_code, "asgiInvalidStatus": invalid.status_code,
    "asgiUnknownFieldStatus": unknown.status_code,
    "mysqlDialectDDLCompiled": True, "mysqlDriverImported": bool(pymysql),
    "databaseConnected": False, "businessFunctionVerified": False,
}
target = Path(__file__).resolve().parents[2] / "docs/test-reports/evidence/t00-python.json"
target.parent.mkdir(parents=True, exist_ok=True)
target.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps(evidence, ensure_ascii=False, indent=2))
