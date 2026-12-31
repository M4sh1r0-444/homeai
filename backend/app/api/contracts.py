"""Complete endpoint inventory; unimplemented operations remain honest HTTP 501 stubs."""
from copy import deepcopy
from typing import Annotated, Literal, Union
from uuid import UUID

from pydantic import Field, TypeAdapter, create_model

from app.models import ai as ai_models
from app.models import home as h
from app.models import planned as p
from app.models.auth import AuthResponse, LoginRequest
from app.models.automation import ReadingInjection, SimulationProfile

# (method, path, request, response, success code, task, permission)
OPERATIONS = []


def operation(method, path, request, response, status=200, task="T03", permission="member"):
    OPERATIONS.append((method, "/api" + path, request, response, status, task, permission))


operation("GET", "/categories", None, h.Page[h.CategoryInput], task="T07")
operation("POST", "/categories", h.CategoryInput, h.CategoryInput, 201, "T07", "admin")
for resource, create, update, result in [
    ("device-types", h.DeviceTypeInput, p.DeviceTypeUpdate, h.DeviceType),
    ("furniture-types", h.FurnitureTypeInput, p.FurnitureTypeUpdate, h.FurnitureType),
]:
    operation("GET", "/" + resource, None, h.Page[result], task="T07")
    operation("POST", "/" + resource, create, result, 201, "T07", "admin")
    operation("PUT", "/" + resource + "/{id}", update, result, task="T07", permission="admin")
    operation("DELETE", "/" + resource + "/{id}", None, None, 204, "T07", "admin")
