from copy import deepcopy
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from app.data.home import SqlHomeRepository
from app.data.orm.home import DeviceRow, FurnitureRow
from app.models.home import SpaceInput


def body(document):
    return deepcopy({key: value for key, value in document.items() if key not in {"id", "version", "updatedAt"}})


def new_light(document):
    obj = deepcopy(document["objects"][0])
    obj.update(id=str(uuid4()), name="事务测试灯", xCm=100, yCm=100)
    return obj


def test_save_move_archive_conflict_and_real_history(full_context):
    c = full_context.client
    before = c.get("/api/floorplans/home").json()
    doc = body(before)
    obj = new_light(doc)
    doc["objects"].append(obj)
    saved = c.put("/api/floorplans/home", json={"expectedVersion": before["version"], "document": doc})
    assert saved.status_code == 200, saved.text
    result = saved.json()
    device_id = result["devicesCreated"][0]
    device = c.get(f"/api/devices/{device_id}").json()
    # A real control ACK must produce preserved history; never seed a fake curve.
    request_id = str(uuid4())
    assert c.post(f"/api/devices/{device_id}/commands", json={"requestId": request_id, "capability": "power", "value": True}).status_code == 202
    import time
    for _ in range(50):
        if c.get(f"/api/commands/{request_id}").json()["status"] == "success":
            break
        time.sleep(.03)
    logs = c.get(f"/api/devices/{device_id}/state-logs").json()
    assert any(row["value"] is True for row in logs["items"])
    device = c.get(f"/api/devices/{device_id}").json()
    moved = body(result["document"])
    moved["objects"][-1]["xCm"] = 120
    result2 = c.put("/api/floorplans/home", json={"expectedVersion": result["document"]["version"], "document": moved}).json()
    current = c.get(f"/api/devices/{device_id}").json()
    assert (current["state"], current["stateVersion"]) == (device["state"], device["stateVersion"])
    assert c.get("/api/floorplans/home").json()["objects"][-1]["xCm"] == 120
    assert c.put("/api/floorplans/home", json={"expectedVersion": before["version"], "document": doc}).status_code == 409
    removed = body(result2["document"])
    removed["objects"] = [item for item in removed["objects"] if item["id"] != obj["id"]]
    result3 = c.put("/api/floorplans/home", json={"expectedVersion": result2["document"]["version"], "document": removed}).json()
    assert result3["devicesArchived"] == [device_id]
    assert c.get(f"/api/devices/{device_id}").json()["archived"] is True
    assert c.get(f"/api/devices/{device_id}/state-logs").json() == logs
    assert c.post(f"/api/devices/{device_id}/commands", json={"requestId": str(uuid4()), "capability": "power", "value": False}).status_code == 404
    removed["objects"].append(obj)
    assert c.put("/api/floorplans/home", json={"expectedVersion": result3["document"]["version"], "document": removed}).status_code == 422


def test_space_transaction_rollback(full_context, monkeypatch):
    c = full_context.client
    before = c.get("/api/floorplans/home").json()
    with full_context.uow() as repo:
        counts = [repo.db.scalar(select(func.count()).select_from(cls)) for cls in (FurnitureRow, DeviceRow)]
    doc = body(before)
    obj = new_light(doc)
    doc["objects"].append(obj)
    original = SqlHomeRepository.persist_space
    def fail_after_writes(self, *args):
        original(self, *args)
        raise RuntimeError("test transaction failure")
    monkeypatch.setattr(SqlHomeRepository, "persist_space", fail_after_writes)
    assert c.put("/api/floorplans/home", json={"expectedVersion": before["version"], "document": doc}).status_code == 500
    assert c.get("/api/floorplans/home").json() == before
    with full_context.uow() as repo:
        assert [repo.db.scalar(select(func.count()).select_from(cls)) for cls in (FurnitureRow, DeviceRow)] == counts


@pytest.mark.parametrize("change", [
    lambda d: d["objects"][0].update(widthCm=-1),
    lambda d: d["objects"][0].update(xCm=0, rotationDeg=45),
    lambda d: d["rooms"].append({**d["rooms"][0], "id": str(uuid4())}),
    lambda d: d["objects"][0].update(state={"power": True}),
])
def test_invalid_space_is_atomic(full_context, change):
    c = full_context.client
    before = c.get("/api/floorplans/home").json()
    doc = body(before)
    change(doc)
    assert c.put("/api/floorplans/home", json={"expectedVersion": before["version"], "document": doc}).status_code == 422
    assert c.get("/api/floorplans/home").json() == before


def test_room_boundary_semantics():
    from app.services.catalog.geometry import room_for, validate_geometry
    room_a = dict(id=str(uuid4()), name="左", xCm=100, yCm=100, widthCm=200, depthCm=200)
    room_b = dict(id=str(uuid4()), name="右", xCm=300, yCm=100, widthCm=200, depthCm=200)
    doc = SpaceInput(schemaVersion=1, widthCm=500, heightCm=500, rooms=[room_a, room_b], walls=[], objects=[])
    validate_geometry(doc)
    from types import SimpleNamespace
    assert str(room_for(SimpleNamespace(xCm=200, yCm=100), doc)) == room_b["id"]
    assert room_for(SimpleNamespace(xCm=450, yCm=100), doc) is None


def test_concurrent_space_saves_serialize_and_pending_deletion_cancels(full_context):
    from concurrent.futures import ThreadPoolExecutor

    from app.core.errors import AppError
    from app.models.home import SpaceInput
    context = full_context
    before = context.client.get('/api/floorplans/home').json()
    document = SpaceInput(**body(before))
    def save():
        try:
            context.runtime.floorplan.save(before['version'], document, context.session['user']['id'])
            return 200
        except AppError as exc:
            return exc.status
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(lambda _: save(), range(2))) == [200, 409]
    assert context.client.get('/api/floorplans/home').json()['version'] == before['version'] + 1
    # A stopped dispatcher gives a deterministic accepted-but-not-sent command.
    context.client.portal.call(context.runtime.control.stop)
    current = context.client.get('/api/floorplans/home').json()
    obj = new_light(current)
    added = context.client.post('/api/furniture', json={'floorplanVersion': current['version'], 'object': obj}).json()
    device_id, request_id = added['item']['deviceId'], str(uuid4())
    accepted = context.client.post(f'/api/devices/{device_id}/commands', json={'requestId': request_id, 'capability': 'power', 'value': True})
    assert accepted.status_code == 202 and accepted.json()['status'] == 'pending'
    deleted = context.client.delete('/api/furniture/' + obj['id'], params={'floorplanVersion': added['floorplanVersion']})
    assert deleted.status_code == 200
    assert context.client.get('/api/commands/' + request_id).json()['status'] == 'cancelled'
    archived = context.client.get('/api/devices/' + device_id).json()
    assert archived['archived'] and archived['lease'] is None and archived['state']['power'] is False
