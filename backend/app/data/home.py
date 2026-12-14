import json
from contextlib import contextmanager
from datetime import UTC
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.errors import AppError, DependencyError
from app.data.automation import AutomationRepository
from app.data.catalog import CatalogRepository
from app.data.imports import ImportRepository
from app.data.orm.auth import AuditLog
from app.data.orm.home import (
    CapabilityRow,
    CategoryRow,
    CommandEventRow,
    CommandRow,
    DecisionRow,
    DeviceRow,
    DeviceTypeRow,
    FenceRow,
    FloorplanRow,
    FurnitureRow,
    FurnitureTypeRow,
    LeaseRow,
    RoomRow,
    StateLogRow,
    VirtualDeviceRow,
)
from app.data.scenes import SceneRepository
from app.data.spaces import SpaceRepository
from app.models.home import (
    Command,
    Device,
    DeviceType,
    Floorplan,
    Furniture,
    FurnitureType,
    Lease,
    Page,
    StateLog,
)
from app.models.runtime import StoredCommand

TERMINAL = {"success", "failed", "timeout", "cancelled", "skipped"}


def naive(value):
    return value.astimezone(UTC).replace(tzinfo=None) if value else None


def utc(value):
    return value.replace(tzinfo=UTC) if value else None


def command_dto(row):
    return Command(requestId=row.request_id, deviceId=row.device_id, capability=row.capability,
                   value=row.value["value"], source=row.source, status=row.status, attempts=row.attempts,
                   version=row.version, createdAt=utc(row.created_at), sentAt=utc(row.sent_at),
                   finishedAt=utc(row.finished_at), errorCode=row.error_code)


