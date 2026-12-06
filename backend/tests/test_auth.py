from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session as DbSession

from app.api.application import create_app
from app.core.config import Settings
from app.core.errors import AppError, DependencyError
from app.core.security import hash_password, token_hash, verify_password
from app.data.auth import readiness, unit_of_work
from app.data.database import engine_from
from app.data.orm.auth import User
from app.services.catalog.auth import AuthService


@pytest.fixture
def context():
    settings = Settings.from_env()
    if settings.app_env != "test" or not settings.db_name.endswith("_test"):
        pytest.fail("拒绝连接非显式测试数据库；没有执行任何清理")
    engine = engine_from(settings)
    assert readiness(engine)
    clock = [datetime.now(UTC)]
    auth = AuthService(unit_of_work(engine), clock=lambda: clock[0])
    prefix = uuid4().hex[:16]
    password = uuid4().hex
    admin, member = prefix + "a", prefix + "m"
    auth.bootstrap([(admin, password, "admin"), (member, password, "member")])
    app = create_app(settings, auth, lambda: readiness(engine))
    client = TestClient(app, client=(prefix, 50000))
    yield client, auth, settings, admin, member, password, engine, clock
    client.close()
    engine.dispose()


def login(ctx, member=False):
    client, _, settings, admin, user, password, *_ = ctx
    result = client.post("/api/auth/login", headers={"Origin": settings.origin},
                         json={"username": user if member else admin, "password": password})
    assert result.status_code == 200, result.text
    return result


def test_login_logout_cookie_fixed_expiry_and_hashes(context):
    client, _, settings, admin, _, password, engine, clock = context
    assert client.get("/api/health").json() == {"ready": True}
    assert client.get("/api/auth/me").status_code == 401
    response = login(context)
    session = response.json()
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "path=/" in cookie
    assert "max-age=28800" in cookie
    clock[0] += timedelta(hours=1)
    assert client.get("/api/auth/me").json()["expiresAt"] == session["expiresAt"]
    with DbSession(engine) as db:
        stored = db.scalar(select(User).where(User.username == admin))
        assert stored.password_hash != password and verify_password(password, stored.password_hash)
        digest = db.scalar(text("SELECT token_hash FROM sessions WHERE user_id=:id"), {"id": stored.id})
        assert digest == token_hash(client.cookies.get("session"))
    old_token = client.cookies.get("session")
    headers = {"Origin": settings.origin, "X-CSRF-Token": session["csrfToken"]}
    assert client.post("/api/auth/logout", headers=headers).status_code == 204
    client.cookies.set("session", old_token)
    assert client.get("/api/auth/me").status_code == 401


def test_failures_validation_permission_and_unimplemented(context):
    client, _, settings, admin, _, _, *_ = context
    origin = {"Origin": settings.origin}
    bad = client.post("/api/auth/login", headers=origin, json={"username": admin, "password": "wrong"})
    missing = client.post("/api/auth/login", headers=origin, json={"username": "absent", "password": "wrong"})
    assert bad.status_code == missing.status_code == 401
    assert bad.json()["error"]["message"] == missing.json()["error"]["message"]
    assert set(bad.json()["error"]) == {"code", "message", "requestId", "details"}
    assert client.post("/api/categories", headers=origin, json={}).status_code == 401
    for payload in [{"username": 3, "password": "x"}, {"username": " ", "password": "x"},
                    {"username": admin, "password": "x", "role": "admin"}]:
        assert client.post("/api/auth/login", headers=origin, json=payload).status_code == 422
    assert client.post("/api/auth/login", headers={**origin, "Content-Type": "application/json"},
                       content="{").status_code == 400
    assert client.post("/api/auth/login", headers=origin, content="username=x").status_code == 400
    result = login(context, member=True)
    headers = {**origin, "X-CSRF-Token": result.json()["csrfToken"], "X-Role": "admin"}
    assert client.post("/api/categories", headers=headers, json={"code": "fake"}).status_code == 403
    result = login(context)
    headers["X-CSRF-Token"] = result.json()["csrfToken"]
    assert client.post("/api/categories", headers=headers, json={"code": "fake", "name": "认证切片"}).status_code == 501
    assert client.get("/api/devices").status_code == 501


