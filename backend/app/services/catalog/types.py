from uuid import uuid4

from app.core.errors import AppError
from app.models.home import DeviceType, FurnitureType
from app.services.catalog.geometry import invalid

IMAGES = {f"/assets/{name}.svg" for name in ("generic", "sofa", "bed", "light", "ac", "curtain", "temperature", "humidity", "illuminance", "presence")}


def structure(capabilities):
    return {cap.key: cap.model_dump(mode="json", exclude={"label"}, exclude_none=True) for cap in capabilities}


class TypeService:
    def __init__(self, uow, bus=None):
        self.uow, self.bus = uow, bus

    def category(self, value, user_id):
        with self.uow() as repo:
            repo.floorplan_lock()
            repo.add_category(value, user_id)
        return value

    def write(self, resource, body, user_id, key=None, expected=None, archive=False):
        with self.uow() as repo:
            repo.floorplan_lock()  # Same lock as spatial saves: type references cannot race.
            result = self.apply(repo, resource, body, user_id, key, expected, archive)
        if self.bus:
            self.bus.publish("catalog.updated", {"resource": resource, "id": str(result.id), "version": result.version})
        return result

    def apply(self, repo, resource, body, user_id, key=None, expected=None, archive=False):
        values = repo.device_types() if resource == "device-types" else repo.furniture_types()
        old = next((item for item in values if str(item.id) == key), None) if key else None
        if key and old is None:
            raise AppError(404, "NOT_FOUND", "类型不存在")
        if old and old.version != expected:
            raise AppError(409, "VERSION_CONFLICT", "类型已有新版本", {"currentVersion": old.version})
        if archive:
            result = old.model_copy(update={"archived": True, "version": old.version + 1})
        else:
            if old and old.code != body.code:
                invalid("code", "类型编码创建后不可修改")
            if resource == "furniture-types":
                if body.category not in {item.code for item in repo.categories()}:
                    invalid("category", "类别尚未注册")
                if body.imagePath not in IMAGES:
                    invalid("imagePath", "请选择项目内的本地示意图")
                if len({cap.key for cap in body.attributeDefinitions}) != len(body.attributeDefinitions):
                    invalid("attributeDefinitions", "静态属性键重复")
                if body.deviceTypeId:
                    linked = next((item for item in repo.device_types() if item.id == body.deviceTypeId), None)
                    if not linked or (linked.archived and (old is None or old.deviceTypeId != linked.id)):
                        invalid("deviceTypeId", "关联设备类型不存在或已归档")
            if old and repo.type_references(resource, key):
                compatible = structure(old.capabilities) == structure(body.capabilities) if resource == "device-types" else (
                    old.deviceTypeId == body.deviceTypeId and structure(old.attributeDefinitions) == structure(body.attributeDefinitions))
                if not compatible:
                    raise AppError(409, "RESOURCE_IN_USE", "已有引用，能力或关联结构不可更改；请注册新类型", {"references": repo.type_references(resource, key)})
            model = DeviceType if resource == "device-types" else FurnitureType
            fields = body.model_dump(exclude={"expectedVersion"})
            result = model(**fields, id=old.id if old else uuid4(), version=old.version + 1 if old else 1,
                           archived=old.archived if old else False)
        repo.persist_type(resource, result, user_id)
        return result
