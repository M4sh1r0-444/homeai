"""Contracts for later tasks. Models do not mean their business endpoints exist."""
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, Field, StrictInt, create_model

from app.models.home import (
    DTO,
    Capability,
    Command,
    Device,
    DeviceTypeInput,
    Floorplan,
    Furniture,
    FurnitureObject,
    FurnitureTypeInput,
    Identifier,
    Name,
    Number,
    Page,
    Positive,
    RequestId,
    Room,
    SpaceInput,
    Value,
    Wall,
)


class Version(DTO):
    expectedVersion: int = Field(ge=1)


class DeviceTypeUpdate(DeviceTypeInput, Version):
    pass


class FurnitureTypeUpdate(FurnitureTypeInput, Version):
    pass


class RoomWrite(DTO):
    floorplanVersion: int = Field(ge=1)
    room: Room


class ObjectWrite(DTO):
    floorplanVersion: int = Field(ge=1)
    object: FurnitureObject


class FloorplanResult(DTO):
    document: Floorplan
    furniture: list[Furniture]
    devicesCreated: list[UUID]
    devicesArchived: list[UUID]


class PortableObject(DTO):
    id: UUID
    typeCode: Identifier
    name: Name
    xCm: Number
    yCm: Number
    widthCm: Positive
    depthCm: Positive
    heightCm: Positive
    rotationDeg: Annotated[Number, Field(ge=0, lt=360)]
    attributes: dict[str, Value]


class PortableFurnitureType(DTO):
    code: Identifier
    name: Name
    category: Identifier
    defaultWidthCm: Annotated[Number, Field(gt=0, le=10000)]
    defaultDepthCm: Annotated[Number, Field(gt=0, le=10000)]
    defaultHeightCm: Annotated[Number, Field(gt=0, le=10000)]
    iconKey: str
    imagePath: str
    attributeDefinitions: list[Capability]
    deviceTypeCode: Identifier | None


class PortableSpace(DTO):
    widthCm: Positive
    heightCm: Positive
    rooms: list[Room] = Field(max_length=100)
    walls: list[Wall]
    objects: list[PortableObject] = Field(max_length=500)
    furnitureTypes: list[PortableFurnitureType]
    deviceTypes: list[DeviceTypeInput]


class Export(DTO):
    schemaVersion: Literal[1]
    exportedAt: AwareDatetime
    document: PortableSpace


class ImportValidate(DTO):
    floorplanVersion: int = Field(ge=1)
    payload: Export


class ImportPreview(DTO):
    valid: bool
    errors: list[dict[str, str]]
    warnings: list[str]
    preview: dict[str, int]
    importToken: str | None
    expiresAt: AwareDatetime | None


class ImportCommit(RequestId):
    importToken: str


class PresenceCondition(DTO):
    kind: Literal["presence"]
    roomId: UUID
    equals: bool


class EnvCondition(DTO):
    kind: Literal["env"]
    roomId: UUID
    metric: Literal["temperature", "humidity", "illuminance", "outdoorTemperature"]
    op: Literal["lt", "lte", "gt", "gte", "eq"]
    value: Number


class Conditions(DTO):
    all: list[Annotated[PresenceCondition | EnvCondition, Field(discriminator="kind")]]


class LiteralAction(DTO):
    id: str
    deviceId: UUID
    capability: str
    value: Value
    delaySeconds: int = Field(ge=0, le=3600)


class ThermalAction(DTO):
    id: str
    deviceId: UUID
    strategyRef: Literal["thermal_comfort"]
    delaySeconds: int = Field(ge=0, le=3600)


class SceneInput(DTO):
    name: Name
    mode: Literal["home", "away", "sleep", "custom"]
    enabled: bool
    conditions: Conditions
    actions: list[LiteralAction | ThermalAction] = Field(min_length=1, max_length=100)
    leaseSeconds: int = Field(ge=10, le=43200)


class Scene(SceneInput):
    id: UUID
    version: int = Field(ge=1)


class SceneUpdate(SceneInput, Version):
    pass


class ExecutionAction(DTO):
    actionId: str
    dueAt: AwareDatetime
    status: Literal["pending", "sent", "success", "failed", "timeout", "cancelled", "skipped"]
    commandRequestIds: list[UUID]
    reason: str | None
    deviceId: UUID | None = None
    capability: str | None = None
    value: Value | None = None
    strategyRef: Literal["thermal_comfort"] | None = None
    configVersion: int | None = None


class ExecutionSummary(DTO):
    success: int = Field(ge=0)
    failed: int = Field(ge=0)
    timeout: int = Field(ge=0)
    skipped: int = Field(ge=0)
    cancelled: int = Field(ge=0)


class Execution(DTO):
    id: UUID
    requestId: UUID
    sceneId: UUID
    sceneVersion: int
    configVersion: int
    status: Literal["pending", "running", "success", "partial", "failed", "cancelled"]
    version: int = Field(ge=1)
    createdAt: AwareDatetime
    finishedAt: AwareDatetime | None
    actions: list[ExecutionAction]
    summary: ExecutionSummary