operation("GET", "/floorplans/home", None, h.Floorplan, task="T04")
operation("POST", "/floorplans/home", p.SpaceCreate, h.Floorplan, 201, "T09", "admin")
operation("PUT", "/floorplans/home", h.FloorplanSave, p.FloorplanResult, task="T06", permission="admin")
operation("GET", "/rooms", None, p.Rooms, task="T04")
operation("POST", "/rooms", p.RoomWrite, p.RoomResult, 201, "T06", "admin")
operation("PUT", "/rooms/{id}", p.RoomWrite, p.RoomResult, task="T06", permission="admin")
operation("DELETE", "/rooms/{id}", None, p.VersionResult, task="T06", permission="admin")
operation("GET", "/furniture", None, p.FurniturePage, task="T04")
operation("GET", "/furniture/export", None, p.Export, task="T09", permission="admin")
operation("POST", "/furniture/import/validate", p.ImportValidate, p.ImportPreview, task="T09", permission="admin")
operation("POST", "/furniture/import/commit", p.ImportCommit, p.ImportResult, task="T09", permission="admin")
operation("GET", "/furniture/{id}", None, h.Furniture, task="T08")
operation("POST", "/furniture", p.ObjectWrite, p.FurnitureResult, 201, "T08", "admin")
operation("PUT", "/furniture/{id}", p.ObjectWrite, p.FurnitureResult, task="T08", permission="admin")
operation("DELETE", "/furniture/{id}", None, p.DeleteFurniture, task="T08", permission="admin")
operation("GET", "/devices", None, h.Page[h.Device], task="T04")
operation("GET", "/devices/{id}", None, h.Device, task="T04")
operation("GET", "/state", None, h.StateSnapshot, task="T04")
operation("POST", "/devices/{id}/commands", h.CommandRequest, h.Command, 202, "T04")
operation("GET", "/commands/{requestId}", None, h.Command, task="T04")
operation("GET", "/commands", None, h.Page[h.Command], task="T05")
operation("POST", "/devices/{id}/resume-auto", h.RequestId, p.ResumeResult, task="T12")
operation("GET", "/devices/{id}/state-logs", None, h.Page[h.StateLog], task="T10")
operation("GET", "/scenes", None, h.Page[p.Scene], task="T12")
operation("POST", "/scenes", p.SceneInput, p.Scene, 201, "T12", "admin")
operation("PUT", "/scenes/{id}", p.SceneUpdate, p.Scene, task="T12", permission="admin")
operation("DELETE", "/scenes/{id}", None, None, 204, "T12", "admin")
operation("POST", "/scenes/{id}/executions", h.RequestId, p.Execution, 202, "T12")
operation("GET", "/scene-executions", None, h.Page[p.Execution], task="T12")
operation("GET", "/scene-executions/{id}", None, p.Execution, task="T12")
operation("POST", "/scene-executions/{id}/cancel", h.RequestId, p.Execution, task="T12")
operation("GET", "/settings/strategy", None, p.StrategySettings, task="T13")
operation("PUT", "/settings/strategy", p.SettingsWrite, p.StrategySettings, task="T13", permission="admin")
operation("GET", "/decision-logs", None, h.Page[p.Decision], task="T11")
operation("GET", "/automation-bindings", None, p.Bindings, task="T13")
operation("PUT", "/automation-bindings", p.BindingsWrite, p.Bindings, task="T13", permission="admin")
operation("GET", "/env/latest", None, p.Environment, task="T11")
operation("GET", "/env/readings", None, h.Page[p.Reading], task="T11")
operation("GET", "/simulator", None, p.Simulator, task="T11", permission="admin")
operation("PUT", "/simulator", p.SimulatorWrite, p.Simulator, task="T11", permission="admin")
operation("POST", "/simulator/profile", SimulationProfile, p.Simulator, task="T11", permission="admin")
operation("POST", "/simulator/rooms/{id}/reading", ReadingInjection, p.Environment, task="T11", permission="admin")
operation("POST", "/simulator/devices/{id}/fault", h.FaultRequest, h.FaultState, task="T05", permission="admin")
operation("POST", "/nl/parse", p.NLParse, p.NLPreview, task="T14")
operation("POST", "/nl/cancel", p.NLCancel, None, 204, "T14")
operation("POST", "/nl/execute", p.NLExecute, p.NLAccepted, 202, "T14")
operation("GET", "/nl/executions/{id}", None, p.NLExecution, task="T14")
operation("GET", "/ai/config", None, ai_models.AIConfigState, task="T15")
operation("PUT", "/ai/config", ai_models.AIConfigWrite, ai_models.AIConfigState, task="T15")
operation("DELETE", "/ai/config", None, ai_models.AIConfigState, task="T15")
operation("POST", "/ai/config/test", ai_models.AIConfigTest, ai_models.AIConfigTestResult, task="T15")
operation("GET", "/ai/permissions", None, ai_models.AIPermissionsState, task="T15")
operation("PUT", "/ai/permissions", ai_models.AIPermissionsWrite, ai_models.AIPermissionsState, task="T15", permission="admin")
operation("DELETE", "/ai/permissions/audit", None, ai_models.AIPermissionsState, task="T15", permission="admin")
operation("POST", "/ai/plan", ai_models.AIPlanRequest, ai_models.AIPlanPreview, task="T15")
operation("POST", "/ai/cancel", ai_models.AICancelRequest, None, 204, "T15")
operation("POST", "/ai/execute", ai_models.AIExecuteRequest, ai_models.AIExecuteResult, task="T15")

EVENT_DATA = {
    "state.snapshot": h.StateSnapshot, "device.updated": h.Device, "command.updated": h.Command,
    "scene.updated": p.Execution,
    "floorplan.updated": create_model("FloorplanChanged", __base__=h.DTO, id=(Literal["home"], ...), version=(int, ...)),
    "catalog.updated": create_model("CatalogChanged", __base__=h.DTO, resource=(str, ...), id=(UUID, ...), version=(int, ...)),
    "settings.updated": create_model("SettingsChanged", __base__=h.DTO, version=(int, ...)),
    "env.updated": p.Environment,
    "resync.required": create_model("ResyncRequired", __base__=h.DTO, reason=(str, ...)),
}
EVENTS = [create_model(name.replace(".", "_") + "_event", __base__=h.DTO,
    schemaVersion=(Literal[1], ...), eventId=(UUID, ...), type=(Literal[name], ...),
    occurredAt=(h.AwareDatetime, ...), data=(model, ...)) for name, model in EVENT_DATA.items()]
