"""Fresh explicitly configured test database only; never drops, truncates or deletes."""
import hashlib
import json
from uuid import uuid4

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text

from app.core.config import Settings
from app.data.auth import unit_of_work
from app.data.database import engine_from
from app.data.home import home_uow
from app.services.catalog.auth import AuthService
from app.services.catalog.floorplan import FloorplanService


def main():
    settings = Settings.from_env()
    if settings.app_env != "test" or not settings.db_name.endswith("_test"):
        raise SystemExit("拒绝非显式独立测试库；没有连接或清理数据库")
    engine = engine_from(settings)
    if inspect(engine).get_table_names():
        raise SystemExit("空库迁移验证要求新测试库；已有表全部保留，没有清理")
    cfg = Config("alembic.ini")
    command.upgrade(cfg, "0001_auth")
    auth = AuthService(unit_of_work(engine))
    username, password = "migration_" + uuid4().hex[:12], uuid4().hex
    auth.bootstrap([(username, password, "admin")])
    token, session = auth.login(username, password, "migration-probe")

    def fingerprint():
        with engine.connect() as conn:
            return {table: hashlib.sha256(repr(sorted(tuple(row) for row in conn.execute(text("SELECT * FROM " + table)))).encode()).hexdigest()
                    for table in ["users", "sessions", "login_rates", "audit_logs"]}

    before = fingerprint()
    command.upgrade(cfg, "head")
    assert before == fingerprint()
    assert auth.authenticate(token).expiresAt == session.expiresAt
    command.upgrade(cfg, "head")
    assert before == fingerprint()
    seed = FloorplanService(home_uow(engine))
    assert seed.seed_single_light() is True
    with home_uow(engine)() as repo:
        snapshot = repo.floorplan().model_dump(mode="json")
        device = repo.devices()[0].model_dump(mode="json")
    assert seed.seed_single_light() is False
    with home_uow(engine)() as repo:
        assert snapshot == repo.floorplan().model_dump(mode="json")
        assert device == repo.devices()[0].model_dump(mode="json")
    print(json.dumps({"database": settings.db_name, "emptyToAuth": True, "authToHome": True,
        "authFingerprintPreserved": True, "sessionPreserved": True, "repeatedUpgradePreserved": True,
        "idempotentSeedPreserved": True, "tables": sorted(inspect(engine).get_table_names()),
        "authFingerprints": before}, indent=2))
    engine.dispose()


if __name__ == "__main__":
    main()
