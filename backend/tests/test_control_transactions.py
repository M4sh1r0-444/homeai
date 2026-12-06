import time
from uuid import uuid4

from sqlalchemy.orm import Session
from test_control import completed

from app.core.errors import DependencyError
from app.data.home import SqlHomeRepository
from app.data.orm.home import CapabilityRow
from app.services.catalog.floorplan import LIGHT_ID


def test_readonly_metadata_rejected_before_admission(full_context):
    ctx = full_context
    with Session(ctx.engine) as db, db.begin():
        key = ("22222222-2222-4222-8222-222222222222", "brightness")
        row = db.get(CapabilityRow, key, with_for_update=True)
        original = dict(row.definition)
        row.definition = {**original, "writable": False}
    try:
        request_id = str(uuid4())
        response = ctx.client.post(f"/api/devices/{LIGHT_ID}/commands", json={"requestId": request_id, "capability": "brightness", "value": 20})
        assert response.status_code == 422
        assert ctx.client.get("/api/commands/" + request_id).status_code == 404
    finally:
        with Session(ctx.engine) as db, db.begin():
            db.get(CapabilityRow, key).definition = original


def test_ack_write_failure_rolls_back_state_history_and_result_then_recovers(full_context, monkeypatch):
    ctx = full_context
    before = ctx.client.get("/api/devices/" + LIGHT_ID).json()
    request_id = str(uuid4())
    original = SqlHomeRepository.finish
    failures = []
    def fail_success(self, request_id, status, code, now):
        if status == "success":
            failures.append(request_id)
            raise DependencyError("injected commit gap")
        return original(self, request_id, status, code, now)
    monkeypatch.setattr(SqlHomeRepository, "finish", fail_success)
    response = ctx.client.post(f"/api/devices/{LIGHT_ID}/commands", json={"requestId": request_id, "capability": "power", "value": not before["state"]["power"]})
    assert response.status_code == 202
    deadline = time.monotonic() + 3
    while not failures and time.monotonic() < deadline:
        time.sleep(.02)
    assert failures
    after = ctx.client.get("/api/devices/" + LIGHT_ID).json()
    assert after["state"] == before["state"]
    assert ctx.client.get("/api/commands/" + request_id).json()["status"] == "sent"
    monkeypatch.setattr(SqlHomeRepository, "finish", original)
    assert completed(ctx.client, request_id)["status"] == "success"
    assert ctx.client.get("/api/devices/" + LIGHT_ID).json()["state"]["power"] != before["state"]["power"]


def test_active_command_recovery_list_only_current_user(full_context):
    ctx = full_context
    ctx.client.portal.call(ctx.runtime.control.stop)
    request_id = str(uuid4())
    body = {"requestId": request_id, "capability": "brightness", "value": 64}
    assert ctx.client.post(f"/api/devices/{LIGHT_ID}/commands", json=body).status_code == 202
    assert [item["requestId"] for item in ctx.client.get('/api/commands').json()["items"]] == [request_id]
    wrong_target = ctx.client.post(f"/api/devices/{uuid4()}/commands", json=body)
    assert wrong_target.status_code == 409 and wrong_target.json()['error']['code'] == 'IDEMPOTENCY_CONFLICT'
    login = ctx.client.post('/api/auth/login', json={"username": ctx.username + 'm', "password": ctx.password})
    ctx.client.headers['X-CSRF-Token'] = login.json()['csrfToken']
    assert ctx.client.get('/api/commands').json()["items"] == []
    assert ctx.client.get('/api/simulator').status_code == 403
    assert ctx.client.get('/api/furniture/export').status_code == 403
    conflict = ctx.client.post(f"/api/devices/{LIGHT_ID}/commands", json=body)
    assert conflict.status_code == 409 and conflict.json()['error']['code'] == 'IDEMPOTENCY_CONFLICT'
    ctx.client.portal.call(ctx.runtime.control.start)
    assert completed(ctx.client, request_id)['status'] == 'success'
