"""Persistence representations, deliberately separate from domain DTOs."""
from datetime import datetime

from sqlalchemy import JSON, BigInteger, Boolean, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.mysql import DATETIME
from sqlalchemy.orm import Mapped, mapped_column

from app.data.orm.auth import Base


class CategoryRow(Base):
    __tablename__ = "categories"
    code: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(100))


class DeviceTypeRow(Base):
    __tablename__ = "device_types"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    code: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    icon_key: Mapped[str] = mapped_column(String(100))
    version: Mapped[int] = mapped_column(Integer)
    archived: Mapped[bool] = mapped_column(Boolean)


class CapabilityRow(Base):
    __tablename__ = "capabilities"
    device_type_id: Mapped[str] = mapped_column(ForeignKey("device_types.id"), primary_key=True)
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    definition: Mapped[dict] = mapped_column(JSON)


class FurnitureTypeRow(Base):
    __tablename__ = "furniture_types"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    code: Mapped[str] = mapped_column(String(64), unique=True)
    category: Mapped[str] = mapped_column(ForeignKey("categories.code"))
    device_type_id: Mapped[str | None] = mapped_column(ForeignKey("device_types.id"), nullable=True)
    definition: Mapped[dict] = mapped_column(JSON)
    version: Mapped[int] = mapped_column(Integer)
    archived: Mapped[bool] = mapped_column(Boolean)


class FloorplanRow(Base):
    __tablename__ = "floorplan_documents"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    version: Mapped[int] = mapped_column(Integer)
    document: Mapped[dict] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(DATETIME(fsp=6))


class RoomRow(Base):
    __tablename__ = "rooms"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    floorplan_id: Mapped[str] = mapped_column(ForeignKey("floorplan_documents.id"))
    definition: Mapped[dict] = mapped_column(JSON)


class FurnitureRow(Base):
    __tablename__ = "furniture"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    floorplan_id: Mapped[str] = mapped_column(ForeignKey("floorplan_documents.id"))
    type_id: Mapped[str] = mapped_column(ForeignKey("furniture_types.id"))
    room_id: Mapped[str | None] = mapped_column(ForeignKey("rooms.id"), nullable=True)
    definition: Mapped[dict] = mapped_column(JSON)


class DeviceRow(Base):
    __tablename__ = "devices"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    furniture_id: Mapped[str] = mapped_column(ForeignKey("furniture.id"), unique=True)
    device_type_id: Mapped[str] = mapped_column(ForeignKey("device_types.id"))
    name: Mapped[str] = mapped_column(String(100))
    room_id: Mapped[str | None] = mapped_column(ForeignKey("rooms.id"), nullable=True)
    online: Mapped[bool] = mapped_column(Boolean)
    state: Mapped[dict] = mapped_column(JSON)
    state_version: Mapped[int] = mapped_column(BigInteger)
    physical_revision: Mapped[int] = mapped_column(BigInteger, default=0)
    last_seen_at: Mapped[datetime | None] = mapped_column(DATETIME(fsp=6), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DATETIME(fsp=6))
    stale: Mapped[bool] = mapped_column(Boolean)
    archived: Mapped[bool] = mapped_column(Boolean)
    fault_kind: Mapped[str] = mapped_column(String(16), default="none")
    fault_until: Mapped[datetime | None] = mapped_column(DATETIME(fsp=6), nullable=True)


class LeaseRow(Base):
    __tablename__ = "device_leases"
    device_id: Mapped[str] = mapped_column(ForeignKey("devices.id"), primary_key=True)
    source: Mapped[str] = mapped_column(String(16))
    owner_id: Mapped[str] = mapped_column(String(36))
    expires_at: Mapped[datetime] = mapped_column(DATETIME(fsp=6))


class FenceRow(Base):
    __tablename__ = "device_fences"
    device_id: Mapped[str] = mapped_column(ForeignKey("devices.id"), primary_key=True)
    capability: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[int] = mapped_column(BigInteger)


