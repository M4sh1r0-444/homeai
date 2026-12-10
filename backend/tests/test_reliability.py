import asyncio
import time
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from test_control import completed

from app.core.composition import build
from app.core.events import EventBus
from app.data.orm.home import CommandEventRow, DeviceRow, ReceiptRow, VirtualDeviceRow
from app.services.catalog.floorplan import LIGHT_ID


def inject(ctx, kind, duration=60):
    response = ctx.client.post(f"/api/simulator/devices/{LIGHT_ID}/fault", json={"kind": kind, "durationSeconds": duration})
    assert response.status_code == 200
    return response.json()


def send(ctx, capability="power", value=True):
    request_id = str(uuid4())
    response = ctx.client.post(f"/api/devices/{LIGHT_ID}/commands", json={"requestId": request_id, "capability": capability, "value": value})
    assert response.status_code == 202
    return request_id


def wait_for(predicate, seconds=4):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(.03)
    pytest.fail("状态未在预算内满足")


def physical(ctx):
    with Session(ctx.engine) as db:
        row = db.get(VirtualDeviceRow, LIGHT_ID)
        return dict(row.state), row.revision


def test_offline_rejection_expiry_and_demo_admin_permission(full_context, monkeypatch):
    ctx = full_context
    original_reports = ctx.runtime.control.gateway.states
    observed = []
    def missing_reports():
        observed.append(True)
        return []
    monkeypatch.setattr(ctx.runtime.control.gateway, 'states', missing_reports)
    # Wait until an empty reporting cycle has begun, so an earlier valid report
    # cannot race the artificial timestamp and legitimately refresh lastSeenAt.
    wait_for(lambda: bool(observed), 4)
    with Session(ctx.engine) as db, db.begin():
        db.get(DeviceRow, LIGHT_ID).last_seen_at = datetime.now(UTC).replace(tzinfo=None) - timedelta(seconds=7)
    wait_for(lambda: not ctx.client.get('/api/devices/' + LIGHT_ID).json()['online'], 4)
    monkeypatch.setattr(ctx.runtime.control.gateway, 'states', original_reports)
    wait_for(lambda: ctx.client.get('/api/devices/' + LIGHT_ID).json()['online'], 4)
    state = inject(ctx, "offline", 1)
    assert state["device"]["online"] is False and state["device"]["stale"] is True
    request_id = str(uuid4())
    response = ctx.client.post(f"/api/devices/{LIGHT_ID}/commands", json={"requestId": request_id, "capability": "power", "value": True})
    assert response.status_code == 409 and response.json()["error"]["code"] == "DEVICE_OFFLINE"
    assert ctx.client.get("/api/commands/" + request_id).status_code == 404
    wait_for(lambda: ctx.client.get("/api/devices/" + LIGHT_ID).json()["online"], 4)
    ctx.runtime.demo = False
    denied = ctx.client.post(f"/api/simulator/devices/{LIGHT_ID}/fault", json={"kind": "fail", "durationSeconds": 1})
    assert denied.status_code == 403
    ctx.runtime.demo = True
    login = ctx.client.post("/api/auth/login", json={"username": ctx.username + "m", "password": ctx.password})
    ctx.client.headers["X-CSRF-Token"] = login.json()["csrfToken"]
    assert ctx.client.post(f"/api/simulator/devices/{LIGHT_ID}/fault", json={"kind": "fail", "durationSeconds": 1}).status_code == 403


def test_explicit_failure_no_retry_no_fake_state(full_context):
    ctx = full_context
    inject(ctx, "fail")
    before, revision = physical(ctx)
    request_id = send(ctx, value=not before["power"])
    result = completed(ctx.client, request_id)
    assert result["status"] == "failed" and result["errorCode"] == "DEVICE_REJECTED" and result["attempts"] == 1
    assert physical(ctx) == (before, revision)
    assert ctx.client.get("/api/devices/" + LIGHT_ID).json()["state"] == before
    inject(ctx, "none", 0)


def test_three_real_dispatches_one_effect_and_late_ack_keeps_timeout(full_context, monkeypatch):
    ctx = full_context
    inject(ctx, "slow")
    before, revision = physical(ctx)
    calls = []
    original = ctx.runtime.control.gateway.execute
    async def counted(command, fault):
        calls.append(str(command.requestId))
        return await original(command, fault)
    monkeypatch.setattr(ctx.runtime.control.gateway, "execute", counted)
    request_id = send(ctx, value=not before["power"])
    result = completed(ctx.client, request_id)
    assert result["status"] == "timeout" and result["attempts"] == 3
    assert calls == [request_id] * 3
    wait_for(lambda: ctx.client.get("/api/devices/" + LIGHT_ID).json()["state"]["power"] != before["power"])
    time.sleep(.6)
    assert ctx.client.get("/api/commands/" + request_id).json() == result
    assert physical(ctx)[1] == revision + 1
    with Session(ctx.engine) as db:
        assert db.scalar(select(func.count()).select_from(ReceiptRow).where(ReceiptRow.request_id == request_id)) == 1
        assert db.scalar(select(func.count()).select_from(CommandEventRow).where(CommandEventRow.request_id == request_id, CommandEventRow.kind == "late_ack")) == 1
        assert db.scalar(select(func.count()).select_from(CommandEventRow).where(CommandEventRow.request_id == request_id, CommandEventRow.kind == "attempt")) == 3
    inject(ctx, "none", 0)


