from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.composition import build
from app.core.config import Settings
from app.data.auth import unit_of_work
from app.data.database import engine_from
from app.data.home import home_uow
from app.services.catalog.auth import AuthService
from app.services.catalog.floorplan import LIGHT_ID, FloorplanService


@pytest.fixture
def full_context():
    settings = Settings.from_env()
    if settings.app_env != "test" or not settings.db_name.endswith("_test"):
        pytest.fail("拒绝非显式独立测试库；未连接数据库、未执行清理")
    engine = engine_from(settings)
    uow = home_uow(engine)
    FloorplanService(uow).seed_single_light()
    # Reset only this synthetic test target's injection, never delete rows or touch app/demo DBs.
    with uow() as repo:
        repo.set_fault(LIGHT_ID, "none", None, datetime.now(UTC), True)
        simulator=repo.document("simulator",lock=True)
        if simulator:
            simulator["paused"]=True
            repo.put_document("simulator",simulator)
    auth = AuthService(unit_of_work(engine))
    name, password = "control_" + uuid4().hex[:12], uuid4().hex
    auth.bootstrap([(name, password, "admin"), (name + "m", password, "member")])
    app = build()
    with TestClient(app) as client:
        client.headers["Origin"] = settings.origin
        login = client.post("/api/auth/login", json={"username": name, "password": password})
        assert login.status_code == 200
        session = login.json()
        client.headers["X-CSRF-Token"] = session["csrfToken"]
        yield SimpleNamespace(client=client, app=app, engine=engine, uow=uow, settings=settings,
                              username=name, password=password, session=session, runtime=app.state.runtime)
    app.state.engine.dispose()
    engine.dispose()
