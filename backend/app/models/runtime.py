from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from app.models.home import Command, Device, Value


@dataclass(frozen=True)
class StoredCommand:
    command: Command
    user_id: str
    payload_hash: str
    sequence: int
    fence: int


@dataclass(frozen=True)
class GatewayResult:
    request_id: str
    device_id: str
    status: Literal["success", "failed"]
    state: dict[str, Value]
    revision: int
    error_code: str | None = None


@dataclass(frozen=True)
class Update:
    device: Device | None = None
    command: Command | None = None


@dataclass
class StoredImport:
    token_hash: str
    user_id: str
    payload_hash: str
    floorplan_version: int
    payload: dict
    expires_at: datetime
    request_id: str | None
    result: dict | None
