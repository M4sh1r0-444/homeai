import json

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError

from app.core.errors import AppError
from app.models.planned import Export, ImportCommit, ImportPreview, ImportResult, ImportValidate
from app.services.catalog.imports import LIMIT


def install_imports(app, runtime):
    def current():
        if runtime is None:
            raise AppError(501, "NOT_IMPLEMENTED", "当前切片只提供认证")
        return runtime

    @app.get("/api/furniture/export", response_model=Export)
    def export():
        return current().imports.export()

    @app.post("/api/furniture/import/validate", response_model=ImportPreview)
    async def validate(request: Request):
        chunks, size = [], 0
        async for part in request.stream():
            size += len(part)
            if size > LIMIT + 65536:
                raise AppError(422, "VALIDATION_ERROR", "JSON文件不能超过5MiB", {"fields": [{"path": "payload", "message": "超过5MiB限制"}]})
            chunks.append(part)
        try:
            value = json.loads(b"".join(chunks))
        except (ValueError, UnicodeDecodeError):
            raise AppError(400, "BAD_REQUEST", "JSON无法解析") from None
        if isinstance(value, dict) and isinstance(value.get("payload"), dict) and value["payload"].get("schemaVersion") != 1:
            raise AppError(422, "UNSUPPORTED_SCHEMA", "不支持该schemaVersion", {"fields": [{"path": "payload.schemaVersion", "message": "仅支持1"}]})
        try:
            body = ImportValidate.model_validate(value)
        except ValidationError as exc:
            raise RequestValidationError(exc.errors()) from None
        return current().imports.preview(body.floorplanVersion, body.payload, request.state.identity.user.id)

    @app.post("/api/furniture/import/commit", response_model=ImportResult)
    def commit(body: ImportCommit, request: Request):
        return current().imports.commit(str(body.requestId), body.importToken, request.state.identity.user.id)
