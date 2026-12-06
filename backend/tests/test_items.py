from uuid import uuid4

from test_spaces import body, new_light


def test_item_crud_filters_and_room_reassignment(full_context):
    c = full_context.client
    before = c.get('/api/floorplans/home').json()
    obj = new_light(before)
    obj['name'] = 'CaseSensitive_Lamp'
    added = c.post('/api/furniture', json={'floorplanVersion': before['version'], 'object': obj})
    assert added.status_code == 201, added.text
    result = added.json()
    device_id = result['item']['deviceId']
    assert c.get('/api/furniture/' + obj['id']).json()['deviceId'] == device_id
    matches = c.get('/api/furniture', params={'q': 'casesensitive', 'category': 'lighting', 'roomId': str(result['item']['roomId'])}).json()
    assert matches['total'] == 1
    assert c.get('/api/furniture', params={'q': 'casesensitive', 'category': 'sensor'}).json()['total'] == 0
    changed = {**obj, 'xCm': 120, 'rotationDeg': 90}
    updated = c.put('/api/furniture/' + obj['id'], json={'floorplanVersion': result['floorplanVersion'], 'object': changed})
    assert updated.status_code == 200
    assert updated.json()['item']['deviceId'] == device_id
    wrong = c.put('/api/furniture/' + str(uuid4()), json={'floorplanVersion': updated.json()['floorplanVersion'], 'object': obj})
    assert wrong.status_code in {404, 422}
    assert c.delete('/api/furniture/' + obj['id'], params={'floorplanVersion': before['version']}).status_code == 409
    deleted = c.delete('/api/furniture/' + obj['id'], params={'floorplanVersion': updated.json()['floorplanVersion']})
    assert deleted.status_code == 200
    assert deleted.json()['archivedDeviceId'] == device_id
    assert c.get('/api/furniture/' + obj['id']).status_code == 404
    # Deleting a room only changes assignment; preserve all original objects and restore the room.
    current = c.get('/api/floorplans/home').json()
    original_room = current['rooms'][0]
    removed = c.delete('/api/rooms/' + original_room['id'], params={'floorplanVersion': current['version']})
    assert removed.status_code == 200
    assert c.get('/api/furniture?roomId=unassigned').json()['total'] >= 1
    assert len(c.get('/api/floorplans/home').json()['objects']) == len(current['objects'])
    restored = c.post('/api/rooms', json={'floorplanVersion': removed.json()['floorplanVersion'], 'room': original_room})
    assert restored.status_code == 201
    after = c.get('/api/floorplans/home').json()
    assert body(after) == body(current)
