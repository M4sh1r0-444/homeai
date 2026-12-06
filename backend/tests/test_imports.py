import time
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import func, select
from test_spaces import body

from app.data.auth import unit_of_work
from app.data.home import SqlHomeRepository
from app.data.orm.home import (
    CategoryRow,
    DeviceRow,
    DeviceTypeRow,
    FloorplanRow,
    FurnitureRow,
    FurnitureTypeRow,
    RoomRow,
)
from app.models.planned import Export
from app.services.catalog.auth import AuthService
from app.services.catalog.imports import digest


def counts(context):
    with context.uow() as repo:
        return {cls.__tablename__: repo.db.scalar(select(func.count()).select_from(cls)) for cls in
                (FloorplanRow, FurnitureRow, DeviceRow, RoomRow, DeviceTypeRow, FurnitureTypeRow, CategoryRow)}


def payload_for(c, new_types=False):
    exported = c.get('/api/furniture/export')
    assert exported.status_code == 200, exported.text
    payload = exported.json()
    source = payload['document']
    obj = deepcopy(source['objects'][0])
    obj.update(id=str(uuid4()), name='导入测试物品', xCm=80, yCm=160)
    source.update(rooms=[], walls=[], objects=[obj])
    if new_types:
        code = 'import_' + uuid4().hex[:12]
        source['deviceTypes'] = [{'code': code, 'name': '导入设备', 'iconKey': 'generic', 'capabilities': [
            {'key': 'power', 'label': '开关', 'dataType': 'boolean', 'writable': True, 'defaultValue': False}]}]
        source['furnitureTypes'] = [{'code': code + '_item', 'name': '导入模板', 'category': code + '_category',
            'defaultWidthCm': 30, 'defaultDepthCm': 30, 'defaultHeightCm': 30, 'iconKey': 'generic',
            'imagePath': '/assets/generic.svg', 'attributeDefinitions': [], 'deviceTypeCode': code}]
        obj['typeCode'] = code + '_item'
    return payload


def preview(c, payload):
    version = c.get('/api/floorplans/home').json()['version']
    response = c.post('/api/furniture/import/validate', json={'floorplanVersion': version, 'payload': payload})
    assert response.status_code == 200, response.text
    return response.json()


def remove_added(c, ids):
    current = c.get('/api/floorplans/home').json()
    doc = body(current)
    doc['objects'] = [obj for obj in doc['objects'] if obj['id'] not in ids]
    assert c.put('/api/floorplans/home', json={'expectedVersion': current['version'], 'document': doc}).status_code == 200


def test_preview_no_business_write_and_commit_idempotency(full_context):
    c = full_context.client
    payload = payload_for(c, True)
    before = c.get('/api/floorplans/home').json()
    before_counts = counts(full_context)
    result = preview(c, payload)
    assert result['valid'] and result['preview']['objects'] == 1
    assert c.get('/api/floorplans/home').json() == before
    assert counts(full_context) == before_counts
    with full_context.uow() as repo:
        stored = repo.import_token(digest(result['importToken']))
        assert stored and stored.payload == Export.model_validate(payload).model_dump(mode='json') and stored.request_id is None
    request = {'requestId': str(uuid4()), 'importToken': result['importToken']}
    response = c.post('/api/furniture/import/commit', json=request)
    assert response.status_code == 200, response.text
    assert response.json()['createdCounts']['deviceTypes'] == 1
    assert c.post('/api/furniture/import/commit', json=request).json() == response.json()
    assert c.post('/api/furniture/import/commit', json={**request, 'requestId': str(uuid4())}).status_code == 409
    assert c.post('/api/furniture/import/commit', json={**request, 'importToken': 'different'}).status_code == 409
    obj_id = payload['document']['objects'][0]['id']
    projection = c.get('/api/furniture/' + obj_id).json()
    device_id = projection['deviceId']
    rid = str(uuid4())
    assert c.post(f'/api/devices/{device_id}/commands', json={'requestId': rid, 'capability': 'power', 'value': True}).status_code == 202
    for _ in range(50):
        if c.get('/api/commands/' + rid).json()['status'] == 'success':
            break
        time.sleep(.03)
    assert c.get('/api/devices/' + device_id).json()['state']['power'] is True
    text = str(c.get('/api/furniture/export').json())
    assert all(key not in text for key in ('stateVersion', 'lastSeenAt', 'password', 'csrfToken', 'deviceId'))
    remove_added(c, {obj_id})


