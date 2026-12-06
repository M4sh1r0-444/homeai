from copy import deepcopy
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from jsonschema import Draft202012Validator, ValidationError
from pydantic import TypeAdapter
from pydantic import ValidationError as ModelError
from schema_checks import FORMATS

from app.api.application import create_app
from app.api.contracts import EVENTS, EventAdapter, event_schema, sample
from app.models.home import Capability, CommandRequest, FurnitureObject


def test_every_operation_example_and_schema_format():
    doc = create_app(None, None, lambda: False).openapi()
    count = 0
    for path in doc["paths"].values():
        for operation in path.values():
            if not isinstance(operation, dict):
                continue
            for code in ['200', '201', '202']:
                if code in operation.get('responses', {}):
                    assert 'example' in operation['responses'][code]['content']['application/json']
            sections = [operation.get("requestBody", {}), *operation.get("responses", {}).values()]
            for section in sections:
                media = section.get("content", {}).get("application/json", {})
                if "example" in media:
                    schema = {**media["schema"], "components": doc["components"]}
                    Draft202012Validator.check_schema(schema)
                    Draft202012Validator(schema, format_checker=FORMATS).validate(media["example"])
                    count += 1
    assert count > 500
    command = doc["paths"]["/api/devices/{id}/commands"]["post"]
    schema = {**command["requestBody"]["content"]["application/json"]["schema"], "components": doc["components"]}
    invalid = {"requestId": "invalid", "capability": "power", "value": True}
    with pytest.raises(ValidationError):
        Draft202012Validator(schema, format_checker=FORMATS).validate(invalid)


def test_all_ws_variants_schema_and_model_and_bad_time():
    schema = event_schema()
    validator = Draft202012Validator(schema, format_checker=FORMATS)
    Draft202012Validator.check_schema(schema)
    for model in EVENTS:
        local = model.model_json_schema()
        payload = sample(local, local.get("$defs", {}))
        validator.validate(payload)
        EventAdapter.validate_python(payload)
        payload["occurredAt"] = "not-a-time"
        with pytest.raises(ValidationError):
            validator.validate(payload)


@pytest.mark.parametrize("value", [True, "20", -1, 101, 10.5, float("nan"), float("inf")])
def test_numeric_capability_rejects_bad_values(value):
    cap = Capability(key="brightness", label="亮度", dataType="number", writable=True,
                     defaultValue=100, min=0, max=100, step=1, unit="%")
    with pytest.raises(ValueError):
        cap.check(value)


def test_type_exactness_schema_unknown_keys_and_no_runtime_state_in_space():
    boolean = Capability(key="power", label="开关", dataType="boolean", writable=True, defaultValue=False)
    for bad in [0, 1, "true"]:
        with pytest.raises(ValueError):
            boolean.check(bad)
    base = {"requestId": str(uuid4()), "capability": "power", "value": True}
    for changed in [{**base, "source": "auto"}, {**base, "requestId": "bad"}, {**base, "value": []}]:
        with pytest.raises(ModelError):
            CommandRequest.model_validate(changed)
    space = {"id": str(uuid4()), "typeId": str(uuid4()), "name": "灯", "xCm": 20,
             "yCm": 20, "widthCm": 10, "depthCm": 10, "heightCm": 10, "rotationDeg": 0, "attributes": {}}
    for key in ["deviceId", "state", "roomId"]:
        with pytest.raises(ModelError):
            FurnitureObject.model_validate({**space, key: {}})
    invalid = deepcopy(space)
    invalid["xCm"] = True
    with pytest.raises(ModelError):
        FurnitureObject.model_validate(invalid)
    TypeAdapter(datetime).validate_python(datetime.now(UTC))
