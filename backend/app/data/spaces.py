"""Atomic projection persistence. Plans and validation belong to FloorplanService."""
from datetime import UTC

from sqlalchemy import select

from app.data.orm.auth import AuditLog
from app.data.orm.home import (
    CommandRow,
    DeviceRow,
    FenceRow,
    FloorplanRow,
    FurnitureRow,
    LeaseRow,
    RoomRow,
    SceneRow,
    ScheduledRow,
    VirtualDeviceRow,
)
from app.models.home import Floorplan


class SpaceRepository:
    def initialize_space(self, document, user_id, audit_id):
        if self.row(FloorplanRow, "home", lock=True):
            return False
        self.db.add(FloorplanRow(id="home", version=1,
            document=document.model_dump(mode="json", exclude={"id", "version", "updatedAt"}),
            updated_at=document.updatedAt.astimezone(UTC).replace(tzinfo=None)))
        self.db.flush()
        self.db.add(AuditLog(id=audit_id, action="floorplan.initialize", user_id=user_id,
            at=document.updatedAt.astimezone(UTC).replace(tzinfo=None)))
        return True

    def floorplan_lock(self):
        row = self.row(FloorplanRow, "home", lock=True)
        if row is None:
            return self.floorplan()
        return Floorplan(**row.document, id=row.id, version=row.version, updatedAt=row.updated_at.replace(tzinfo=UTC))

    def used_object_ids(self):
        return set(self.db.scalars(select(FurnitureRow.id)))

    def persist_space(self, document, projection, created, archived, user_id, audit_id):
        now = document.updatedAt.astimezone(UTC).replace(tzinfo=None)
        row = self.row(FloorplanRow, "home")
        row.document = document.model_dump(mode="json", exclude={"id", "version", "updatedAt"})
        row.version, row.updated_at = document.version, now
        for room in document.rooms:
            current = self.row(RoomRow, str(room.id))
            if current is None:
                current = RoomRow(id=str(room.id), floorplan_id="home")
                self.db.add(current)
            current.definition = room.model_dump(mode="json")
        self.db.flush()
        for item in projection:
            key = str(item.id)
            current = self.row(FurnitureRow, key)
            if current is None:
                current = FurnitureRow(id=key, floorplan_id="home", type_id=str(item.typeId))
                self.db.add(current)
            current.room_id = str(item.roomId) if item.roomId else None
            current.definition = item.model_dump(mode="json", exclude={"category", "roomId", "deviceId"})
            device = self.db.scalar(select(DeviceRow).where(DeviceRow.furniture_id == key).with_for_update())
            if device and not device.archived:
                # Spatial edits never change state, stateVersion or confirmation timestamps.
                device.name, device.room_id = item.name, current.room_id
        self.db.flush()
        for device in created:
            self.db.add(DeviceRow(id=str(device.id), furniture_id=str(device.furnitureId),
                device_type_id=str(device.deviceTypeId), name=device.name,
                room_id=str(device.roomId) if device.roomId else None, online=True, stale=False,
                archived=False, state=device.state, state_version=1, physical_revision=0,
                updated_at=now, last_seen_at=now, fault_kind="none"))
            self.db.flush()
            self.db.add(VirtualDeviceRow(device_id=str(device.id), state=device.state, revision=0))
        for key in archived:
            device = self.row(DeviceRow, key, lock=True)
            device.archived, device.online, device.stale = True, False, True
            device.state_version += 1
            device.updated_at = now
            lease = self.row(LeaseRow, key)
            if lease:
                self.db.delete(lease)
            for fence in self.db.scalars(select(FenceRow).where(FenceRow.device_id == key)):
                fence.value += 1
            for command in self.db.scalars(select(CommandRow).where(CommandRow.device_id == key, CommandRow.status == "pending")):
                self.finish(command.request_id, "cancelled", "DEVICE_ARCHIVED", document.updatedAt)
            for action in self.db.scalars(select(ScheduledRow).where(ScheduledRow.status == "pending")):
                if action.plan.get("deviceId") == key:
                    action.status = "cancelled"
                    action.plan = {**action.plan, "reason": "device_archived"}
            for scene in self.db.scalars(select(SceneRow)):
                if any(action.get("deviceId") == key for action in scene.definition.get("actions", [])):
                    scene.definition = {**scene.definition, "invalidDeviceIds": sorted(set(scene.definition.get("invalidDeviceIds", []) + [key]))}
        # Removed room/furniture rows are tombstones referenced by archived devices/history.
        self.db.add(AuditLog(id=audit_id, action=f"floorplan.save.v{document.version}", user_id=user_id, at=now))
        self.db.flush()
