from datetime import datetime
from uuid import UUID

from fastapi import Query, Request

from app.core.errors import AppError
from app.models.automation import ReadingInjection, SimulationProfile
from app.models.home import Page
from app.models.planned import Decision, Environment, Reading, Simulator, SimulatorWrite


def install_environment(app, runtime):
    def current():
        if runtime is None:
            raise AppError(501, "NOT_IMPLEMENTED", "当前切片未装配环境服务")
        return runtime

    def demo():
        if not current().demo:
            raise AppError(403, "FORBIDDEN", "读数注入和配置重置仅用于演示环境")
        return current()

    @app.get("/api/env/latest", response_model=Environment)
    def latest():
        return current().environment.latest()

    @app.get("/api/env/readings", response_model=Page[Reading])
    def readings(
        roomId: UUID,
        metric: str,
        start: datetime | None = Query(None, alias="from"),
        end: datetime | None = Query(None, alias="to"),
        page: int = Query(1, ge=1),
        pageSize: int = Query(20, ge=1, le=100),
    ):
        if metric not in {"temperature", "humidity", "illuminance", "presence", "outdoorTemperature"}:
            raise AppError(422, "VALIDATION_ERROR", "环境指标不存在")
        if (start and not start.tzinfo) or (end and not end.tzinfo) or (start and end and start > end):
            raise AppError(422, "VALIDATION_ERROR", "历史时间必须带时区且起点不晚于终点")
        with current().uow() as repo:
            items = repo.readings(str(roomId), metric, start, end)
            return Page[Reading](
                items=items[(page - 1) * pageSize : page * pageSize],
                total=len(items),
                page=page,
                pageSize=pageSize,
            )

    @app.get("/api/simulator", response_model=Simulator)
    def simulator():
        return current().environment.simulator()

    @app.put("/api/simulator", response_model=Simulator)
    def configure(body: SimulatorWrite, request: Request):
        return current().environment.configure(body, request.state.identity.user.id)

    @app.post("/api/simulator/profile", response_model=Simulator)
    def profile(body: SimulationProfile, request: Request):
        return demo().environment.profile(body, request.state.identity.user.id)

    @app.post("/api/simulator/rooms/{id}/reading", response_model=Environment)
    def injection(id: UUID, body: ReadingInjection, request: Request):
        return demo().environment.inject(str(id), body, request.state.identity.user.id)

    @app.get("/api/decision-logs", response_model=Page[Decision])
    def decisions(
        deviceId: UUID | None = None,
        newestFirst: bool = False,
        start: datetime | None = Query(None, alias="from"),
        end: datetime | None = Query(None, alias="to"),
        page: int = Query(1, ge=1),
        pageSize: int = Query(20, ge=1, le=100),
    ):
        if (start and not start.tzinfo) or (end and not end.tzinfo) or (start and end and start > end):
            raise AppError(422, "VALIDATION_ERROR", "决策时间范围无效")
        with current().uow() as repo:
            rows = repo.decisions(str(deviceId) if deviceId else None, start, end)
            if newestFirst:
                rows.reverse()
            items = [
                Decision(
                    decisionId=row["decisionId"],
                    requestId=row.get("requestId"),
                    input=row,
                    matchedRules=row.get("matchedRules", ["thermal_comfort"]),
                    candidates=row.get("candidates", [{"actions": row.get("actions", [])}]),
                    admitted=row.get("admitted", [{"actions": row["actions"]}] if row.get("actions") else []),
                    suppressed=row.get(
                        "suppressed", [] if row.get("actions") else [{"reason": row["reason"]}]
                    ),
                    configVersion=row["configVersion"],
                )
                for row in rows[(page - 1) * pageSize : page * pageSize]
            ]
            return Page[Decision](items=items, total=len(rows), page=page, pageSize=pageSize)
