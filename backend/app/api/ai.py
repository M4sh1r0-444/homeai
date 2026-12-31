from typing import Literal
from uuid import uuid4

from fastapi import Query, Request, Response

from app.core.errors import AppError
from app.models.ai import (
    AICancelRequest,
    AIConfigState,
    AIConfigTest,
    AIConfigTestResult,
    AIConfigWrite,
    AIExecuteRequest,
    AIExecuteResult,
    AIPermissionsState,
    AIPermissionsWrite,
    AIPlanPreview,
    AIPlanRequest,
)
from app.models.home import SpaceInput
from app.models.planned import SceneInput, SceneUpdate


def install_ai(app, runtime):
    def current():
        if runtime is None:
            raise AppError(501, "NOT_IMPLEMENTED", "未装配 AI 助手服务")
        return runtime

    @app.get("/api/ai/config", response_model=AIConfigState)
    def ai_config(request: Request):
        return current().ai_config.state(request.state.identity.user)

    @app.put("/api/ai/config", response_model=AIConfigState)
    def save_ai_config(body: AIConfigWrite, request: Request):
        return current().ai_config.save(body, request.state.identity.user)

    @app.delete("/api/ai/config", response_model=AIConfigState)
    def clear_ai_config(request: Request, scope: Literal["personal", "global"] = Query("personal")):
        return current().ai_config.clear(scope, request.state.identity.user)

    @app.post("/api/ai/config/test", response_model=AIConfigTestResult)
    async def test_ai_config(body: AIConfigTest, request: Request):
        return await current().ai_config.test(body, request.state.identity.user)

    @app.get("/api/ai/permissions", response_model=AIPermissionsState)
    def ai_permissions(request: Request):
        return current().ai_permissions.state(request.state.identity.user)

    @app.put("/api/ai/permissions", response_model=AIPermissionsState)
    def save_ai_permissions(body: AIPermissionsWrite, request: Request):
        return current().ai_permissions.update(body, request.state.identity.user)

    @app.delete("/api/ai/permissions/audit", response_model=AIPermissionsState)
    def clear_ai_permission_audit(request: Request):
        return current().ai_permissions.clear_audit(request.state.identity.user)

    @app.post("/api/ai/plan", response_model=AIPlanPreview)
    async def plan_ai(body: AIPlanRequest, request: Request):
        return await current().ai_planner.plan(body, request.state.identity.user)

    @app.post("/api/ai/cancel", status_code=204)
    def cancel_ai(body: AICancelRequest, request: Request):
        current().ai_planner.cancel(body, request.state.identity.user)
        return Response(status_code=204)

    @app.post("/api/ai/execute", response_model=AIExecuteResult)
    def execute_ai(body: AIExecuteRequest, request: Request):
        rt = current()
        user = request.state.identity.user
        replay, key, record = rt.ai_planner.prepare_execute(body, user)
        if replay is not None:
            return AIExecuteResult(**replay)

        plan = record["plan"]
        has_mutations = bool(
            plan["spaceChange"]
            or plan["sceneDrafts"]
            or plan.get("sceneUpdates")
            or plan.get("sceneDeletes")
        )
        if not has_mutations:
            return AIExecuteResult(**rt.ai_planner.execute_control_only(body, user, key, record))

        execution_id = str(uuid4())
        floorplan_version = None
        added_rooms = []
        added_furniture = []
        moved_count = 0
        wall_count = 0
        resized_count = 0
        created_device_ids = []
        created_scenes = []
        updated_scenes = []
        deleted_scene_names = []
        parts = []

        if plan["spaceChange"]:
            sc = plan["spaceChange"]
            planned_doc = SpaceInput(**plan["plannedDocument"])
            fp_result = rt.floorplan.save(sc["baseVersion"], planned_doc, user.id)
            floorplan_version = fp_result.document.version
            new_room_ids = {item["room"]["id"] for item in sc["roomsAdded"]}
            new_obj_ids = {item["object"]["id"] for item in sc["furnitureAdded"]}
            added_rooms = [r for r in fp_result.document.rooms if str(r.id) in new_room_ids]
            added_furniture = [f for f in fp_result.furniture if str(f.id) in new_obj_ids]
            moved_count = len(sc.get("furnitureMoved", []))
            wall_count = len(sc.get("wallsUpdated", []))
            resized_count = len(sc.get("roomsResized", []))
            created_device_ids = list(fp_result.devicesCreated)
            if added_rooms:
                parts.append(f"新增 {len(added_rooms)} 个房间")
            if resized_count:
                parts.append(f"调整 {resized_count} 个房间尺寸")
            if wall_count:
                parts.append(f"调整 {wall_count} 段墙体")
            if moved_count:
                parts.append(f"移动/旋转 {moved_count} 件家具")
            if added_furniture:
                suffix = f"（自动创建 {len(created_device_ids)} 台设备）" if created_device_ids else ""
                parts.append(f"新增 {len(added_furniture)} 件家具{suffix}")

        if plan.get("sceneDeletes"):
            for dl in plan["sceneDeletes"]:
                rt.scenes.delete(str(dl["sceneId"]), dl["expectedVersion"], user.id)
                deleted_scene_names.append(dl["name"])
            parts.append("删除场景：" + "、".join(deleted_scene_names))

        if plan.get("sceneUpdates"):
            for upd in plan["sceneUpdates"]:
                scene = rt.scenes.save(SceneUpdate(**upd["scene"]), user.id, str(upd["sceneId"]))
                updated_scenes.append(scene)
            parts.append("更新场景：" + "、".join(s.name for s in updated_scenes))

        if plan["sceneDrafts"]:
            for draft in plan["sceneDrafts"]:
                scene = rt.scenes.save(SceneInput(**draft["scene"]), user.id)
                created_scenes.append(scene)
            parts.append("创建场景：" + "、".join(s.name for s in created_scenes))

        cmd_ids, scene_exec = rt.ai_planner.execute_control_part(execution_id, record, user)
        if cmd_ids:
            parts.append(f"已下发 {len(cmd_ids)} 条控制指令")
        elif scene_exec:
            parts.append("已触发场景执行")

        result = AIExecuteResult(
            executionId=execution_id,
            commandRequestIds=cmd_ids,
            sceneExecution=scene_exec,
            createdScenes=created_scenes,
            updatedScenes=updated_scenes,
            deletedSceneNames=deleted_scene_names,
            floorplanVersion=floorplan_version,
            addedRooms=added_rooms,
            addedFurniture=added_furniture,
            movedFurnitureCount=moved_count,
            updatedWallCount=wall_count,
            resizedRoomCount=resized_count,
            createdDeviceIds=created_device_ids,
            summary="；".join(parts) + "。" if parts else "执行完成。",
        )
        rt.ai_planner.finalize_execute(body, user, key, result.model_dump(mode="json"))
        return result
