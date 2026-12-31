"""Wire/domain models for upgraded AI assistant and per-user/global LLM config."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, Field

from app.models.home import DTO, Device, Furniture, FurnitureObject, Name, Number, Point, Room, Value, Wall
from app.models.planned import Execution, Intent, PreviewAction, Scene, SceneInput, SceneUpdate

ProviderSource = Literal["personal", "global", "env", "none"]
ConfigScope = Literal["personal", "global"]
AICapabilityKey = Literal[
    "control_device",
    "run_scene",
    "manage_scenes",
    "manage_space",
    "manage_personal_model",
    "manage_global_model",
    "manage_permissions",
]


class AIMemberPolicy(DTO):
    controlDevice: bool = True
    runScene: bool = True
    personalModelConfig: bool = True
    allowedRoomIds: list[UUID] = Field(default_factory=list, max_length=100)


class AIRoleCapabilityItem(DTO):
    key: AICapabilityKey
    label: str
    description: str
    adminAllowed: bool = True
    memberAllowed: bool
    configurable: bool


class AIPermissionAuditEntry(DTO):
    id: UUID
    timestamp: AwareDatetime
    userId: str
    username: str
    role: Literal["admin", "member"]
    operation: str
    reason: str
    textPreview: str


class AIPermissionsState(DTO):
    version: int = Field(ge=1)
    updatedAt: AwareDatetime | None = None
    updatedBy: str | None = None
    canManage: bool
    currentRole: Literal["admin", "member"]
    memberPolicy: AIMemberPolicy
    capabilities: list[AIRoleCapabilityItem]
    effectiveAllowedOperations: list[str]
    effectiveAllowedRoomIds: list[UUID] = Field(default_factory=list)
    auditLogs: list[AIPermissionAuditEntry] = Field(default_factory=list)


class AIPermissionsWrite(DTO):
    expectedVersion: int = Field(ge=1)
    memberPolicy: AIMemberPolicy


class ProviderSlot(DTO):
    configured: bool
    url: str | None = None
    model: str | None = None
    keyMask: str | None = None
    updatedAt: AwareDatetime | None = None


class AIConfigState(DTO):
    configured: bool
    activeSource: ProviderSource
    activeModel: str | None = None
    activeUrl: str | None = None
    personal: ProviderSlot
    globalConfig: ProviderSlot
    envConfigured: bool
    envModel: str | None = None
    canManageGlobal: bool
    canManagePersonal: bool = True


class AIConfigWrite(DTO):
    scope: ConfigScope
    url: Annotated[str, Field(min_length=8, max_length=500)]
    model: Annotated[str, Field(min_length=1, max_length=120)]
    apiKey: Annotated[str, Field(max_length=500)] | None = None


class AIConfigTest(DTO):
    scope: Literal["active", "personal", "global"] = "active"
    url: Annotated[str, Field(max_length=500)] | None = None
    model: Annotated[str, Field(max_length=120)] | None = None
    apiKey: Annotated[str, Field(max_length=500)] | None = None


class AIConfigTestResult(DTO):
    ok: bool
    source: ProviderSource | Literal["draft"]
    model: str | None = None
    latencyMs: int = Field(ge=0)
    message: str
    promptTokens: int | None = None
    completionTokens: int | None = None
    totalTokens: int | None = None


class AIUsage(DTO):
    promptTokens: int | None = None
    completionTokens: int | None = None
    totalTokens: int | None = None


class AIContextStats(DTO):
    rooms: int = Field(ge=0)
    walls: int = Field(default=0, ge=0)
    objects: int = Field(default=0, ge=0)
    templates: int = Field(ge=0)
    devices: int = Field(ge=0)
    scenes: int = Field(ge=0)


class AITrace(DTO):
    source: ProviderSource
    parser: Literal["llm", "keyword"]
    model: str | None = None
    latencyMs: int = Field(ge=0)
    usage: AIUsage | None = None
    contextStats: AIContextStats
    rawPlan: dict | None = None
    guardrails: list[str] = Field(default_factory=list)


class PlannedRoomItem(DTO):
    room: Room
    wallsAdded: int = Field(ge=0)
    expandedSpace: bool = False
    newSpaceWidthCm: Number
    newSpaceHeightCm: Number
    note: str


class PlannedRoomResize(DTO):
    id: UUID
    name: Name
    before: Room
    after: Room


class PlannedFurnitureItem(DTO):
    object: FurnitureObject
    templateCode: str
    templateName: str
    roomName: str | None = None
    createsSmartDevice: bool = False
    deviceTypeName: str | None = None


class PlannedFurnitureMove(DTO):
    id: UUID
    name: Name
    roomName: str | None = None
    widthCm: Number
    depthCm: Number
    fromXCm: Number
    fromYCm: Number
    fromRotationDeg: Number
    toXCm: Number
    toYCm: Number
    toRotationDeg: Number


class PlannedWallChange(DTO):
    id: UUID
    wallIndex: int = Field(ge=1)
    fromStart: Point
    fromEnd: Point
    toStart: Point
    toEnd: Point


class PlannedSpaceChange(DTO):
    baseVersion: int = Field(ge=1)
    beforeWidthCm: Number
    beforeHeightCm: Number
    afterWidthCm: Number
    afterHeightCm: Number
    expanded: bool = False
    roomsAdded: list[PlannedRoomItem] = Field(default_factory=list)
    roomsResized: list[PlannedRoomResize] = Field(default_factory=list)
    wallsAdded: list[Wall] = Field(default_factory=list)
    wallsUpdated: list[PlannedWallChange] = Field(default_factory=list)
    furnitureAdded: list[PlannedFurnitureItem] = Field(default_factory=list)
    furnitureMoved: list[PlannedFurnitureMove] = Field(default_factory=list)


class PlannedSceneActionSummary(DTO):
    deviceId: UUID
    room: str | None = None
    device: Name
    capability: str | None = None
    label: str
    value: Value | None = None
    unit: str | None = None
    strategyRef: Literal["thermal_comfort"] | None = None
    delaySeconds: int = Field(ge=0)


class PlannedSceneDraft(DTO):
    scene: SceneInput
    actionSummaries: list[PlannedSceneActionSummary] = Field(default_factory=list)
    conditionSummaries: list[str] = Field(default_factory=list)


class PlannedSceneUpdate(DTO):
    sceneId: UUID
    expectedVersion: int = Field(ge=1)
    beforeName: Name
    beforeMode: Literal["home", "away", "sleep", "custom"]
    beforeEnabled: bool
    beforeLeaseSeconds: int = Field(ge=10, le=43200)
    scene: SceneUpdate
    actionSummaries: list[PlannedSceneActionSummary] = Field(default_factory=list)
    conditionSummaries: list[str] = Field(default_factory=list)
    changes: list[str] = Field(default_factory=list)


class PlannedSceneDelete(DTO):
    sceneId: UUID
    expectedVersion: int = Field(ge=1)
    name: Name
    mode: Literal["custom"] = "custom"
    actionCount: int = Field(ge=0)
    leaseSeconds: int = Field(ge=10, le=43200)


class AIClarification(DTO):
    parseId: UUID
    deviceIds: list[UUID] = Field(min_length=1, max_length=20)


class AIMessageTurn(DTO):
    role: Literal["user", "assistant"]
    text: Annotated[str, Field(min_length=1, max_length=600)]


class AIPlanRequest(DTO):
    requestId: UUID
    text: Annotated[str, Field(min_length=1, max_length=800)]
    mode: Literal["auto", "keyword"] = "auto"
    clarification: AIClarification | None = None
    history: list[AIMessageTurn] = Field(default_factory=list, max_length=8)


class AIPlanPreview(DTO):
    parseId: UUID
    confirmationId: UUID | None = None
    expiresAt: AwareDatetime
    status: Literal["ready", "needs_clarification", "needs_confirmation", "answered", "rejected"]
    parser: Literal["llm", "keyword"]
    fallbackReason: str | None = None
    summary: str
    reply: str = ""
    reason: str
    permissionDenied: bool = False
    blockedOperations: list[str] = Field(default_factory=list)
    intents: list[Intent] = Field(default_factory=list)
    candidates: list[Device] = Field(default_factory=list)
    clarificationIndex: int | None = None
    actions: list[PreviewAction] = Field(default_factory=list)
    sceneDrafts: list[PlannedSceneDraft] = Field(default_factory=list)
    sceneUpdates: list[PlannedSceneUpdate] = Field(default_factory=list)
    sceneDeletes: list[PlannedSceneDelete] = Field(default_factory=list)
    spaceChange: PlannedSpaceChange | None = None
    trace: AITrace


class AIExecuteRequest(DTO):
    requestId: UUID
    parseId: UUID
    confirmationId: UUID | None = None


class AICancelRequest(DTO):
    requestId: UUID
    parseId: UUID


class AIExecuteResult(DTO):
    executionId: UUID
    commandRequestIds: list[UUID] = Field(default_factory=list)
    sceneExecution: Execution | None = None
    createdScenes: list[Scene] = Field(default_factory=list)
    updatedScenes: list[Scene] = Field(default_factory=list)
    deletedSceneNames: list[Name] = Field(default_factory=list)
    floorplanVersion: int | None = None
    addedRooms: list[Room] = Field(default_factory=list)
    addedFurniture: list[Furniture] = Field(default_factory=list)
    movedFurnitureCount: int = Field(default=0, ge=0)
    updatedWallCount: int = Field(default=0, ge=0)
    resizedRoomCount: int = Field(default=0, ge=0)
    createdDeviceIds: list[UUID] = Field(default_factory=list)
    summary: str
