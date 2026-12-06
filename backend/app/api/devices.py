import asyncio
from datetime import datetime
from uuid import UUID

from fastapi import Query, Request, WebSocket, WebSocketDisconnect

from app.core.errors import AppError
from app.models.home import (
    Command,
    CommandRequest,
    Device,
    DeviceType,
    FaultRequest,
    FaultState,
    Floorplan,
    Page,
    StateLog,
    StateSnapshot,
)
from app.models.planned import FurniturePage, Rooms


def install_devices(app, settings, auth, runtime):
    def use_runtime():
        if runtime is None:
            raise AppError(501, "NOT_IMPLEMENTED", "当前测试切片只提供认证")
        return runtime

    def snapshot():
        from datetime import UTC, datetime
        with use_runtime().uow() as repo:
            return StateSnapshot(serverTime=datetime.now(UTC), devices=repo.devices(), floorplanVersion=repo.floorplan().version)

    @app.get("/api/state", response_model=StateSnapshot)
    def state():
        return snapshot()

    @app.get("/api/devices", response_model=Page[Device])
    def devices(page: int = Query(1, ge=1), pageSize: int = Query(20, ge=1, le=100),
                roomId: UUID | None = None, online: bool | None = None, q: str | None = None, includeArchived: bool = False):
        with use_runtime().uow() as repo:
            items = [item for item in repo.devices(includeArchived) if (roomId is None or item.roomId == roomId)
                     and (online is None or item.online == online) and (not q or q.casefold() in item.name.casefold())]
            return Page[Device](items=items[(page - 1) * pageSize:page * pageSize], total=len(items), page=page, pageSize=pageSize)

    @app.get("/api/devices/{id}", response_model=Device)
    def device(id: UUID):
        with use_runtime().uow() as repo:
            return repo.device(str(id))

    @app.post("/api/devices/{id}/commands", response_model=Command, status_code=202)
    def send(id: UUID, body: CommandRequest, request: Request):
        return use_runtime().strategy.execute(str(id), body, request.state.identity.user.id)

    @app.get("/api/commands", response_model=Page[Command])
    def active_commands(request: Request, page: int = Query(1, ge=1), pageSize: int = Query(20, ge=1, le=100)):
        with use_runtime().uow() as repo:
            return repo.active_commands(request.state.identity.user.id, page, pageSize)

    @app.get("/api/commands/{requestId}", response_model=Command)
    def command(requestId: UUID):
        with use_runtime().uow() as repo:
            stored = repo.command(str(requestId))
            if not stored:
                raise AppError(404, "NOT_FOUND", "命令不存在")
            return stored.command

    @app.post("/api/simulator/devices/{id}/fault", response_model=FaultState)
    def inject_fault(id: UUID, body: FaultRequest, request: Request):
        current = use_runtime()
        return current.strategy.inject_fault(str(id), body, request.state.identity.user.role, current.demo,
                                              request.state.identity.user.id, request.state.request_id)

    @app.get("/api/devices/{id}/state-logs", response_model=Page[StateLog])
    def state_logs(id: UUID, capability: str | None = None, start: datetime | None = Query(None, alias="from"),
                   end: datetime | None = Query(None, alias="to"), page: int = Query(1, ge=1),
                   pageSize: int = Query(20, ge=1, le=100)):
        if (start and start.tzinfo is None) or (end and end.tzinfo is None) or (start and end and start > end):
            raise AppError(422, "VALIDATION_ERROR", "历史时间范围必须为带时区的有效区间")
        with use_runtime().uow() as repo:
            device = repo.device(str(id))
            if capability and capability not in {cap.key for cap in repo.device_type(str(device.deviceTypeId)).capabilities}:
                raise AppError(422, "VALIDATION_ERROR", "历史能力不存在")
            return repo.state_logs(str(id), capability, start, end, page, pageSize)

    @app.get("/api/floorplans/home", response_model=Floorplan)
    def floorplan():
        with use_runtime().uow() as repo:
            return repo.floorplan()

    @app.get("/api/rooms", response_model=Rooms)
    def rooms():
        with use_runtime().uow() as repo:
            document = repo.floorplan()
            return Rooms(items=document.rooms, floorplanVersion=document.version)

    @app.get("/api/furniture", response_model=FurniturePage)
    def furniture(page: int = Query(1, ge=1), pageSize: int = Query(20, ge=1, le=100),
                  roomId: str | None = None, category: str | None = None, q: str | None = None):
        with use_runtime().uow() as repo:
            items = [item for item in repo.furniture() if (roomId is None or str(item.roomId) == roomId or (roomId == "unassigned" and item.roomId is None))
                     and (category is None or item.category == category) and (not q or q.casefold() in item.name.casefold())]
            return FurniturePage(items=items[(page - 1) * pageSize:page * pageSize], total=len(items), page=page,
                                 pageSize=pageSize, floorplanVersion=repo.floorplan().version)

    @app.get("/api/device-types", response_model=Page[DeviceType])
    def types(page: int = Query(1, ge=1), pageSize: int = Query(20, ge=1, le=100), includeArchived: bool = False):
        with use_runtime().uow() as repo:
            items = [item for item in repo.device_types() if includeArchived or not item.archived]
            return Page[DeviceType](items=items[(page - 1) * pageSize:page * pageSize], total=len(items), page=page, pageSize=pageSize)

    @app.websocket("/ws/state")
    async def websocket(ws: WebSocket):
        if settings is None or ws.headers.get("origin") != settings.origin:
            await ws.close(code=4403)
            return
        token = ws.cookies.get("session")
        try:
            await asyncio.to_thread(auth.authenticate, token)
        except AppError:
            await ws.accept()
            await ws.close(code=4401)
            return
        if runtime is None:
            await ws.close(code=1013)
            return
        await ws.accept()
        queue = runtime.bus.subscribe()
        receive = asyncio.create_task(ws.receive())
        queued = None
        try:
            # Subscribe first, then read. Updates committed during this read stay buffered.
            data = await asyncio.to_thread(snapshot)
            await ws.send_json(runtime.bus.envelope("state.snapshot", data.model_dump(mode="json")))
            while True:
                if queued is None:
                    queued = asyncio.create_task(queue.get())
                done, _ = await asyncio.wait([receive, queued], timeout=1, return_when=asyncio.FIRST_COMPLETED)
                if receive in done:
                    message = receive.result()
                    if message["type"] == "websocket.disconnect":
                        return
                    receive = asyncio.create_task(ws.receive())
                event = queued.result() if queued in done else None
                if queued in done:
                    queued = None
                try:
                    await asyncio.to_thread(auth.authenticate, token)
                except AppError:
                    await ws.close(code=4401)
                    return
                if event:
                    await ws.send_json(event)
                    if event["type"] == "resync.required":
                        await ws.close(code=1013)
                        return
        except (WebSocketDisconnect, RuntimeError, asyncio.CancelledError):
            pass
        except AppError:
            await ws.close(code=1013)
        finally:
            receive.cancel()
            if queued:
                queued.cancel()
            try:
                await asyncio.gather(receive, *([queued] if queued else []), return_exceptions=True)
            except asyncio.CancelledError:
                pass
            runtime.bus.unsubscribe(queue)
