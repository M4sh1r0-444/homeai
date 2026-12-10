"""Read-only, credential-free evidence for the explicitly synthetic stage5 fixture."""

import hashlib
import json

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.data.database import engine_from
from app.data.home import home_uow
from app.data.orm.home import CommandRow, ReceiptRow, VirtualDeviceRow


def main():
    settings = Settings.from_env()
    if settings.app_env != "test" or not settings.db_name.endswith("_test"):
        raise SystemExit("仅允许独立测试库探针")
    engine = engine_from(settings)
    with home_uow(engine)() as repo:
        fixture = repo.require_document("stage5-fixture")
        simulator = repo.require_document("simulator")
        result = {
            "fixture": fixture,
            "simulationTime": simulator["simulationTime"],
            "paused": simulator["paused"],
            "randomHash": hashlib.sha256(
                json.dumps(simulator["randomState"], sort_keys=True).encode()
            ).hexdigest(),
            "runtime": repo.document("thermal-runtime:" + fixture["hvacId"]),
            "controllers": [
                c for _, c in repo.documents("controller:") if c["deviceId"] == fixture["hvacId"]
            ],
        }
    with Session(engine) as db:
        result["physical"] = {}
        for device_id in (fixture["hvacId"], fixture["lightId"], fixture["curtainId"]):
            row = db.get(VirtualDeviceRow, device_id)
            result["physical"][device_id] = {"revision": row.revision, "state": row.state}
        result["commandCount"] = db.scalar(select(func.count()).select_from(CommandRow))
        result["receiptCount"] = db.scalar(select(func.count()).select_from(ReceiptRow))
    engine.dispose()
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
