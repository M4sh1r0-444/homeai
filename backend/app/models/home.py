"""Wire/domain models. No persistence or service imports."""
import math
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictFloat,
    StrictInt,
    StrictStr,
    model_validator,
)

Identifier = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{1,63}$")]
Name = Annotated[str, Field(min_length=1, max_length=100)]
Value = StrictBool | StrictInt | StrictFloat | StrictStr
Number = Annotated[StrictFloat, Field(allow_inf_nan=False)]
Positive = Annotated[Number, Field(gt=0, le=100000)]


class DTO(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)


class Capability(DTO):
    key: Identifier
    label: Name
    dataType: Literal["boolean", "number", "enum"]
    writable: StrictBool
    defaultValue: Value
    min: Number | None = None
    max: Number | None = None
    step: Annotated[Number, Field(gt=0)] | None = None
    unit: str | None = None
    options: list[str] | None = None

    @model_validator(mode="after")
    def coherent(self):
        if self.dataType == "number":
            if self.min is None or self.max is None or self.step is None or self.unit is None or self.min > self.max:
                raise ValueError("数值能力需有效min/max/step/unit")
            if self.options is not None:
                raise ValueError("数值能力不能带options")
        elif any(value is not None for value in (self.min, self.max, self.step, self.unit)):
            raise ValueError("非数值能力不能带数值约束")
        if self.dataType == "enum" and (not self.options or len(set(self.options)) != len(self.options)):
            raise ValueError("枚举选项为空或重复")
        if self.dataType == "boolean" and self.options is not None:
            raise ValueError("布尔能力不能带options")
        self.check(self.defaultValue)
        return self

    def check(self, value):
        if self.dataType == "boolean":
            valid = type(value) is bool
        elif self.dataType == "enum":
            valid = type(value) is str and value in self.options
        else:
            valid = (type(value) in (int, float) and math.isfinite(value) and self.min <= value <= self.max
                     and abs((value - self.min) / self.step - round((value - self.min) / self.step)) <= 1e-6)
        if not valid:
            raise ValueError("能力值的类型、范围或步长无效")
        return value


class DeviceTypeInput(DTO):
    code: Identifier
    name: Name
    iconKey: Name
    capabilities: list[Capability] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_keys(self):
        if len({item.key for item in self.capabilities}) != len(self.capabilities):
            raise ValueError("能力键重复")
        return self


class DeviceType(DeviceTypeInput):
    id: UUID
    version: int = Field(ge=1)
    archived: bool


class CategoryInput(DTO):
    code: Identifier
    name: Name


class FurnitureTypeInput(CategoryInput):
    category: Identifier
    defaultWidthCm: Annotated[Number, Field(gt=0, le=10000)]
    defaultDepthCm: Annotated[Number, Field(gt=0, le=10000)]
    defaultHeightCm: Annotated[Number, Field(gt=0, le=10000)]
    iconKey: Name
    imagePath: Annotated[str, Field(pattern=r"^/assets/[a-zA-Z0-9_./-]+$")]
    attributeDefinitions: list[Capability]
    deviceTypeId: UUID | None


class FurnitureType(FurnitureTypeInput):
    id: UUID
    version: int = Field(ge=1)
    archived: bool


class Point(DTO):
    xCm: Annotated[Number, Field(ge=0)]
    yCm: Annotated[Number, Field(ge=0)]


class Room(Point):
    id: UUID
    name: Name
    widthCm: Positive
    depthCm: Positive


class Wall(DTO):
    id: UUID
    start: Point
    end: Point
    thicknessCm: Positive
    heightCm: Positive


class FurnitureObject(Room):
    typeId: UUID
    heightCm: Positive
    rotationDeg: Annotated[Number, Field(ge=0, lt=360)]
    attributes: dict[str, Value]


class SpaceInput(DTO):
    schemaVersion: Literal[1]
    widthCm: Positive
    heightCm: Positive
    rooms: list[Room] = Field(max_length=100)
    walls: list[Wall]
    objects: list[FurnitureObject] = Field(max_length=500)


class Floorplan(SpaceInput):
    id: Literal["home"]
    version: int = Field(ge=1)
    updatedAt: AwareDatetime


class Furniture(FurnitureObject):
    category: Identifier
    roomId: UUID | None
    deviceId: UUID | None


class FloorplanSave(DTO):
    expectedVersion: int = Field(ge=1)
    document: SpaceInput


class Lease(DTO):
    source: Literal["manual", "scene", "nl"]
    expiresAt: AwareDatetime


class Device(DTO):
    id: UUID
    furnitureId: UUID
    deviceTypeId: UUID
    name: Name
    roomId: UUID | None
    online: bool
    state: dict[str, Value]
    stateVersion: int = Field(ge=1)
    lastSeenAt: AwareDatetime | None
    updatedAt: AwareDatetime
    stale: bool
    archived: bool
    lease: Lease | None


class CommandRequest(DTO):
    requestId: UUID
    capability: Identifier
    value: Value


class RequestId(DTO):
    requestId: UUID


class Command(CommandRequest):
    deviceId: UUID
    source: Literal["manual", "scene", "auto", "nl"]
    status: Literal["pending", "sent", "success", "failed", "timeout", "cancelled", "skipped"]
    attempts: int = Field(ge=0, le=3)
    version: int = Field(ge=1)
    createdAt: AwareDatetime
    sentAt: AwareDatetime | None
    finishedAt: AwareDatetime | None
    errorCode: str | None


class StateSnapshot(DTO):
    serverTime: AwareDatetime
    devices: list[Device]
    floorplanVersion: int = Field(ge=1)


class Page[T](DTO):
    items: list[T]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    pageSize: int = Field(ge=1, le=100)


class StateLog(DTO):
    id: UUID
    at: AwareDatetime
    capability: str
    value: Value
    stateVersion: int = Field(ge=1)


class FaultRequest(DTO):
    kind: Literal["none", "offline", "slow", "fail"]
    durationSeconds: Annotated[StrictInt, Field(ge=0, le=3600)]


class FieldError(DTO):
    path: str
    message: str


class ErrorDetails(BaseModel):
    model_config = ConfigDict(extra="allow")
    fields: list[FieldError]


class ErrorInfo(DTO):
    code: Literal["BAD_REQUEST", "UNAUTHENTICATED", "FORBIDDEN", "NOT_FOUND", "VERSION_CONFLICT",
                  "IDEMPOTENCY_CONFLICT", "RESOURCE_IN_USE", "DEVICE_OFFLINE", "STALE_SENSOR",
                  "CONDITION_BLOCKED", "VALIDATION_ERROR", "UNSUPPORTED_SCHEMA", "RATE_LIMITED",
                  "INTERNAL_ERROR", "NOT_IMPLEMENTED", "DEPENDENCY_UNAVAILABLE"]
    message: str
    requestId: UUID
    details: ErrorDetails


class ErrorEnvelope(DTO):
    error: ErrorInfo


class FaultState(DTO):
    kind: Literal["none", "offline", "slow", "fail"]
    expiresAt: AwareDatetime | None
    device: Device
