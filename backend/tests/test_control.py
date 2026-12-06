import time
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from jsonschema import Draft202012Validator
from schema_checks import FORMATS
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from starlette.websockets import WebSocketDisconnect

from app.api.contracts import event_schema
from app.data.home import SqlHomeRepository
from app.data.orm.home import CommandRow, DecisionRow, ReceiptRow
from app.services.catalog.floorplan import LIGHT_ID


def completed(client, request_id, budget=5):
    deadline = time.monotonic() + budget
    while time.monotonic() < deadline:
        response = client.get("/api/commands/" + request_id)
        assert response.status_code == 200
        command = response.json()
        if command["status"] not in {"pending", "sent"}:
            return command
        time.sleep(.02)
    pytest.fail("命令没有在测试预算内终结")


def test_real_ack_db_ws_and_202_not_confirmed(full_context):
    ctx, request_id = full_context, str(uuid4())
    before = ctx.client.get("/api/devices/" + LIGHT_ID).json()
    target = not before["state"]["power"]
    validator = Draft202012Validator(event_schema(), format_checker=FORMATS)
    with ctx.client.websocket_connect("/ws/state", headers={"Origin": ctx.settings.origin}) as ws:
        snapshot = ws.receive_json()
        assert snapshot["type"] == "state.snapshot"
        validator.validate(snapshot)
        response = ctx.client.post(f"/api/devices/{LIGHT_ID}/commands", json={"requestId": request_id, "capability": "power", "value": target})
        assert response.status_code == 202 and response.json()["status"] == "pending"
        assert ctx.client.get("/api/devices/" + LIGHT_ID).json()["state"]["power"] == before["state"]["power"]
        seen_state = seen_success = False
        for _ in range(12):
            event = ws.receive_json()
            validator.validate(event)
            if event["type"] == "device.updated" and event["data"]["state"]["power"] == target:
                seen_state = True
            if event["type"] == "command.updated" and event["data"]["requestId"] == request_id and event["data"]["status"] == "success":
                seen_success = True
            if seen_state and seen_success:
                break
        assert seen_state and seen_success
    done = completed(ctx.client, request_id)
    assert done["attempts"] == 1 and done["status"] == "success"
    confirmed = ctx.client.get("/api/devices/" + LIGHT_ID).json()
    assert confirmed["state"]["power"] == target and confirmed["stateVersion"] > before["stateVersion"]
    with ctx.uow() as repo:
        assert repo.device(LIGHT_ID).state["power"] == target
    # The schema validates an actual response, not only its generated examples.
    doc = ctx.app.openapi()
    response_schema = doc["paths"]["/api/devices/{id}"]["get"]["responses"]["200"]["content"]["application/json"]["schema"]
    Draft202012Validator({**response_schema, "components": doc["components"]}, format_checker=FORMATS).validate(confirmed)


def test_concurrent_idempotency_conflict_and_one_physical_receipt(full_context):
    ctx, request_id = full_context, str(uuid4())
    body = {"requestId": request_id, "capability": "brightness", "value": 37}
    with ThreadPoolExecutor(max_workers=6) as pool:
        responses = list(pool.map(lambda _: ctx.client.post(f"/api/devices/{LIGHT_ID}/commands", json=body), range(6)))
    assert all(result.status_code == 202 for result in responses)
    assert completed(ctx.client, request_id)["status"] == "success"
    before = ctx.client.get("/api/devices/" + LIGHT_ID).json()
    assert ctx.client.post(f"/api/devices/{LIGHT_ID}/commands", json={**body, "value": 37.0}).status_code == 202
    after = ctx.client.get("/api/devices/" + LIGHT_ID).json()
    assert {k: v for k, v in after.items() if k != "lastSeenAt"} == {k: v for k, v in before.items() if k != "lastSeenAt"}
    conflict = ctx.client.post(f"/api/devices/{LIGHT_ID}/commands", json={**body, "value": 38})
    assert conflict.status_code == 409 and conflict.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"
    with Session(ctx.engine) as db:
        assert db.scalar(select(func.count()).select_from(CommandRow).where(CommandRow.request_id == request_id)) == 1
        assert db.scalar(select(func.count()).select_from(ReceiptRow).where(ReceiptRow.request_id == request_id)) == 1
        assert db.scalar(select(func.count()).select_from(DecisionRow).where(DecisionRow.request_id == request_id)) == 1


@pytest.mark.parametrize("capability,value", [("unknown", True), ("brightness", True), ("brightness", 101), ("color_temp", 4050), ("power", 1)])
def test_invalid_capability_never_admitted(full_context, capability, value):
    request_id = str(uuid4())
    response = full_context.client.post(f"/api/devices/{LIGHT_ID}/commands", json={"requestId": request_id, "capability": capability, "value": value})
    assert response.status_code == 422
    assert full_context.client.get("/api/commands/" + request_id).status_code == 404


def test_admission_transaction_failure_rolls_back_all_effects(full_context, monkeypatch):
    ctx, request_id = full_context, str(uuid4())
    before = ctx.client.get("/api/devices/" + LIGHT_ID).json()
    original = SqlHomeRepository.add_command
    def fail_after_writes(self, *args):
        original(self, *args)
        raise RuntimeError("injected transaction failure")
    monkeypatch.setattr(SqlHomeRepository, "add_command", fail_after_writes)
    response = ctx.client.post(f"/api/devices/{LIGHT_ID}/commands", json={"requestId": request_id, "capability": "power", "value": True})
    assert response.status_code == 500
    after = ctx.client.get("/api/devices/" + LIGHT_ID).json()
    assert {k: v for k, v in after.items() if k != "lastSeenAt"} == {k: v for k, v in before.items() if k != "lastSeenAt"}
    with Session(ctx.engine) as db:
        assert db.scalar(select(func.count()).select_from(CommandRow).where(CommandRow.request_id == request_id)) == 0
        assert db.scalar(select(func.count()).select_from(DecisionRow).where(DecisionRow.request_id == request_id)) == 0
        assert db.get(ReceiptRow, request_id) is None


def test_logout_revokes_ws_and_bad_origin_rejected(full_context):
    ctx = full_context
    with pytest.raises(WebSocketDisconnect):
        with ctx.client.websocket_connect("/ws/state", headers={"Origin": "http://bad.invalid"}):
            pass
    with ctx.client.websocket_connect("/ws/state", headers={"Origin": ctx.settings.origin}) as ws:
        assert ws.receive_json()["type"] == "state.snapshot"
        assert ctx.client.post("/api/auth/logout").status_code == 204
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
        assert closed.value.code == 4401
