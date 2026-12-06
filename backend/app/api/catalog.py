from uuid import UUID

from fastapi import Query, Request
from fastapi.responses import Response

from app.core.errors import AppError
from app.models.home import (
    CategoryInput,
    DeviceType,
    DeviceTypeInput,
    FurnitureType,
    FurnitureTypeInput,
    Page,
)
from app.models.planned import DeviceTypeUpdate, FurnitureTypeUpdate


def install_catalog(app, runtime):
    def current():
        if runtime is None:
            raise AppError(501, "NOT_IMPLEMENTED", "当前切片只提供认证")
        return runtime

    @app.get("/api/categories", response_model=Page[CategoryInput])
    def categories(page: int = Query(1, ge=1), pageSize: int = Query(20, ge=1, le=100)):
        with current().uow() as repo:
            items = repo.categories()
            return Page[CategoryInput](items=items[(page - 1) * pageSize:page * pageSize], total=len(items), page=page, pageSize=pageSize)

    @app.post("/api/categories", response_model=CategoryInput, status_code=201)
    def add_category(body: CategoryInput, request: Request):
        return current().catalog.category(body, request.state.identity.user.id)

    @app.post("/api/device-types", response_model=DeviceType, status_code=201)
    def add_device_type(body: DeviceTypeInput, request: Request):
        return current().catalog.write("device-types", body, request.state.identity.user.id)

    @app.put("/api/device-types/{id}", response_model=DeviceType)
    def update_device_type(id: UUID, body: DeviceTypeUpdate, request: Request):
        return current().catalog.write("device-types", body, request.state.identity.user.id, str(id), body.expectedVersion)

    @app.post("/api/furniture-types", response_model=FurnitureType, status_code=201)
    def add_template(body: FurnitureTypeInput, request: Request):
        return current().catalog.write("furniture-types", body, request.state.identity.user.id)

    @app.put("/api/furniture-types/{id}", response_model=FurnitureType)
    def update_template(id: UUID, body: FurnitureTypeUpdate, request: Request):
        return current().catalog.write("furniture-types", body, request.state.identity.user.id, str(id), body.expectedVersion)

    @app.delete("/api/device-types/{id}", status_code=204)
    def archive_device_type(id: UUID, request: Request, expectedVersion: int = Query(ge=1)):
        current().catalog.write("device-types", None, request.state.identity.user.id, str(id), expectedVersion, True)
        return Response(status_code=204)

    @app.delete("/api/furniture-types/{id}", status_code=204)
    def archive_template(id: UUID, request: Request, expectedVersion: int = Query(ge=1)):
        current().catalog.write("furniture-types", None, request.state.identity.user.id, str(id), expectedVersion, True)
        return Response(status_code=204)
