from uuid import uuid4

from test_control import completed
from test_spaces import new_light


def test_real_history_pagination_time_empty_and_archived(full_context):
    c = full_context.client
    before = c.get('/api/floorplans/home').json()
    obj = new_light(before)
    added = c.post('/api/furniture', json={'floorplanVersion': before['version'], 'object': obj}).json()
    device_id = added['item']['deviceId']
    assert c.get(f'/api/devices/{device_id}/state-logs?capability=brightness').json()['total'] == 0
    for capability, value in [('brightness', 35), ('brightness', 45), ('power', True), ('power', False)]:
        request_id = str(uuid4())
        assert c.post(f'/api/devices/{device_id}/commands', json={'requestId': request_id, 'capability': capability, 'value': value}).status_code == 202
        assert completed(c, request_id)['status'] == 'success'
    numeric = c.get(f'/api/devices/{device_id}/state-logs?capability=brightness').json()
    assert [row['value'] for row in numeric['items']] == [35, 45]
    boolean = c.get(f'/api/devices/{device_id}/state-logs?capability=power').json()
    assert [row['value'] for row in boolean['items']] == [True, False]
    first = c.get(f'/api/devices/{device_id}/state-logs', params={'capability': 'brightness', 'pageSize': 1}).json()
    second = c.get(f'/api/devices/{device_id}/state-logs', params={'capability': 'brightness', 'pageSize': 1, 'page': 2}).json()
    assert first['total'] == second['total'] == 2
    assert first['items'][0]['id'] != second['items'][0]['id']
    assert c.get(f'/api/devices/{device_id}/state-logs', params={'capability': 'brightness', 'from': numeric['items'][1]['at']}).json()['total'] == 1
    assert c.get(f'/api/devices/{device_id}/state-logs?from=2026-12-06T00:00:00').status_code == 422
    assert c.get(f'/api/devices/{device_id}/state-logs?capability=unknown_key').status_code == 422
    current = c.get('/api/floorplans/home').json()
    assert c.delete('/api/furniture/' + obj['id'], params={'floorplanVersion': current['version']}).status_code == 200
    assert c.get(f'/api/devices/{device_id}').json()['archived'] is True
    assert c.get(f'/api/devices/{device_id}/state-logs?capability=brightness').json() == numeric
    listed = c.get('/api/devices', params={'includeArchived': True, 'q': obj['name'], 'pageSize': 100}).json()
    assert any(item['id'] == device_id and item['archived'] for item in listed['items'])
    assert not any(item['id'] == device_id for item in c.get('/api/devices?pageSize=100').json()['items'])
