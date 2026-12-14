from uuid import UUID

from fastapi import Request, Response

from app.core.errors import AppError
from app.models.planned import NLAccepted, NLCancel, NLExecute, NLExecution, NLParse, NLPreview


def install_nl(app, runtime):
    def assistant():
        if runtime is None:
            raise AppError(501, "NOT_IMPLEMENTED", "未装配助手")
        return runtime.assistant

    @app.post("/api/nl/parse", response_model=NLPreview)
    async def parse(body: NLParse, request: Request):
        return await assistant().parse(body, request.state.identity.user)

    @app.post("/api/nl/cancel", status_code=204)
    def cancel(body: NLCancel, request: Request):
        assistant().cancel(body, request.state.identity.user)
        return Response(status_code=204)

    @app.post("/api/nl/execute", response_model=NLAccepted, status_code=202)
    def execute(body: NLExecute, request: Request):
        return assistant().execute(body, request.state.identity.user)

    @app.get("/api/nl/executions/{id}", response_model=NLExecution)
    def execution(id: UUID, request: Request):
        return assistant().execution(str(id), request.state.identity.user)
