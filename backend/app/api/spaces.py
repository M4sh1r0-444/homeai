from uuid import UUID

from fastapi import Query, Request

from app.core.errors import AppError
from app.models.home import Floorplan, FloorplanSave, Furniture, FurnitureType, Page
from app.models.planned import (
    DeleteFurniture,
    FloorplanResult,
    FurnitureResult,
    ObjectWrite,
    RoomResult,
    RoomWrite,
    SpaceCreate,
    VersionResult,
)


def install_spaces(app, runtime):
    def use_runtime():
        if runtime is None:
            raise AppError(501, "NOT_IMPLEMENTED", "当前切片只提供认证")
        return runtime

    @app.post("/api/floorplans/home", response_model=Floorplan, status_code=201)
    def initialize(body: SpaceCreate, request: Request):
        return use_runtime().floorplan.initialize(body.document, request.state.identity.user.id)

    @app.get("/api/furniture-types", response_model=Page[FurnitureType])
    def templates(page: int = Query(1, ge=1), pageSize: int = Query(20, ge=1, le=100), includeArchived: bool = False):
        with use_runtime().uow() as repo:
            items = [item for item in repo.furniture_types() if includeArchived or not item.archived]
            return Page[FurnitureType](items=items[(page - 1) * pageSize:page * pageSize], total=len(items), page=page, pageSize=pageSize)

    @app.put("/api/floorplans/home", response_model=FloorplanResult)
    def save(body: FloorplanSave, request: Request):
        return use_runtime().floorplan.save(body.expectedVersion, body.document, request.state.identity.user.id)

    @app.post("/api/rooms", response_model=RoomResult, status_code=201)
    def add_room(body: RoomWrite, request: Request):
        result = use_runtime().floorplan.change(body.floorplanVersion, "rooms", body.room, str(body.room.id), "create", request.state.identity.user.id)
        return RoomResult(room=body.room, floorplanVersion=result.document.version)

    @app.put("/api/rooms/{id}", response_model=RoomResult)
    def update_room(id: UUID, body: RoomWrite, request: Request):
        result = use_runtime().floorplan.change(body.floorplanVersion, "rooms", body.room, str(id), "update", request.state.identity.user.id)
        return RoomResult(room=body.room, floorplanVersion=result.document.version)

    @app.delete("/api/rooms/{id}", response_model=VersionResult)
    def delete_room(id: UUID, request: Request, floorplanVersion: int = Query(ge=1)):
        result = use_runtime().floorplan.change(floorplanVersion, "rooms", None, str(id), "delete", request.state.identity.user.id)
        return VersionResult(floorplanVersion=result.document.version)

    @app.get("/api/furniture/{id}", response_model=Furniture)
    def item(id: UUID):
        with use_runtime().uow() as repo:
            result = next((item for item in repo.furniture() if item.id == id), None)
            if result is None:
                raise AppError(404, "NOT_FOUND", "物品不存在")
            return result

    @app.post("/api/furniture", response_model=FurnitureResult, status_code=201)
    def add_item(body: ObjectWrite, request: Request):
        result = use_runtime().floorplan.change(body.floorplanVersion, "objects", body.object, str(body.object.id), "create", request.state.identity.user.id)
        return FurnitureResult(item=next(item for item in result.furniture if item.id == body.object.id), floorplanVersion=result.document.version)

    @app.put("/api/furniture/{id}", response_model=FurnitureResult)
    def update_item(id: UUID, body: ObjectWrite, request: Request):
        result = use_runtime().floorplan.change(body.floorplanVersion, "objects", body.object, str(id), "update", request.state.identity.user.id)
        return FurnitureResult(item=next(item for item in result.furniture if item.id == id), floorplanVersion=result.document.version)

    @app.delete("/api/furniture/{id}", response_model=DeleteFurniture)
    def delete_item(id: UUID, request: Request, floorplanVersion: int = Query(ge=1)):
        result = use_runtime().floorplan.change(floorplanVersion, "objects", None, str(id), "delete", request.state.identity.user.id)
        return DeleteFurniture(floorplanVersion=result.document.version, archivedDeviceId=next(iter(result.devicesArchived), None))
