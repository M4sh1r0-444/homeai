"""Read-only probe for the explicitly configured independent test database."""
import argparse
import json

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.data.database import engine_from
from app.data.orm.home import CommandRow, ReceiptRow, VirtualDeviceRow
from app.services.catalog.floorplan import LIGHT_ID


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--request", action="append", default=[])
    args = parser.parse_args()
    settings = Settings.from_env()
    if settings.app_env != "test" or not settings.db_name.endswith("_test"):
        raise SystemExit("拒绝非独立测试库；没有连接数据库")
    engine = engine_from(settings)
    with Session(engine) as db:
        physical = db.get(VirtualDeviceRow, LIGHT_ID)
        result = {"physicalRevision": physical.revision, "state": physical.state, "requests": {}}
        for request_id in args.request:
            command = db.scalar(select(CommandRow).where(CommandRow.request_id == request_id))
            result["requests"][request_id] = {"commandCount": db.scalar(select(func.count()).select_from(CommandRow).where(CommandRow.request_id == request_id)),
                "receiptCount": db.scalar(select(func.count()).select_from(ReceiptRow).where(ReceiptRow.request_id == request_id)),
                "status": command.status if command else None, "attempts": command.attempts if command else None}
        print(json.dumps(result, sort_keys=True))
    engine.dispose()


if __name__ == "__main__":
    main()