class CommandRow(Base):
    __tablename__ = "command_logs"
    __table_args__ = (Index("ix_command_device_at", "device_id", "created_at", "sequence"),)
    sequence: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    request_id: Mapped[str] = mapped_column(String(36), unique=True)
    device_id: Mapped[str] = mapped_column(ForeignKey("devices.id"))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    payload_hash: Mapped[str] = mapped_column(String(64))
    capability: Mapped[str] = mapped_column(String(64))
    value: Mapped[dict] = mapped_column(JSON)
    source: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16))
    attempts: Mapped[int] = mapped_column(Integer)
    version: Mapped[int] = mapped_column(BigInteger)
    fence: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(DATETIME(fsp=6))
    sent_at: Mapped[datetime | None] = mapped_column(DATETIME(fsp=6), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DATETIME(fsp=6), nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)


class CommandEventRow(Base):
    __tablename__ = "command_events"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    request_id: Mapped[str] = mapped_column(ForeignKey("command_logs.request_id"), index=True)
    kind: Mapped[str] = mapped_column(String(32))
    at: Mapped[datetime] = mapped_column(DATETIME(fsp=6))


class StateLogRow(Base):
    __tablename__ = "device_state_logs"
    __table_args__ = (Index("ix_state_device_at", "device_id", "at", "id"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    device_id: Mapped[str] = mapped_column(ForeignKey("devices.id"))
    at: Mapped[datetime] = mapped_column(DATETIME(fsp=6))
    capability: Mapped[str] = mapped_column(String(64))
    value: Mapped[dict] = mapped_column(JSON)
    state_version: Mapped[int] = mapped_column(BigInteger)


class VirtualDeviceRow(Base):
    __tablename__ = "virtual_device_states"
    device_id: Mapped[str] = mapped_column(ForeignKey("devices.id"), primary_key=True)
    state: Mapped[dict] = mapped_column(JSON)
    revision: Mapped[int] = mapped_column(BigInteger)


class ReceiptRow(Base):
    __tablename__ = "gateway_receipts"
    request_id: Mapped[str] = mapped_column(ForeignKey("command_logs.request_id"), primary_key=True)
    device_id: Mapped[str] = mapped_column(ForeignKey("devices.id"))
    result: Mapped[dict] = mapped_column(JSON)


class SceneRow(Base):
    __tablename__ = "scenes"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    version: Mapped[int] = mapped_column(Integer)
    definition: Mapped[dict] = mapped_column(JSON)


class ExecutionRow(Base):
    __tablename__ = "scene_executions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    request_id: Mapped[str] = mapped_column(String(36), unique=True)
    scene_id: Mapped[str] = mapped_column(ForeignKey("scenes.id"))
    snapshot: Mapped[dict] = mapped_column(JSON)


class ScheduledRow(Base):
    __tablename__ = "scheduled_actions"
    __table_args__ = (UniqueConstraint("execution_id", "action_id"), Index("ix_scheduled_due", "status", "due_at"))
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    execution_id: Mapped[str] = mapped_column(ForeignKey("scene_executions.id"))
    action_id: Mapped[str] = mapped_column(String(64))
    due_at: Mapped[datetime] = mapped_column(DATETIME(fsp=6))
    status: Mapped[str] = mapped_column(String(16))
    plan: Mapped[dict] = mapped_column(JSON)


class DecisionRow(Base):
    __tablename__ = "decision_logs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    request_id: Mapped[str] = mapped_column(String(36), index=True)
    explanation: Mapped[str] = mapped_column(Text)


class ImportTokenRow(Base):
    __tablename__ = "import_tokens"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    payload_hash: Mapped[str] = mapped_column(String(64))
    floorplan_version: Mapped[int] = mapped_column(Integer)
    payload: Mapped[dict] = mapped_column(JSON)
    expires_at: Mapped[datetime] = mapped_column(DATETIME(fsp=6))
    request_id: Mapped[str | None] = mapped_column(String(36), unique=True, nullable=True)
    result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