class SqlHomeRepository(SpaceRepository, CatalogRepository, ImportRepository, AutomationRepository, SceneRepository):
    def __init__(self, db):
        self.db = db

    def row(self, cls, key, lock=False):
        return self.db.get(cls, key, with_for_update=lock)

    def device(self, device_id, lock=False):
        row = self.row(DeviceRow, device_id, lock)
        if not row:
            raise AppError(404, "NOT_FOUND", "设备不存在")
        lease = self.row(LeaseRow, row.id)
        return Device(id=row.id, furnitureId=row.furniture_id, deviceTypeId=row.device_type_id,
                      name=row.name, roomId=row.room_id, online=row.online, state=row.state,
                      stateVersion=row.state_version, lastSeenAt=utc(row.last_seen_at),
                      updatedAt=utc(row.updated_at), stale=row.stale, archived=row.archived,
                      lease=Lease(source=lease.source, expiresAt=utc(lease.expires_at)) if lease else None)

    def devices(self, include_archived=False):
        statement = select(DeviceRow.id)
        if not include_archived:
            statement = statement.where(DeviceRow.archived.is_(False))
        ids = self.db.scalars(statement.order_by(DeviceRow.id))
        return [self.device(item) for item in ids]

    def device_type(self, type_id):
        row = self.row(DeviceTypeRow, type_id)
        if not row:
            raise AppError(404, "NOT_FOUND", "设备类型不存在")
        caps = self.db.scalars(select(CapabilityRow).where(CapabilityRow.device_type_id == type_id)
                               .order_by(CapabilityRow.key))
        return DeviceType(id=row.id, code=row.code, name=row.name, iconKey=row.icon_key,
                          version=row.version, archived=row.archived, capabilities=[item.definition for item in caps])

    def device_types(self):
        return [self.device_type(key) for key in self.db.scalars(select(DeviceTypeRow.id).order_by(DeviceTypeRow.id))]

    def furniture_types(self):
        return [FurnitureType(id=row.id, version=row.version, archived=row.archived, **row.definition)
                for row in self.db.scalars(select(FurnitureTypeRow).order_by(FurnitureTypeRow.id))]

    def furniture(self):
        active_ids = {str(item.id) for item in self.floorplan().objects}
        devices = {str(device.furnitureId): device for device in self.devices()}
        types = {str(item.id): item for item in self.furniture_types()}
        return [Furniture(**row.definition, category=types[row.type_id].category, roomId=row.room_id,
                          deviceId=devices[row.id].id if row.id in devices else None)
                for row in self.db.scalars(select(FurnitureRow).order_by(FurnitureRow.id)) if row.id in active_ids]

    def floorplan(self):
        row = self.row(FloorplanRow, "home")
        if not row:
            raise AppError(404, "NOT_FOUND", "尚未初始化单灯空间，请运行显式种子命令")
        return Floorplan(**row.document, id=row.id, version=row.version, updatedAt=utc(row.updated_at))

    def command(self, request_id, lock=False):
        stmt = select(CommandRow).where(CommandRow.request_id == request_id)
        row = self.db.scalar(stmt.with_for_update() if lock else stmt)
        return StoredCommand(command_dto(row), row.user_id, row.payload_hash, row.sequence, row.fence) if row else None

    def event(self, request_id, kind, now):
        self.db.add(CommandEventRow(id=str(uuid4()), request_id=request_id, kind=kind, at=naive(now)))

    def add_command(self, device, request, user_id, payload_hash, now, expires_at, source="manual"):
        device_id, request_id = str(device.id), str(request.requestId)
        fence = self.row(FenceRow, (device_id, request.capability))
        if not fence:
            fence = FenceRow(device_id=device_id, capability=request.capability, value=0)
            self.db.add(fence)
        fence.value += 1
        row = CommandRow(request_id=request_id, device_id=device_id, user_id=user_id, payload_hash=payload_hash,
                         capability=request.capability, value={"value": request.value}, source=source, status="pending",
                         attempts=0, version=1, fence=fence.value, created_at=naive(now))
        self.db.add(row)
        lease = self.db.get(LeaseRow, device_id, with_for_update=True, populate_existing=True)
        if not lease:
            lease = LeaseRow(device_id=device_id, source="manual", owner_id=request_id, expires_at=naive(expires_at))
            self.db.add(lease)
        else:
            lease.source, lease.owner_id, lease.expires_at = "manual", request_id, naive(expires_at)
        current = self.row(DeviceRow, device_id)
        current.state_version += 1
        current.updated_at = naive(now)
        self.db.add(DecisionRow(id=str(uuid4()), request_id=request_id, explanation=f"{source}: permission/capability/online validated"))
        self.db.flush()
        self.event(request_id, "accepted", now)
        return command_dto(row)

    def unfinished(self):
        rows = self.db.scalars(select(CommandRow).where(CommandRow.status.in_(["pending", "sent"]))
                               .order_by(CommandRow.sequence))
        return [StoredCommand(command_dto(row), row.user_id, row.payload_hash, row.sequence, row.fence) for row in rows]

    def active_commands(self, user_id, page, page_size):
        clauses = [CommandRow.user_id == user_id, CommandRow.status.in_(["pending", "sent"])]
        total = self.db.scalar(select(func.count()).select_from(CommandRow).where(*clauses))
        rows = self.db.scalars(select(CommandRow).where(*clauses).order_by(CommandRow.sequence)
                               .offset((page - 1) * page_size).limit(page_size))
        return Page[Command](items=[command_dto(row) for row in rows], total=total, page=page, pageSize=page_size)

    def start_attempt(self, request_id, now):
        row = self.db.scalar(select(CommandRow).where(CommandRow.request_id == request_id).with_for_update())
        if row.status in TERMINAL:
            return command_dto(row)
        row.attempts += 1
        row.status, row.sent_at = "sent", naive(now)
        row.version += 1
        self.event(request_id, "attempt", now)
        self.db.flush()
        return command_dto(row)

    def current_fence(self, device_id, capability):
        row = self.row(FenceRow, (device_id, capability))
        return row.value if row else 0

    def finish(self, request_id, status, code, now):
        row = self.db.scalar(select(CommandRow).where(CommandRow.request_id == request_id).with_for_update())
        if row.status not in TERMINAL:
            row.status, row.error_code, row.finished_at = status, code, naive(now)
            row.version += 1
            self.event(request_id, status, now)
            self.db.flush()
        return command_dto(row)

    def event_once(self, request_id, kind, now):
        exists = self.db.scalar(select(CommandEventRow.id).where(
            CommandEventRow.request_id == request_id, CommandEventRow.kind == kind))
        if not exists:
            self.event(request_id, kind, now)

    def fault(self, device_id, now):
        row = self.row(DeviceRow, device_id)
        if row and row.fault_until and row.fault_until > naive(now):
            return row.fault_kind
        return "none"

    def fault_info(self, device_id):
        row = self.row(DeviceRow, device_id)
        return (row.fault_kind, utc(row.fault_until)) if row else ("none", None)

    def audit_fault(self, device_id, kind, user_id, request_id, now):
        self.db.add(AuditLog(id=str(uuid4()), action="simulator." + kind, user_id=user_id, at=naive(now)))
        self.db.add(DecisionRow(id=str(uuid4()), request_id=request_id,
                    explanation=json.dumps({"action": "simulator.fault", "deviceId": device_id,
                                            "kind": kind, "userId": user_id}, sort_keys=True)))

    def set_fault(self, device_id, kind, until, now, online):
        self.device(device_id, lock=True)
        row = self.row(DeviceRow, device_id)
        if row.archived:
            return self.device(device_id)
        row.fault_kind, row.fault_until = kind, naive(until)
        if row.online != online or row.stale != (not online):
            row.state_version += 1
            row.updated_at = naive(now)
        row.online, row.stale = online, not online
        if online:
            row.last_seen_at = naive(now)
        self.db.flush()
        return self.device(device_id)

    def align(self, device_id, state, revision, now):
        self.device(device_id, lock=True)
        row = self.row(DeviceRow, device_id)
        if row.archived:
            return self.device(device_id)
        # A delayed old receipt must not overwrite a newer physical revision.
        if revision >= row.physical_revision:
            changed = row.state != state or not row.online or row.stale
            old = row.state
            row.state, row.physical_revision = dict(state), revision
            row.online, row.stale, row.last_seen_at = True, False, naive(now)
            if changed:
                row.state_version += 1
                row.updated_at = naive(now)
                for key, value in state.items():
                    if old.get(key) != value:
                        self.db.add(StateLogRow(id=str(uuid4()), device_id=device_id, at=naive(now),
                                                capability=key, value={"value": value}, state_version=row.state_version))
        self.db.flush()
        return self.device(device_id)

    def expire_leases(self, now):
        ids = list(self.db.scalars(select(LeaseRow.device_id).where(LeaseRow.expires_at <= naive(now))))
        changed = []
        for key in sorted(ids):
            # The candidate SELECT established a REPEATABLE READ snapshot. A newer
            # takeover may have committed before we acquired this device lock.
            row = self.row(DeviceRow, key, lock=True)
            lease = self.db.get(LeaseRow, key, with_for_update=True, populate_existing=True)
            if lease and lease.expires_at <= naive(now):
                self.db.delete(lease)
                row.state_version += 1
                row.updated_at = naive(now)
                self.db.flush()
                changed.append(self.device(key))
        return changed

    def state_logs(self, device_id, capability, start, end, page, page_size):
        self.device(device_id)
        clauses = [StateLogRow.device_id == device_id]
        if capability:
            clauses.append(StateLogRow.capability == capability)
        if start:
            clauses.append(StateLogRow.at >= naive(start))
        if end:
            clauses.append(StateLogRow.at <= naive(end))
        total = self.db.scalar(select(func.count()).select_from(StateLogRow).where(*clauses))
        rows = self.db.scalars(select(StateLogRow).where(*clauses).order_by(StateLogRow.at, StateLogRow.id)
                               .offset((page - 1) * page_size).limit(page_size))
        return Page[StateLog](items=[StateLog(id=r.id, at=utc(r.at), capability=r.capability,
                  value=r.value["value"], stateVersion=r.state_version) for r in rows], total=total, page=page, pageSize=page_size)

    def seed(self, document, device_type, furniture_type, furniture, device):
        if self.row(FloorplanRow, "home", lock=True):
            return False
        if not self.row(CategoryRow, furniture_type.category):
            self.db.add(CategoryRow(code=furniture_type.category, name="照明"))
        self.db.flush()
        if not self.row(DeviceTypeRow, str(device_type.id)):
            self.db.add(DeviceTypeRow(id=str(device_type.id), code=device_type.code, name=device_type.name,
                                 icon_key=device_type.iconKey, version=1, archived=False))
        self.db.flush()
        self.db.add_all([CapabilityRow(device_type_id=str(device_type.id), key=cap.key,
                                      definition=cap.model_dump(mode="json", exclude_none=True)) for cap in device_type.capabilities
                         if not self.row(CapabilityRow, (str(device_type.id), cap.key))])
        definition = furniture_type.model_dump(mode="json", exclude={"id", "version", "archived"})
        if not self.row(FurnitureTypeRow, str(furniture_type.id)):
            self.db.add(FurnitureTypeRow(id=str(furniture_type.id), code=furniture_type.code,
                                    category=furniture_type.category, device_type_id=str(device_type.id),
                                    definition=definition, version=1, archived=False))
        self.db.add(FloorplanRow(id="home", version=1, document=document.model_dump(mode="json", exclude={"id", "version", "updatedAt"}),
                                updated_at=naive(document.updatedAt)))
        self.db.flush()
        room = document.rooms[0]
        self.db.add(RoomRow(id=str(room.id), floorplan_id="home", definition=room.model_dump(mode="json")))
        self.db.flush()
        obj = document.objects[0]
        self.db.add(FurnitureRow(id=str(obj.id), floorplan_id="home", type_id=str(obj.typeId),
                                room_id=str(room.id), definition=obj.model_dump(mode="json")))
        self.db.flush()
        self.db.add(DeviceRow(id=str(device.id), furniture_id=str(obj.id), device_type_id=str(device_type.id),
                               name=obj.name, room_id=str(room.id), online=True, stale=False, archived=False,
                               state=device.state, state_version=1, physical_revision=0,
                               updated_at=naive(device.updatedAt), last_seen_at=naive(device.lastSeenAt), fault_kind="none"))
        self.db.flush()
        self.db.add(VirtualDeviceRow(device_id=str(device.id), state=device.state, revision=0))
        return True


def home_uow(engine):
    @contextmanager
    def transaction():
        try:
            with Session(engine) as db, db.begin():
                yield SqlHomeRepository(db)
        except IntegrityError:
            raise AppError(409, "RESOURCE_IN_USE", "唯一约束冲突，请读取最新结果") from None
        except SQLAlchemyError:
            raise DependencyError("数据库事务失败") from None
    return transaction
