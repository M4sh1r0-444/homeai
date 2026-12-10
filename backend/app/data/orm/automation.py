from datetime import datetime

from sqlalchemy import JSON, ForeignKey, Index, Integer, String
from sqlalchemy.dialects.mysql import DATETIME
from sqlalchemy.orm import Mapped, mapped_column

from app.data.orm.auth import Base


class AutomationDocumentRow(Base):
    __tablename__ = "automation_documents"
    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    version: Mapped[int] = mapped_column(Integer)
    data: Mapped[dict] = mapped_column(JSON)


class EnvironmentRow(Base):
    __tablename__ = "env_readings"
    __table_args__ = (Index("ix_env_room_metric_at", "room_id", "metric", "observed_at"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    room_id: Mapped[str] = mapped_column(ForeignKey("rooms.id"))
    metric: Mapped[str] = mapped_column(String(32))
    observed_at: Mapped[datetime] = mapped_column(DATETIME(fsp=6))
    reading: Mapped[dict] = mapped_column(JSON)