def test_import_atomic_rollback_including_new_types(full_context, monkeypatch):
    c = full_context.client
    payload = payload_for(c, True)
    result = preview(c, payload)
    before, before_counts = c.get('/api/floorplans/home').json(), counts(full_context)
    original = SqlHomeRepository.persist_space
    def fail(self, *args):
        original(self, *args)
        raise RuntimeError('test atomic import failure')
    monkeypatch.setattr(SqlHomeRepository, 'persist_space', fail)
    request = {'requestId': str(uuid4()), 'importToken': result['importToken']}
    assert c.post('/api/furniture/import/commit', json=request).status_code == 500
    assert c.get('/api/floorplans/home').json() == before
    assert counts(full_context) == before_counts
    with full_context.uow() as repo:
        assert repo.import_token(digest(result['importToken'])).request_id is None
    monkeypatch.setattr(SqlHomeRepository, 'persist_space', original)
    assert c.post('/api/furniture/import/commit', json=request).status_code == 200
    remove_added(c, {payload['document']['objects'][0]['id']})


def test_import_conflict_expiry_and_owner(full_context):
    c = full_context.client
    payload = payload_for(c)
    first = preview(c, payload)
    current = c.get('/api/floorplans/home').json()
    assert c.put('/api/floorplans/home', json={'expectedVersion': current['version'], 'document': body(current)}).status_code == 200
    assert c.post('/api/furniture/import/commit', json={'requestId': str(uuid4()), 'importToken': first['importToken']}).status_code == 409
    second = preview(c, payload)
    full_context.runtime.imports.clock = lambda: datetime.now(UTC) + timedelta(minutes=6)
    assert c.post('/api/furniture/import/commit', json={'requestId': str(uuid4()), 'importToken': second['importToken']}).status_code == 409
    full_context.runtime.imports.clock = lambda: datetime.now(UTC)
    third = preview(c, payload)
    name, password = 'import_owner_' + uuid4().hex[:10], uuid4().hex
    AuthService(unit_of_work(full_context.engine)).bootstrap([(name, password, 'admin')])
    login = c.post('/api/auth/login', json={'username': name, 'password': password}).json()
    c.headers['X-CSRF-Token'] = login['csrfToken']
    assert c.post('/api/furniture/import/commit', json={'requestId': str(uuid4()), 'importToken': third['importToken']}).status_code == 404


def test_import_invalid_one_item_schema_compatibility_and_size(full_context):
    c = full_context.client
    base = payload_for(c)
    before, before_counts = c.get('/api/floorplans/home').json(), counts(full_context)
    invalid = deepcopy(base)
    invalid['document']['objects'][0]['id'] = before['objects'][0]['id']
    assert preview(c, invalid)['valid'] is False
    invalid = deepcopy(base)
    invalid['document']['objects'].append({**invalid['document']['objects'][0], 'id': str(uuid4()), 'xCm': 0})
    result = preview(c, invalid)
    assert not result['valid'] and result['importToken'] is None and result['errors']
    invalid = deepcopy(base)
    invalid['document']['furnitureTypes'][0]['defaultWidthCm'] += 1
    assert not preview(c, invalid)['valid']
    invalid = deepcopy(base)
    invalid['document']['widthCm'] += 20
    assert not preview(c, invalid)['valid']
    invalid = deepcopy(base)
    invalid['schemaVersion'] = 99
    assert c.post('/api/furniture/import/validate', json={'floorplanVersion': before['version'], 'payload': invalid}).status_code == 422
    too_large = {'floorplanVersion': before['version'], 'payload': {'padding': 'x' * (5 * 1024 * 1024 + 65536)}}
    assert c.post('/api/furniture/import/validate', json=too_large).status_code == 422
    assert c.get('/api/floorplans/home').json() == before
    assert counts(full_context) == before_counts


def test_blank_initialization_never_overwrites_existing_and_member_denied(full_context):
    c = full_context.client
    before = c.get('/api/floorplans/home').json()
    blank = {'document': {'schemaVersion': 1, 'widthCm': 600, 'heightCm': 500, 'rooms': [], 'walls': [], 'objects': []}}
    assert c.post('/api/floorplans/home', json=blank).status_code == 409
    assert c.get('/api/floorplans/home').json() == before
    session = c.post('/api/auth/login', json={'username': full_context.username + 'm', 'password': full_context.password}).json()
    c.headers['X-CSRF-Token'] = session['csrfToken']
    assert c.post('/api/floorplans/home', json=blank).status_code == 403
    assert c.get('/api/furniture/export').status_code == 403