EventAdapter = TypeAdapter(Annotated[Union[tuple(EVENTS)], Field(discriminator="type")])


def sample(schema, definitions):
    if "$ref" in schema:
        return sample(definitions[schema["$ref"].rsplit("/", 1)[1]], definitions)
    if "default" in schema:
        return deepcopy(schema["default"])
    if "const" in schema:
        return schema["const"]
    if "enum" in schema:
        return schema["enum"][0]
    for key in ["anyOf", "oneOf"]:
        if key in schema:
            return sample({**{k: v for k, v in schema.items() if k != key}, **schema[key][0]}, definitions)
    kind = schema.get("type")
    if kind == "object":
        return {key: sample(value, definitions) for key, value in schema.get("properties", {}).items()}
    if kind == "array":
        return [sample(schema["items"], definitions) for _ in range(schema.get("minItems", 0))]
    if kind == "boolean":
        return False
    if kind in {"integer", "number"}:
        return max(schema.get("minimum", 0), schema["exclusiveMinimum"] + 1 if "exclusiveMinimum" in schema else 0)
    if kind == "null":
        return None
    if schema.get("format") == "uuid":
        return "11111111-1111-4111-8111-111111111111"
    if schema.get("format") == "date-time":
        return "2026-12-06T00:00:00Z"
    if schema.get("pattern", "").startswith("^/assets/"):
        return "/assets/light.svg"
    return "example_key"


def model_schema(model, components):
    adapter = TypeAdapter(model)
    schema = adapter.json_schema(ref_template="#/components/schemas/{model}")
    definitions = schema.pop("$defs", {})
    components.update(definitions)
    example = sample(schema, components)
    adapter.validate_python(example)
    return schema, example


