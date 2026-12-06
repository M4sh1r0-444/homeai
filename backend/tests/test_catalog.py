import time
from copy import deepcopy
from uuid import uuid4

from test_spaces import body


def make_type(c):
    code = "humidifier_" + uuid4().hex[:12]
    data = {"code": code, "name": "测试加湿器", "iconKey": "generic", "capabilities": [
        {"key": "power", "label": "开关", "dataType": "boolean", "writable": True, "defaultValue": False},
        {"key": "humidity_target", "label": "目标湿度", "dataType": "number", "writable": True,
         "defaultValue": 50, "min": 20, "max": 80, "step": 5, "unit": "%"}]}
    response = c.post("/api/device-types", json=data)
    assert response.status_code == 201, response.text
    device_type = response.json()
    template = {"code": code, "name": "测试加湿器模板", "category": "appliance", "iconKey": "unknown_generic",
        "defaultWidthCm": 30, "defaultDepthCm": 30, "defaultHeightCm": 40, "imagePath": "/assets/generic.svg",
        "attributeDefinitions": [], "deviceTypeId": device_type["id"]}
    response = c.post("/api/furniture-types", json=template)
    assert response.status_code == 201, response.text
    return device_type, response.json()


def instantiate(c, template):
    before = c.get("/api/floorplans/home").json()
    doc = body(before)
    obj = dict(id=str(uuid4()), typeId=template["id"], name="配置实例", xCm=80, yCm=80, widthCm=30, depthCm=30, heightCm=40, rotationDeg=0, attributes={})
    doc["objects"].append(obj)
    response = c.put("/api/floorplans/home", json={"expectedVersion": before["version"], "document": doc})
    assert response.status_code == 200, response.text
    return response.json()["devicesCreated"][0], obj


def test_new_type_real_control_archive_and_incompatible_change(full_context):
    c = full_context.client
    dtype, template = make_type(c)
    device_id, obj = instantiate(c, template)
    request_id = str(uuid4())
    assert c.post(f"/api/devices/{device_id}/commands", json={"requestId": request_id, "capability": "humidity_target", "value": 55}).status_code == 202
    for _ in range(50):
        if c.get(f"/api/commands/{request_id}").json()["status"] == "success":
            break
        time.sleep(.03)
    assert c.get(f"/api/devices/{device_id}").json()["state"]["humidity_target"] == 55
    assert c.post(f"/api/devices/{device_id}/commands", json={"requestId": str(uuid4()), "capability": "humidity_target", "value": 51}).status_code == 422
    edit = {key: value for key, value in dtype.items() if key not in {"id", "version", "archived"}}
    edit = deepcopy(edit)
    edit["capabilities"][1]["max"] = 70
    assert c.put(f'/api/device-types/{dtype["id"]}', json={**edit, "expectedVersion": 1}).status_code == 409
    assert c.delete(f'/api/furniture-types/{template["id"]}?expectedVersion=1').status_code == 204
    assert c.get(f"/api/devices/{device_id}").json()["state"]["humidity_target"] == 55
    before = c.get("/api/floorplans/home").json()
    doc = body(before)
    doc["objects"] = [item for item in doc["objects"] if item["id"] != obj["id"]]
    assert c.put("/api/floorplans/home", json={"expectedVersion": before["version"], "document": doc}).status_code == 200
    before = c.get("/api/floorplans/home").json()
    doc = body(before)
    doc["objects"].append({**obj, "id": str(uuid4())})
    assert c.put("/api/floorplans/home", json={"expectedVersion": before["version"], "document": doc}).status_code == 422


def test_capability_defaults_local_images_and_member_permissions(full_context):
    c = full_context.client
    assert c.get('/api/health').status_code == 200
    types = c.get('/api/device-types?pageSize=100').json()["items"]
    codes = {item["code"] for item in types}
    assert {"light", "air_conditioner", "curtain", "temperature_sensor", "humidity_sensor", "illuminance_sensor", "presence_sensor"} <= codes
    templates = c.get('/api/furniture-types?pageSize=100').json()["items"]
    assert all(item["imagePath"].startswith('/assets/') for item in templates)
    bad = {"code": "bad_" + uuid4().hex[:8], "name": "错步长", "iconKey": "generic", "capabilities": [
        {"key": "level", "label": "目标", "dataType": "number", "writable": True, "defaultValue": 51, "min": 20, "max": 80, "step": 5, "unit": "%"}]}
    assert c.post('/api/device-types', json=bad).status_code == 422
    response = c.post('/api/auth/login', json={"username": full_context.username + 'm', "password": full_context.password})
    c.headers['X-CSRF-Token'] = response.json()['csrfToken']
    assert c.post('/api/device-types', json=bad).status_code == 403
    assert c.post('/api/categories', json={"code": "test_category", "name": "测试"}).status_code == 403


def test_air_curtain_capabilities_use_same_control_path(full_context):
    c = full_context.client
    templates = c.get('/api/furniture-types?pageSize=100').json()['items']
    types = {item['id']: item for item in c.get('/api/device-types?pageSize=100').json()['items']}
    for code in ('wall_ac', 'curtain_panel'):
        template = next(item for item in templates if item['code'] == code)
        device_id, obj = instantiate(c, template)
        for cap in types[template['deviceTypeId']]['capabilities']:
            value = True if cap['dataType'] == 'boolean' else cap['options'][-1] if cap['dataType'] == 'enum' else cap['min'] + cap['step']
            request_id = str(uuid4())
            assert c.post(f'/api/devices/{device_id}/commands', json={'requestId': request_id, 'capability': cap['key'], 'value': value}).status_code == 202
            for _ in range(50):
                if c.get(f'/api/commands/{request_id}').json()['status'] == 'success':
                    break
                time.sleep(.03)
            assert c.get(f'/api/devices/{device_id}').json()['state'][cap['key']] == value
        current = c.get('/api/floorplans/home').json()
        doc = body(current)
        doc['objects'] = [item for item in doc['objects'] if item['id'] != obj['id']]
        assert c.put('/api/floorplans/home', json={'expectedVersion': current['version'], 'document': doc}).status_code == 200
