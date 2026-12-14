import hashlib
import json
import secrets
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from pydantic import ValidationError

from app.core.errors import AppError
from app.models.home import CategoryInput, DeviceType, FurnitureType, FurnitureTypeInput, SpaceInput
from app.models.planned import Export, ImportPreview, ImportResult
from app.models.runtime import StoredImport
from app.services.catalog.geometry import invalid
from app.services.catalog.types import IMAGES, structure

LIMIT = 5 * 1024 * 1024


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def canonical(payload):
    return json.dumps(payload.model_dump(mode="json"), ensure_ascii=False, sort_keys=True, separators=(",", ":"))


class ImportService:
    def __init__(self, uow, floorplan, bus=None, clock=None):
        self.uow, self.floorplan, self.bus = uow, floorplan, bus
        self.clock = clock or (lambda: datetime.now(UTC))

    def export(self):
        with self.uow() as repo:
            document = repo.floorplan_lock()
            templates = {item.id: item for item in repo.furniture_types()}
            types = {item.id: item for item in repo.device_types()}
            used = {obj.typeId for obj in document.objects}
            used_devices = {templates[key].deviceTypeId for key in used if templates[key].deviceTypeId}
            objects = [{**obj.model_dump(mode="json", exclude={"typeId"}), "typeCode": templates[obj.typeId].code} for obj in document.objects]
            furniture_types = [{**templates[key].model_dump(mode="json", exclude={"id", "version", "archived", "deviceTypeId"}),
                "deviceTypeCode": types[templates[key].deviceTypeId].code if templates[key].deviceTypeId else None} for key in sorted(used, key=str)]
            result = Export(schemaVersion=1, exportedAt=self.clock(), document={
                **document.model_dump(mode="json", exclude={"id", "version", "updatedAt", "objects", "schemaVersion"}),
                "objects": objects, "furnitureTypes": furniture_types,
                "deviceTypes": [types[key].model_dump(mode="json", exclude={"id", "version", "archived"}) for key in sorted(used_devices, key=str)]})
            # schemaVersion belongs to the envelope, not PortableSpace.
            return result

    def prepare(self, repo, expected, payload, user_id):
        repo.document("simulator", lock=True)
        before = repo.floorplan_lock()
        if before.version != expected:
            raise AppError(409, "VERSION_CONFLICT", "空间已有新版本，请重新预览", {"currentVersion": before.version})
        source = payload.document
        if (before.widthCm, before.heightCm) != (source.widthCm, source.heightCm):
            invalid("document.widthCm/heightCm", "追加导入必须与当前空间尺寸一致")
        device_types = {item.code: item for item in repo.device_types()}
        templates = {item.code: item for item in repo.furniture_types()}
        created_devices, created_templates, categories, warnings = [], [], [], []
        seen = set()
        for i, value in enumerate(source.deviceTypes):
            if value.code in seen:
                invalid(f"document.deviceTypes[{i}].code", "设备类型编码重复")
            seen.add(value.code)
            existing = device_types.get(value.code)
            if existing:
                if existing.archived or structure(existing.capabilities) != structure(value.capabilities):
                    invalid(f"document.deviceTypes[{i}]", "同编码设备类型不相容或已归档")
            else:
                existing = DeviceType(**value.model_dump(), id=uuid4(), version=1, archived=False)
                created_devices.append(existing)
                device_types[value.code] = existing
        existing_categories = {item.code for item in repo.categories()}
        seen = set()
        for i, value in enumerate(source.furnitureTypes):
            path = f"document.furnitureTypes[{i}]"
            if value.code in seen:
                invalid(path + ".code", "家具模板编码重复")
            seen.add(value.code)
            linked = device_types.get(value.deviceTypeCode) if value.deviceTypeCode else None
            if value.deviceTypeCode and (linked is None or linked.archived):
                invalid(path + ".deviceTypeCode", "缺少有效设备类型依赖")
            if value.imagePath not in IMAGES:
                invalid(path + ".imagePath", "示意图必须为项目内的已登记本地资源")
            fields = value.model_dump(exclude={"deviceTypeCode"})
            candidate = FurnitureTypeInput(**fields, deviceTypeId=linked.id if linked else None)
            if len({cap.key for cap in value.attributeDefinitions}) != len(value.attributeDefinitions):
                invalid(path + ".attributeDefinitions", "静态属性键重复")
            existing = templates.get(value.code)
            if existing:
                metadata = {"id", "version", "archived", "name", "iconKey", "imagePath"}
                if existing.archived or existing.model_dump(exclude=metadata) != candidate.model_dump(exclude=metadata):
                    invalid(path, "同编码家具模板不相容或已归档")
            else:
                existing = FurnitureType(**candidate.model_dump(), id=uuid4(), version=1, archived=False)
                created_templates.append(existing)
                templates[value.code] = existing
            if value.category not in existing_categories:
                categories.append(CategoryInput(code=value.category, name=value.category))
                existing_categories.add(value.category)
                warnings.append(f"新类别{value.category}以编码作为显示名称")
        objects = []
        for i, obj in enumerate(source.objects):
            template = templates.get(obj.typeCode)
            if template is None:
                invalid(f"document.objects[{i}].typeCode", "缺少家具模板依赖")
            objects.append({**obj.model_dump(exclude={"typeCode"}), "typeId": template.id})
        document = SpaceInput(schemaVersion=1, widthCm=before.widthCm, heightCm=before.heightCm,
            rooms=[*before.rooms, *source.rooms], walls=[*before.walls, *source.walls], objects=[*before.objects, *objects])
        # Full spatial validation without writing any business row.
        self.floorplan.apply(repo, expected, document, user_id, persist=False,
                             extra_templates=created_templates, extra_device_types=created_devices)
        counts = {"rooms": len(source.rooms), "walls": len(source.walls), "objects": len(source.objects),
                  "furnitureTypes": len(created_templates), "deviceTypes": len(created_devices), "categories": len(categories)}
        return document, created_devices, created_templates, categories, warnings, counts

    def preview(self, expected, payload, user_id):
        encoded = canonical(payload)
        if len(encoded.encode("utf-8")) > LIMIT:
            invalid("payload", "JSON文件不能超过5MiB")
        with self.uow() as repo:
            try:
                *_, warnings, counts = self.prepare(repo, expected, payload, user_id)
            except ValidationError as exc:
                return ImportPreview(valid=False, errors=[{"path": ".".join(map(str, e["loc"])), "message": "字段格式或数量无效"} for e in exc.errors()], warnings=[], preview={}, importToken=None, expiresAt=None)
            except AppError as exc:
                if exc.status != 422:
                    raise
                return ImportPreview(valid=False, errors=exc.details["fields"], warnings=[], preview={}, importToken=None, expiresAt=None)
            token = secrets.token_urlsafe(32)
            expires = self.clock() + timedelta(minutes=5)
            repo.add_import_token(StoredImport(digest(token), user_id, digest(encoded), expected,
                payload.model_dump(mode="json"), expires, None, None))
        return ImportPreview(valid=True, errors=[], warnings=warnings, preview=counts, importToken=token, expiresAt=expires)

    def commit(self, request_id, token, user_id):
        token_hash = digest(token)
        with self.uow() as repo:
            repo.floorplan_lock()
            replay = repo.import_request(request_id)
            if replay:
                if replay.user_id != user_id or replay.token_hash != token_hash:
                    raise AppError(409, "IDEMPOTENCY_CONFLICT", "该请求号已用于其他导入")
                return ImportResult(**replay.result)
            stored = repo.import_token(token_hash)
            if stored is None or stored.user_id != user_id:
                raise AppError(404, "NOT_FOUND", "导入预览不存在")
            if stored.request_id or stored.expires_at <= self.clock():
                raise AppError(409, "VERSION_CONFLICT", "导入预览已消费或过期，请重新校验")
            payload = Export.model_validate(stored.payload)
            if digest(canonical(payload)) != stored.payload_hash:
                raise AppError(409, "IDEMPOTENCY_CONFLICT", "导入快照校验失败")
            document, types, templates, categories, _, counts = self.prepare(repo, stored.floorplan_version, payload, user_id)
            for category in categories:
                repo.add_category(category, user_id)
            for value in types:
                repo.persist_type("device-types", value, user_id)
            for value in templates:
                repo.persist_type("furniture-types", value, user_id)
            saved = self.floorplan.apply(repo, stored.floorplan_version, document, user_id)
            result = ImportResult(floorplanVersion=saved.document.version, createdCounts=counts)
            repo.consume_import(token_hash, request_id, result.model_dump(mode="json"))
        self.floorplan.publish(saved)
        return result
