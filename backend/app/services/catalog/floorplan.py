"""The only spatial write boundary, including convenient CRUD and import."""
from datetime import UTC, datetime
from uuid import uuid4

from app.core.errors import AppError
from app.data.ports.home import HomeUnitOfWork
from app.models.home import Device, DeviceType, Floorplan, Furniture, FurnitureType
from app.models.planned import FloorplanResult
from app.services.catalog.geometry import invalid, room_for, validate_geometry

LIGHT_ID = "88888888-8888-4888-8888-888888888888"


class FloorplanService:
    def __init__(self, uow: HomeUnitOfWork, bus=None):
        self.uow, self.bus = uow, bus

    def initialize(self, document, user_id):
        if document.rooms or document.walls or document.objects:
            invalid("document", "初始化只接受空白空间，已有数据请通过校验导入")
        result = Floorplan(**document.model_dump(), id="home", version=1, updatedAt=datetime.now(UTC))
        with self.uow() as repo:
            if not repo.initialize_space(result, user_id, str(uuid4())):
                raise AppError(409, "VERSION_CONFLICT", "空间已存在，请读取服务器版本")
        if self.bus:
            self.bus.publish("floorplan.updated", {"id": "home", "version": 1})
        return result

    def apply(self, repo, expected, document, user_id, *, persist=True, extra_templates=(), extra_device_types=()):
        repo.document("simulator", lock=True)
        before = repo.floorplan_lock()
        if before.version != expected:
            raise AppError(409, "VERSION_CONFLICT", "空间已被修改，请重新加载或导出草稿", {"currentVersion": before.version})
        validate_geometry(document)
        templates = {item.id: item for item in [*repo.furniture_types(), *extra_templates]}
        device_types = {item.id: item for item in [*repo.device_types(), *extra_device_types]}
        old = {item.id: item for item in before.objects}
        used = repo.used_object_ids()
        devices = {item.furnitureId: item for item in repo.devices()}
        projection, created = [], []
        now = datetime.now(UTC)
        for i, obj in enumerate(document.objects):
            template = templates.get(obj.typeId)
            path = f"objects[{i}]"
            if template is None or (template.archived and obj.id not in old):
                invalid(path + ".typeId", "模板不存在或已归档")
            if obj.id in old and obj.typeId != old[obj.id].typeId:
                invalid(path + ".typeId", "现有实例不可更换类型，请删除后以新ID创建")
            if obj.id not in old and str(obj.id) in used:
                invalid(path + ".id", "已删除的ID不可复用，请以新ID恢复实例")
            definitions = {cap.key: cap for cap in template.attributeDefinitions}
            if set(obj.attributes) - definitions.keys():
                invalid(path + ".attributes", "存在未定义的静态属性")
            attributes = {cap.key: cap.defaultValue for cap in template.attributeDefinitions}
            attributes.update(obj.attributes)
            for key, value in attributes.items():
                try:
                    definitions[key].check(value)
                except ValueError:
                    invalid(path + ".attributes." + key, "静态属性的类型、范围或步长无效")
            obj = obj.model_copy(update={"attributes": attributes})
            room_id = room_for(obj, document)
            device = devices.get(obj.id)
            if device is None and template.deviceTypeId:
                device_type = device_types.get(template.deviceTypeId)
                if device_type is None or device_type.archived:
                    invalid(path + ".typeId", "关联设备类型不可用于新实例")
                device = Device(id=uuid4(), furnitureId=obj.id, deviceTypeId=device_type.id, name=obj.name,
                    roomId=room_id, online=True, state={cap.key: cap.defaultValue for cap in device_type.capabilities},
                    stateVersion=1, lastSeenAt=now, updatedAt=now, stale=False, archived=False, lease=None)
                created.append(device)
            projection.append(Furniture(**obj.model_dump(), category=template.category, roomId=room_id,
                                        deviceId=device.id if device else None))
        ids = {item.id for item in document.objects}
        archived = [str(device.id) for key, device in devices.items() if key not in ids]
        saved = Floorplan(**document.model_dump(exclude={"objects"}), objects=[
            item.model_dump(exclude={"category", "roomId", "deviceId"}) for item in projection],
            id="home", version=expected + 1, updatedAt=now)
        if persist:
            repo.persist_space(saved, projection, created, archived, user_id, str(uuid4()))
            changed = {str(d.id) for d in devices.values()
                       if str(d.id) in archived or any(item.deviceId == d.id and item.roomId != d.roomId for item in projection)}
            for b in (repo.document("bindings") or {}).get("rooms", []):
                refs = [*b["lights"], *[r for r in b["sensors"].values() if r],
                        *[b[k] for k in ("hvac", "curtain") if b[k]]]
                if b["roomId"] not in {str(r.id) for r in document.rooms} or any(r["deviceId"] in changed for r in refs):
                    repo.put_document("binding-invalid:" + b["roomId"], {"invalid": True, "reason": "spatial_changed"})
                    repo.put_document("e1-runtime:" + b["roomId"], {"absenceSince": None, "dryDemand": False})
                    targets = b["lights"] + [b[k] for k in ("hvac", "curtain") if b[k]]
                    invalidated = []
                    for ref in targets:
                        key = ref["deviceId"]
                        lease = repo.lease_info(key)
                        if lease and lease["source"] == "manual":
                            continue
                        if lease:
                            repo.write_lease(key, None, None, None)
                        invalidated.append(key)
                    repo.invalidate_automation(invalidated, "spatial_changed")
        return FloorplanResult(document=saved, furniture=projection, devicesCreated=[d.id for d in created], devicesArchived=archived)

    def publish(self, result):
        if self.bus:
            self.bus.publish("floorplan.updated", {"id": "home", "version": result.document.version})

    def save(self, expected, document, user_id):
        with self.uow() as repo:
            result = self.apply(repo, expected, document, user_id)
        self.publish(result)
        return result

    def change(self, expected, group, item, item_id, operation, user_id):
        with self.uow() as repo:
            repo.document("simulator", lock=True)
            before = repo.floorplan_lock()
            values = list(getattr(before, group))
            found = next((obj for obj in values if str(obj.id) == item_id), None)
            if operation != "create" and found is None:
                raise AppError(404, "NOT_FOUND", "空间对象不存在")
            if operation == "create" and found:
                invalid(group + ".id", "空间ID重复")
            if item and str(item.id) != item_id:
                invalid(group + ".id", "路径与正文ID不一致")
            values = [obj for obj in values if str(obj.id) != item_id]
            if item:
                values.append(item)
            from app.models.home import SpaceInput
            document = SpaceInput(**{**before.model_dump(exclude={"id", "version", "updatedAt"}), group: values})
            result = self.apply(repo, expected, document, user_id)
        self.publish(result)
        return result

    def seed_single_light(self):
        now = datetime.now(UTC)
        room_id = "33333333-3333-4333-8333-333333333333"
        type_id = "22222222-2222-4222-8222-222222222222"
        template_id = "66666666-6666-4666-8666-666666666666"
        object_id = "55555555-5555-4555-8555-555555555555"
        capabilities = [
            {"key": "power", "label": "开关", "dataType": "boolean", "writable": True, "defaultValue": False},
            {"key": "brightness", "label": "亮度", "dataType": "number", "writable": True, "defaultValue": 100,
             "min": 0, "max": 100, "step": 1, "unit": "%"},
            {"key": "color_temp", "label": "色温", "dataType": "number", "writable": True, "defaultValue": 4000,
             "min": 2700, "max": 6500, "step": 100, "unit": "K"},
        ]
        device_type = DeviceType(id=type_id, code="light", name="灯", iconKey="light", version=1,
                                 archived=False, capabilities=capabilities)
        template = FurnitureType(id=template_id, code="ceiling_light", name="吸顶灯", category="lighting",
            defaultWidthCm=30, defaultDepthCm=30, defaultHeightCm=10, iconKey="light", imagePath="/assets/light.svg",
            attributeDefinitions=[], deviceTypeId=type_id, version=1, archived=False)
        obj = {"id": object_id, "typeId": template_id, "name": "客厅灯", "xCm": 300, "yCm": 250,
               "widthCm": 30, "depthCm": 30, "heightCm": 10, "rotationDeg": 0, "attributes": {}}
        document = Floorplan(id="home", schemaVersion=1, version=1, updatedAt=now, widthCm=600, heightCm=500,
            rooms=[{"id": room_id, "name": "客厅", "xCm": 300, "yCm": 250, "widthCm": 600, "depthCm": 500}],
            walls=[], objects=[obj])
        furniture = Furniture(**obj, category="lighting", roomId=room_id, deviceId=LIGHT_ID)
        device = Device(id=LIGHT_ID, furnitureId=object_id, deviceTypeId=type_id, name="客厅灯", roomId=room_id,
            online=True, state={cap.key: cap.defaultValue for cap in device_type.capabilities}, stateVersion=1,
            lastSeenAt=now, updatedAt=now, stale=False, archived=False, lease=None)
        with self.uow() as repo:
            return repo.seed(document, device_type, template, furniture, device)