def test_old_late_ack_never_overwrites_newer_physical_state(full_context):
    ctx = full_context
    inject(ctx, "slow")
    old_id = send(ctx, "brightness", 31)
    old = completed(ctx.client, old_id)
    assert old["status"] == "timeout"
    inject(ctx, "none", 0)
    new_id = send(ctx, "brightness", 74)
    assert completed(ctx.client, new_id)["status"] == "success"
    before = ctx.client.get("/api/devices/" + LIGHT_ID).json()
    time.sleep(1.3)
    after = ctx.client.get("/api/devices/" + LIGHT_ID).json()
    assert after["state"]["brightness"] == 74 and after["stateVersion"] >= before["stateVersion"]
    assert ctx.client.get("/api/commands/" + old_id).json() == old


def test_same_device_serial_queue(full_context):
    ctx = full_context
    inject(ctx, "slow")
    first = send(ctx, "brightness", 56)
    second = send(ctx, "color_temp", 4500)
    assert ctx.client.get("/api/commands/" + second).json()["status"] == "pending"
    a, b = completed(ctx.client, first), completed(ctx.client, second)
    assert a["status"] == b["status"] == "timeout"
    assert datetime.fromisoformat(b["sentAt"]) >= datetime.fromisoformat(a["finishedAt"])
    time.sleep(1.5)
    inject(ctx, "none", 0)


def test_pending_recovered_from_durable_admission(full_context):
    ctx = full_context
    ctx.client.portal.call(ctx.runtime.control.stop)
    request_id = send(ctx, "brightness", 62)
    assert ctx.client.get("/api/commands/" + request_id).json()["status"] == "pending"
    ctx.client.portal.call(ctx.runtime.control.start)
    assert completed(ctx.client, request_id)["status"] == "success"


def test_sent_receipt_recovered_without_second_side_effect(full_context):
    ctx = full_context
    inject(ctx, "slow")
    before_revision = physical(ctx)[1]
    request_id = send(ctx, "brightness", 68)
    def receipt_written():
        with Session(ctx.engine) as db:
            return db.get(ReceiptRow, request_id) is not None
    wait_for(receipt_written)
    ctx.client.portal.call(ctx.runtime.control.stop)
    before = ctx.client.get("/api/commands/" + request_id).json()
    assert before["status"] == "sent"
    ctx.client.portal.call(ctx.runtime.control.start)
    result = completed(ctx.client, request_id)
    assert result["status"] == "success" and result["attempts"] == before["attempts"]
    assert physical(ctx)[1] == before_revision + 1
    inject(ctx, "none", 0)


def test_restart_exhausted_attempts_without_receipt_never_dispatches_fourth(full_context, monkeypatch):
    ctx = full_context
    ctx.client.portal.call(ctx.runtime.control.stop)
    request_id = send(ctx, "brightness", 79)
    with ctx.uow() as repo:
        from datetime import UTC
        for _ in range(3):
            repo.start_attempt(request_id, datetime.now(UTC))
    calls = []
    original = ctx.runtime.control.gateway.execute
    async def counted(command, fault):
        calls.append(str(command.requestId))
        return await original(command, fault)
    monkeypatch.setattr(ctx.runtime.control.gateway, "execute", counted)
    ctx.client.portal.call(ctx.runtime.control.start)
    result = completed(ctx.client, request_id)
    assert result["status"] == "timeout" and result["attempts"] == 3 and calls == []


def test_crash_after_commit_before_publish_rebuilt_app_snapshot_repairs(full_context, monkeypatch):
    ctx = full_context
    target = not ctx.client.get("/api/devices/" + LIGHT_ID).json()["state"]["power"]
    original = ctx.runtime.bus.publish
    dropped = []
    def crash_before_publish(kind, data):
        if kind == "device.updated" and hasattr(data, "state") and str(data.id) == LIGHT_ID and data.state["power"] == target:
            dropped.append(kind)
            raise asyncio.CancelledError()
        original(kind, data)
    monkeypatch.setattr(ctx.runtime.bus, "publish", crash_before_publish)
    request_id = send(ctx, value=target)
    assert completed(ctx.client, request_id)["status"] == "success"
    assert dropped
    ctx.client.portal.call(ctx.runtime.control.stop)
    rebuilt = build()
    with TestClient(rebuilt) as client:
        client.cookies.update(ctx.client.cookies)
        client.headers.update({"Origin": ctx.settings.origin, "X-CSRF-Token": ctx.session["csrfToken"]})
        with client.websocket_connect("/ws/state", headers={"Origin": ctx.settings.origin}) as ws:
            snapshot = ws.receive_json()
        assert next(d for d in snapshot["data"]["devices"] if d["id"] == LIGHT_ID)["state"]["power"] == target
        body = {"requestId": request_id, "capability": "power", "value": target}
        replay = client.post(f"/api/devices/{LIGHT_ID}/commands", json=body)
        assert replay.status_code == 202 and replay.json()["status"] == "success"
    rebuilt.state.engine.dispose()


def test_event_buffer_overflow_requires_resync():
    async def scenario():
        bus = EventBus(capacity=2)
        bus.start()
        queue = bus.subscribe()
        for _ in range(3):
            bus.publish("settings.updated", {"version": 1})
        await asyncio.sleep(0)
        assert (await queue.get())["type"] == "resync.required"
        assert not bus.subscribers
    asyncio.run(scenario())