def test_csrf_origin_expiry_rotation_and_dependency(context):
    client, _, settings, *_ = context
    assert client.post("/api/auth/login", json={}).status_code == 403
    assert client.post("/api/auth/login", headers={"Origin": "http://evil.invalid"}, json={}).status_code == 403
    first = login(context)
    old_token = client.cookies.get("session")
    session = login(context).json()
    with TestClient(client.app) as other:
        other.cookies.set("session", old_token)
        assert other.get("/api/auth/me").status_code == 401
    for headers in [{"Origin": settings.origin}, {"Origin": settings.origin, "X-CSRF-Token": "wrong"},
                    {"Origin": "http://evil.invalid", "X-CSRF-Token": session["csrfToken"]}]:
        assert client.post("/api/auth/logout", headers=headers).status_code == 403
    assert client.post("/api/auth/logout", headers={"Origin": settings.origin,
                       "X-CSRF-Token": first.json()["csrfToken"]}).status_code == 403
    context[-1][0] += timedelta(hours=8)
    assert client.get("/api/auth/me").status_code == 401
    def unavailable():
        raise DependencyError()
    app = create_app(settings, context[1], unavailable)
    with TestClient(app) as unavailable_client:
        assert unavailable_client.get("/api/health").status_code == 503


def test_rate_limits_account_and_source_and_recovery(context):
    client, auth, settings, admin, _, password, _, clock = context
    origin = {"Origin": settings.origin}
    for _ in range(5):
        assert client.post("/api/auth/login", headers=origin,
                           json={"username": admin, "password": "wrong"}).status_code == 401
    assert client.post("/api/auth/login", headers=origin,
                       json={"username": "other", "password": "wrong"}).status_code == 429
    app = create_app(settings, auth, lambda: True)
    with TestClient(app, client=(uuid4().hex, 50001)) as second:
        blocked = second.post("/api/auth/login", headers=origin,
                              json={"username": admin, "password": password})
        assert blocked.status_code == 429 and int(blocked.headers["Retry-After"]) > 0
    clock[0] += timedelta(seconds=61)
    assert login(context).status_code == 200


def test_concurrent_failures_cannot_bypass_budget(context):
    auth, admin = context[1], context[3]
    def attempt(_):
        try:
            auth.login(admin, "wrong", "concurrent-" + admin)
        except AppError as error:
            return error.status
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(attempt, range(6)))
    assert results.count(401) == 5 and results.count(429) == 1


def test_bootstrap_is_non_destructive_and_transactional(context):
    _, auth, _, admin, member, password, engine, _ = context
    auth.bootstrap([(admin, "different-new-password", "member")])
    with DbSession(engine) as db:
        stored = db.scalar(select(User).where(User.username == admin))
        assert stored.role == "admin" and verify_password(password, stored.password_hash)
    fresh = uuid4().hex
    with pytest.raises(ValueError):
        auth.bootstrap([(fresh, password, "admin"), (member, "short", "member")])
    with DbSession(engine) as db:
        assert db.scalar(select(User).where(User.username == fresh)) is None


def test_password_salts_and_config_guards(monkeypatch):
    one, two = hash_password("not-a-real-user-password"), hash_password("not-a-real-user-password")
    assert one != two and not verify_password("wrong", one)
    monkeypatch.delenv("MYSQL_PASSWORD", raising=False)
    with pytest.raises(ValueError, match="MYSQL_PASSWORD"):
        Settings.from_env()


def test_unexpected_error_uses_safe_envelope():
    def broken_dependency():
        raise RuntimeError("internal value must not leak")
    with TestClient(create_app(Settings.from_env(), None, broken_dependency)) as client:
        response = client.get("/api/health")
        assert response.status_code == 500
        assert response.json()["error"]["code"] == "INTERNAL_ERROR"
        assert "internal value" not in response.text