def install_openapi(app):
    original = app.openapi

    def generate():
        doc = original()
        components = doc.setdefault("components", {}).setdefault("schemas", {})
        error_schema, error_example = model_schema(h.ErrorEnvelope, components)
        errors_by_status = {400: "BAD_REQUEST", 401: "UNAUTHENTICATED", 403: "FORBIDDEN", 404: "NOT_FOUND",
                            409: "VERSION_CONFLICT", 422: "VALIDATION_ERROR", 429: "RATE_LIMITED",
                            500: "INTERNAL_ERROR", 501: "NOT_IMPLEMENTED", 503: "DEPENDENCY_UNAVAILABLE"}
        def error_for(code):
            result = deepcopy(error_example)
            result["error"]["code"] = errors_by_status[code]
            result["error"]["message"] = "请求未完成，请按错误码处理"
            return result
        doc["components"]["securitySchemes"] = {"session": {"type": "apiKey", "in": "cookie", "name": "session"}}
        for method, path, request, response, status, task, permission in OPERATIONS:
            implemented = any(getattr(route, "path", None) == path and method in getattr(route, "methods", set()) for route in app.routes)
            item = {"operationId": method.lower() + "_" + path.replace("/", "_").replace("{", "").replace("}", ""),
                    "summary": ("已实现" if implemented else "尚未实现，返回501") + " · " + task,
                    "x-implemented": implemented, "x-task": task, "x-permission": permission,
                    "security": [{"session": []}], "parameters": [], "responses": {}}
            item["description"] = "同源Origin和有效会话；写请求还需X-CSRF-Token。HTTP202仅表示已持久受理。"
            for key in ["id", "requestId"]:
                if "{" + key + "}" in path:
                    item["parameters"].append({"name": key, "in": "path", "required": True, "schema": {"type": "string", "format": "uuid"}})
            if method != "GET":
                item["parameters"].append({"name": "X-CSRF-Token", "in": "header", "required": True, "schema": {"type": "string"}})
            if method == "GET" and (response is not None and "Page[" in str(response)):
                for name, default, maximum in [("page", 1, None), ("pageSize", 20, 100)]:
                    item["parameters"].append({"name": name, "in": "query", "schema": {"type": "integer", "minimum": 1, "default": default, **({"maximum": maximum} if maximum else {})}})
            if method == "DELETE":
                if path == "/api/ai/config":
                    item["parameters"].append({"name": "scope", "in": "query", "required": False, "schema": {"type": "string", "enum": ["personal", "global"], "default": "personal"}})
                elif path == "/api/ai/permissions/audit":
                    pass
                else:
                    name = "floorplanVersion" if path.startswith(("/api/rooms", "/api/furniture/")) else "expectedVersion"
                    item["parameters"].append({"name": name, "in": "query", "required": True, "schema": {"type": "integer", "minimum": 1}})
            if method == "GET":
                filters = []
                if path in {"/api/device-types", "/api/furniture-types"}:
                    filters = [("includeArchived", "boolean", None)]
                elif path == "/api/furniture":
                    filters = [(name, "string", None) for name in ["roomId", "category", "q"]]
                elif path == "/api/devices":
                    filters = [("roomId", "string", "uuid"), ("online", "boolean", None), ("q", "string", None), ("includeArchived", "boolean", None)]
                elif path.endswith("/state-logs") or path in {"/api/decision-logs", "/api/env/readings"}:
                    filters = [("from", "string", "date-time"), ("to", "string", "date-time")]
                    filters += [("capability", "string", None)] if path.endswith("/state-logs") else [("deviceId", "string", "uuid")] if path.endswith("decision-logs") else [("roomId", "string", "uuid"), ("metric", "string", None)]
                    if path == "/api/decision-logs":
                        filters.append(("newestFirst", "boolean", None))
                elif path == "/api/scene-executions":
                    filters = [("sceneId", "string", "uuid")]
                item["parameters"] += [{"name": name, "in": "query", "schema": {"type": kind, **({"format": fmt} if fmt else {})}} for name, kind, fmt in filters]
            if request:
                schema, example = model_schema(request, components)
                item["requestBody"] = {"required": True, "content": {"application/json": {"schema": schema, "example": example}}}
            success = {"description": "受理，等待设备确认" if status == 202 else "成功"}
            if response:
                schema, example = model_schema(response, components)
                success["content"] = {"application/json": {"schema": schema, "example": example}}
            item["responses"][str(status)] = success
            for code in [400, 401, 403, 404, 409, 422, 429, 500, 501, 503]:
                item["responses"][str(code)] = {"description": "统一错误信封", "content": {"application/json": {"schema": error_schema, "example": error_for(code)}}}
            doc["paths"].setdefault(path, {})[method.lower()] = item
        doc["paths"].pop("/api/{path}", None)
        schema, example = model_schema(LoginRequest, components)
        example["password"] = "REPLACE_WITH_LOCAL_PASSWORD"
        doc["paths"]["/api/auth/login"]["post"]["requestBody"] = {"required": True, "content": {"application/json": {"schema": schema, "example": example}}}
        for path, methods in doc["paths"].items():
            for method, item in methods.items():
                if path.startswith("/api/auth") or path == "/api/health":
                    item["x-implemented"] = True
                    item["x-task"] = "T01"
                    item["x-permission"] = "anonymous" if path.endswith(("login", "health")) else "member"
                    if item["x-permission"] != "anonymous":
                        item["security"] = [{"session": []}]
                    if path in {"/api/auth/login", "/api/auth/me", "/api/health"}:
                        result_type = AuthResponse if path != "/api/health" else create_model("Ready", __base__=h.DTO, ready=(Literal[True], ...))
                        schema, example = model_schema(result_type, components)
                        item["responses"]["200"] = {"description": "成功", "content": {"application/json": {"schema": schema, "example": example}}}
                    for code in [400, 401, 403, 422, 429, 500, 503]:
                        item["responses"][str(code)] = {"description": "统一错误信封", "content": {"application/json": {"schema": error_schema, "example": error_for(code)}}}
        doc["info"].update(title="HomeAI", version="0.3.0", description="T03契约基线；x-implemented=false的业务尚未实现。")
        return doc
    app.openapi = generate


def event_schema():
    doc = EventAdapter.json_schema()
    doc["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    doc["description"] = "WS /ws/state；按资源版本去重。scene/env/settings等仅契约，业务待对应任务。"
    return doc