# Explicit key whitelist; relational constraints are validated by the T13 service, not a stub.
_ranges = {
    "outdoorSummer": (-20, 45), "outdoorWinter": (-20, 45), "transitionLow": (10, 32),
    "transitionHigh": (10, 32), "summerBase": (24, 28), "winterBase": (18, 22),
    "summerOutdoorRef": (0, 50), "summerIndoorRef": (18, 40), "winterOutdoorRef": (-20, 20),
    "winterIndoorRef": (10, 30), "humidityRef": (30, 90), "humidityCoefficient": (0, 2),
    "outdoorCoefficient": (0, .5), "indoorCoefficient": (0, .5), "hysteresisC": (.5, 3),
    "minimumCycleSimSeconds": (0, 600), "manualLeaseSeconds": (10, 7200),
    "sceneLeaseSeconds": (10, 43200), "sleepLeaseSeconds": (10, 43200),
    "lightOnLux": (0, 100000), "lightOffLux": (0, 100000), "dehumidifyOn": (0, 100),
    "dehumidifyOff": (0, 100), "absenceSimSeconds": (10, 3600),
}


class Priorities(DTO):
    safety: StrictInt = Field(ge=0, le=100)
    comfort: StrictInt = Field(ge=0, le=100)
    energy: StrictInt = Field(ge=0, le=100)
    convenience: StrictInt = Field(ge=0, le=100)


StrategyValues = create_model("StrategyValues", __base__=DTO,
    **{key: (Annotated[Number, Field(ge=low, le=high)], ...) for key, (low, high) in _ranges.items()},
    summerMonths=(list[Annotated[StrictInt, Field(ge=1, le=12)]], ...),
    winterMonths=(list[Annotated[StrictInt, Field(ge=1, le=12)]], ...), rulePriorities=(Priorities, ...))


class SettingsWrite(Version):
    values: StrategyValues


class StrategySettings(DTO):
    version: int
    values: StrategyValues
    updatedAt: AwareDatetime


class LightBinding(DTO):
    deviceId: UUID
    powerKey: str


class HvacBinding(DTO):
    deviceId: UUID
    powerKey: str
    modeKey: str
    targetKey: str
    coolValue: str
    heatValue: str
    dryValue: str


class SensorBinding(DTO):
    deviceId: UUID
    capability: str


class Sensors(DTO):
    temperature: SensorBinding | None
    humidity: SensorBinding | None
    illuminance: SensorBinding | None
    presence: SensorBinding | None


class CurtainBinding(DTO):
    deviceId: UUID
    positionKey: str


class Binding(DTO):
    roomId: UUID
    lights: list[LightBinding]
    hvac: HvacBinding | None
    sensors: Sensors
    curtain: CurtainBinding | None


class Bindings(DTO):
    version: int
    rooms: list[Binding]
    issues: list[dict[str, str]] = Field(default_factory=list)


class BindingsWrite(Version):
    rooms: list[Binding]


class Reading(DTO):
    value: Value | None
    observedAt: AwareDatetime
    simulationAt: AwareDatetime
    valid: bool
    reason: str | None


class RoomEnvironment(DTO):
    roomId: UUID
    temperature: Reading
    humidity: Reading
    illuminance: Reading
    presence: Reading
    outdoorTemperature: Reading


class Environment(DTO):
    simulationTime: AwareDatetime
    rooms: list[RoomEnvironment]


class SimulatorWrite(Version):
    paused: bool
    speed: Literal[1, 10, 60]
    seed: int


class Simulator(DTO):
    version: int
    paused: bool
    speed: Literal[1, 10, 60]
    seed: int
    simulationTime: AwareDatetime


class Clarification(DTO):
    parseId: UUID
    deviceIds: list[UUID] = Field(min_length=1, max_length=20)


class NLParse(RequestId):
    text: Annotated[str, Field(min_length=1, max_length=500)]
    mode: Literal["auto", "keyword"]
    clarification: Clarification | None = None


class Intent(DTO):
    room: str | None
    device: str
    action: Literal["设置", "执行场景"]
    parameters: dict[str, Value]


class PreviewAction(DTO):
    deviceId: UUID
    room: str | None
    device: Name
    capability: str
    label: str
    value: Value | None
    unit: str | None
    delaySeconds: int = 0


class NLPreview(DTO):
    actions: list[PreviewAction]
    clarificationIndex: int | None = None
    fallbackReason: str | None = None
    parseId: UUID
    status: Literal["ready", "needs_clarification", "needs_confirmation", "rejected"]
    parser: Literal["llm", "keyword"]
    reason: str
    intents: list[Intent]
    candidates: list[Device]
    confirmationId: UUID | None
    expiresAt: AwareDatetime


class NLExecute(RequestId):
    parseId: UUID
    confirmationId: UUID | None


class NLCancel(RequestId):
    parseId: UUID


class NLAccepted(DTO):
    executionId: UUID
    commandRequestIds: list[UUID]


class NLExecution(NLAccepted):
    scene: Execution | None = None
    commands: list[Command]


class VersionResult(DTO):
    floorplanVersion: int


class RoomResult(VersionResult):
    room: Room


class FurnitureResult(VersionResult):
    item: Furniture


class FurniturePage(Page[Furniture], VersionResult):
    pass


class Rooms(VersionResult):
    items: list[Room]


class DeleteFurniture(VersionResult):
    archivedDeviceId: UUID | None


class ImportResult(VersionResult):
    createdCounts: dict[str, int]


class Decision(DTO):
    decisionId: UUID
    requestId: UUID | None
    input: dict
    matchedRules: list[str]
    candidates: list[dict]
    admitted: list[dict]
    suppressed: list[dict]
    configVersion: int


class ResumeResult(DTO):
    device: Device


class SpaceCreate(DTO):
    document: SpaceInput
