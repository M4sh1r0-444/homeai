from uuid import UUID

from fastapi import Query, Request, Response

from app.core.errors import AppError
from app.models.home import Page, RequestId
from app.models.planned import Execution, ResumeResult, Scene, SceneInput, SceneUpdate


def install_scenes(app,runtime):
    def current():
        if runtime is None:
            raise AppError(501,"NOT_IMPLEMENTED","当前切片未装配场景服务")
        return runtime

    @app.get('/api/scenes',response_model=Page[Scene])
    def scenes(page:int=Query(1,ge=1),pageSize:int=Query(20,ge=1,le=100)):
        with current().uow() as repo:
            items=repo.scenes()
            return Page[Scene](items=items[(page-1)*pageSize:page*pageSize],total=len(items),page=page,pageSize=pageSize)

    @app.post('/api/scenes',response_model=Scene,status_code=201)
    def create(body:SceneInput,request:Request):
        return current().scenes.save(body,request.state.identity.user.id)

    @app.put('/api/scenes/{id}',response_model=Scene)
    def update(id:UUID,body:SceneUpdate,request:Request):
        return current().scenes.save(body,request.state.identity.user.id,str(id))

    @app.delete('/api/scenes/{id}',status_code=204)
    def delete(id:UUID,request:Request,expectedVersion:int=Query(ge=1)):
        current().scenes.delete(str(id),expectedVersion,request.state.identity.user.id)
        return Response(status_code=204)

    @app.post('/api/scenes/{id}/executions',response_model=Execution,status_code=202)
    def execute(id:UUID,body:RequestId,request:Request):
        return current().scenes.execute(str(id),str(body.requestId),request.state.identity.user.id)

    @app.get('/api/scene-executions',response_model=Page[Execution])
    def executions(sceneId:UUID|None=None,page:int=Query(1,ge=1),pageSize:int=Query(20,ge=1,le=100)):
        with current().uow() as repo:
            items=[Execution(**s["execution"]) for s in repo.executions() if sceneId is None or s["execution"]["sceneId"]==str(sceneId)]
            items.sort(key=lambda s:(s.createdAt,str(s.id)))
            return Page[Execution](items=items[(page-1)*pageSize:page*pageSize],total=len(items),page=page,pageSize=pageSize)

    @app.get('/api/scene-executions/{id}',response_model=Execution)
    def execution(id:UUID):
        with current().uow() as repo:
            saved=repo.execution(str(id))
            if not saved:
                raise AppError(404,"NOT_FOUND","执行不存在")
            return Execution(**saved["execution"])

    @app.post('/api/scene-executions/{id}/cancel',response_model=Execution)
    def cancel(id:UUID,body:RequestId,request:Request):
        return current().scenes.cancel(str(id),str(body.requestId),request.state.identity.user.id)

    @app.post('/api/devices/{id}/resume-auto',response_model=ResumeResult)
    def resume(id:UUID,body:RequestId,request:Request):
        return current().strategy.resume(str(id),str(body.requestId),request.state.identity.user.id)
