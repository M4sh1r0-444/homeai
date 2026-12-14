import asyncio
import logging
import operator
from copy import deepcopy
from datetime import datetime, timedelta
from uuid import uuid4

from app.core.errors import AppError, DependencyError
from app.core.ports.clock import UtcClock
from app.data.ports.home import HomeUnitOfWork
from app.models.planned import Execution, Scene
from app.services.strategy.environment import binding_valid, version_check

TERMINAL = {"success", "failed", "timeout", "skipped", "cancelled"}
OPS = {"lt": operator.lt, "lte": operator.le, "gt": operator.gt, "gte": operator.ge, "eq": operator.eq}


class SceneStrategy:
    def __init__(self, uow: HomeUnitOfWork, control, environment, bus, clock=None):
        self.uow, self.control, self.environment, self.bus = uow, control, environment, bus
        self.clock = clock or UtcClock()
        self.task = None
        self.running = False

    async def start(self):
        self.running = True
        self.queue = self.bus.subscribe_internal("action.due")
        self.task = asyncio.create_task(self._loop())

    async def stop(self):
        self.running = False
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
            self.bus.unsubscribe_internal("action.due", self.queue)

    async def _loop(self):
        last = 0
        while self.running:
            try:
                try:
                    key = await asyncio.wait_for(self.queue.get(), timeout=0.2)
                    await asyncio.to_thread(self.handle_due, key)
                except TimeoutError:
                    pass
                await asyncio.to_thread(self.reconcile)
                now = asyncio.get_running_loop().time()
                if now - last >= 1:
                    await asyncio.to_thread(self.controllers)
                    last = now
            except (AppError, DependencyError):
                logging.getLogger("homeai").warning("scene scheduler waiting for database/configuration")

    def validate(self, repo, body):
        ids = [a.id for a in body.actions]
        if len(set(ids)) != len(ids) or any(not key or len(key) > 64 for key in ids):
            raise AppError(422, "VALIDATION_ERROR", "动作ID须在场景内唯一且长度1～64")
        seen = set()
        bindings = repo.require_document("bindings")["rooms"]
        for action in body.actions:
            device = repo.device(str(action.deviceId))
            if device.archived:
                raise AppError(422, "VALIDATION_ERROR", "不能保存对归档设备的新引用")
            target = getattr(action, "capability", "thermal_comfort")
            key = (str(action.deviceId), target, action.delaySeconds)
            if key in seen:
                raise AppError(422, "VALIDATION_ERROR", "同设备、能力与延时存在重复动作")
            seen.add(key)
            if hasattr(action, "strategyRef"):
                b = next(
                    (b for b in bindings if b.get("hvac") and b["hvac"]["deviceId"] == str(device.id)), None
                )
                if not b or not binding_valid(repo, b):
                    raise AppError(422, "VALIDATION_ERROR", "温控动作需要有效的空调语义绑定")
            else:
                cap = next(
                    (
                        c
                        for c in repo.device_type(str(device.deviceTypeId)).capabilities
                        if c.key == action.capability
                    ),
                    None,
                )
                try:
                    if not cap or not cap.writable:
                        raise ValueError("not writable")
                    cap.check(action.value)
                except ValueError:
                    raise AppError(422, "VALIDATION_ERROR", "场景动作的能力、类型、范围或步长无效") from None
        room_ids = {r.id for r in repo.floorplan().rooms}
        for action in body.actions:
            if not hasattr(action, "strategyRef"):
                continue
            h = next(b["hvac"] for b in bindings if b.get("hvac") and b["hvac"]["deviceId"] == str(action.deviceId))
            if any(hasattr(other, "capability") and other.deviceId == action.deviceId
                   and other.delaySeconds == action.delaySeconds
                   and other.capability in {h["powerKey"], h["modeKey"], h["targetKey"]}
                   for other in body.actions):
                raise AppError(422, "VALIDATION_ERROR", "同设备同到期时刻的温控引用与显式互斥能力冲突")
        if any(c.roomId not in room_ids for c in body.conditions.all):
            raise AppError(422, "VALIDATION_ERROR", "条件房间不存在")

    def save(self, body, user_id, scene_id=None):
        with self.uow() as repo:
            repo.document("simulator", lock=True)
            self.validate(repo, body)
            old = repo.scene(scene_id) if scene_id else None
            if scene_id and not old:
                raise AppError(404, "NOT_FOUND", "场景不存在")
            if old:
                version_check({"version": old.version}, body.expectedVersion)
                if body.mode != old.mode:
                    raise AppError(422, "VALIDATION_ERROR", "场景mode创建后不可改变")
            elif body.mode != "custom":
                raise AppError(422, "VALIDATION_ERROR", "只能新增自定义场景，内置模式由持久配置初始化")
            values = body.model_dump(exclude={"expectedVersion"})
            result = Scene(**values, id=scene_id or uuid4(), version=old.version + 1 if old else 1)
            repo.persist_scene(result)
            repo.audit_automation("scene.save", user_id, self.clock.now())
        return result

    def delete(self, scene_id, expected, user_id):
        with self.uow() as repo:
            repo.document("simulator", lock=True)
            scene = repo.scene(scene_id)
            if not scene:
                raise AppError(404, "NOT_FOUND", "场景不存在")
            version_check({"version": scene.version}, expected)
            if scene.mode != "custom":
                raise AppError(409, "CONDITION_BLOCKED", "内置场景不可删除")
            repo.archive_scene(scene_id)
            repo.audit_automation("scene.archive", user_id, self.clock.now())

    def condition_reason(self, repo, scene):
        env = self.environment.latest_in(repo)
        rooms = {str(room.roomId): room for room in env.rooms}
        if scene["mode"] == "away":
            room_ids = {str(r.id) for r in repo.floorplan().rooms}
            if not room_ids or any(key not in rooms or not rooms[key].presence.valid for key in room_ids):
                return "away_presence_unknown"
            if any(rooms[key].presence.value for key in room_ids):
                return "away_someone_home"
        for condition in scene["conditions"]["all"]:
            room = rooms.get(condition["roomId"])
            if not room:
                return "condition_sensor_missing"
            metric = "presence" if condition["kind"] == "presence" else condition["metric"]
            reading = getattr(room, metric)
            if not reading.valid:
                return "condition_sensor_invalid"
            if condition["kind"] == "presence":
                matched = reading.value is condition["equals"]
            else:
                matched = OPS[condition["op"]](reading.value, condition["value"])
            if not matched:
                return "condition_not_met"
        return None

    def execute(self, scene_id, request_id, user_id):
        now = self.clock.now()
        with self.uow() as repo:
            repo.document("simulator", lock=True)
            old = repo.execution_request(request_id)
            if old:
                if old["userId"] != user_id or old["execution"]["sceneId"] != scene_id:
                    raise AppError(409, "IDEMPOTENCY_CONFLICT", "请求号对应其他用户或场景")
                return Execution(**old["execution"])
            if repo.command(request_id) or repo.document("cancel:" + request_id):
                raise AppError(409, "IDEMPOTENCY_CONFLICT", "请求号已被使用")
            result, updated = self.admit_in(repo, scene_id, request_id, user_id, now)
        self.publish(result, updated)
        return result

    def admit_in(self, repo, scene_id, request_id, user_id, now):
        scene = repo.scene(scene_id)
        if not scene:
            raise AppError(404, "NOT_FOUND", "场景不存在")
        if not scene.enabled:
            raise AppError(409, "CONDITION_BLOCKED", "场景已禁用")
        definition = scene.model_dump(mode="json")
        reason = self.condition_reason(repo, definition)
        if reason:
            raise AppError(409, "CONDITION_BLOCKED", "场景条件不满足：" + reason)
        execution_id = str(uuid4())
        counter = repo.document("scene-acceptance") or {"value": 0}
        counter["value"] += 1
        repo.put_document("scene-acceptance", counter)
        grants = {}
        for device_id in sorted({str(a.deviceId) for a in scene.actions}):
            device = repo.device(device_id, lock=True)
            lease = repo.lease_info(device_id)
            active = lease and datetime.fromisoformat(lease["expiresAt"]) > now
            reason = (
                "device_archived"
                if device.archived
                else "device_offline"
                if not device.online or device.stale
                else "manual_override"
                if active and lease["source"] == "manual"
                else None
            )
            if reason:
                grants[device_id] = {"reason": reason, "fences": {}}
                continue
            caps = [c.key for c in repo.device_type(str(device.deviceTypeId)).capabilities if c.writable]
            fences = repo.advance_fences(device_id, caps)
            expires = now + timedelta(seconds=scene.leaseSeconds)
            repo.write_lease(device_id, "scene", execution_id, expires)
            grants[device_id] = {"reason": None, "fences": fences, "expiresAt": expires.isoformat()}
        actions = []
        for index, action in enumerate(scene.actions):
            grant = grants[str(action.deviceId)]
            due = now + timedelta(seconds=action.delaySeconds)
            status = "skipped" if grant["reason"] else "pending"
            actions.append(
                {
                    "actionId": action.id,
                    "dueAt": due.isoformat(),
                    "status": status,
                    "commandRequestIds": [],
                    "reason": grant["reason"],
                    "deviceId": str(action.deviceId),
                    "capability": getattr(action, "capability", None),
                    "value": getattr(action, "value", None),
                    "strategyRef": getattr(action, "strategyRef", None),
                    "configVersion": repo.require_document("settings")["version"],
                }
            )
        execution = {
            "id": execution_id,
            "requestId": request_id,
            "sceneId": scene_id,
            "sceneVersion": scene.version,
            "configVersion": repo.require_document("settings")["version"],
            "status": "pending",
            "version": 1,
            "createdAt": now.isoformat(),
            "finishedAt": None,
            "actions": actions,
            "summary": {k: 0 for k in ("success", "failed", "timeout", "skipped", "cancelled")},
        }
        saved = {
            "execution": execution,
            "scene": definition,
            "userId": user_id,
            "cancelled": False,
            "acceptSequence": counter["value"],
        }
        repo.persist_execution(saved)
        for index, action in enumerate(scene.actions):
            dto = actions[index]
            repo.persist_schedule(
                {
                    "id": str(uuid4()),
                    "executionId": execution_id,
                    "actionId": action.id,
                    "dueAt": dto["dueAt"],
                    "status": dto["status"],
                    "plan": {
                        **action.model_dump(mode="json"),
                        **grants[str(action.deviceId)],
                        "index": index,
                        "userId": user_id,
                        "reason": dto["reason"],
                        "commandRequestIds": [],
                    },
                }
            )
        self._aggregate(repo, saved)
        result = Execution(**saved["execution"])
        updated = [repo.device(key) for key, grant in grants.items() if not grant["reason"]]
        return result, updated

    def publish(self, result, updated):
        for device in updated:
            self.bus.publish("device.updated", device)
        self.bus.publish("scene.updated", result)

    def handle_due(self, action_id):
        now = self.clock.now()
        with self.uow() as repo:
            repo.document("simulator", lock=True)
            action = repo.scheduled(action_id)
            if action["status"] != "pending" or datetime.fromisoformat(action["dueAt"]) > now:
                return
            plan = action["plan"]
            saved = repo.execution(action["executionId"])
            # Persistent dueAt + config order, including equal-due actions, serializes one device.
            for other in repo.schedules(["pending", "sent"]):
                if other["id"] == action_id or other["plan"].get("deviceId") != plan["deviceId"]:
                    continue
                if other["executionId"] == action["executionId"] and (
                    other["dueAt"],
                    other["plan"]["index"],
                ) < (action["dueAt"], plan["index"]):
                    return
            reason = (
                "expired" if (now - datetime.fromisoformat(action["dueAt"])).total_seconds() > 60 else None
            )
            device = repo.device(plan["deviceId"], lock=True)
            lease = repo.lease_info(plan["deviceId"])
            if not reason and any(
                repo.current_fence(plan["deviceId"], cap) != fence for cap, fence in plan["fences"].items()
            ):
                reason = "superseded"
            if (
                not reason
                and lease
                and datetime.fromisoformat(lease["expiresAt"]) > now
                and lease["ownerId"] != action["executionId"]
            ):
                reason = "manual_override" if lease["source"] == "manual" else "superseded"
            reason = reason or (
                "device_archived"
                if device.archived
                else "device_offline"
                if not device.online or device.stale
                else None
            )
            reason = reason or self.condition_reason(repo, saved["scene"])
            if not reason and (not lease or datetime.fromisoformat(lease["expiresAt"]) <= now):
                reason = "lease_expired"
            if reason:
                action["status"], plan["reason"] = "skipped", reason
            else:
                expires = datetime.fromisoformat(lease["expiresAt"])
                plan["expiresAt"] = expires.isoformat()
                if "strategyRef" in plan:
                    binding = next(
                        (
                            b
                            for b in repo.require_document("bindings")["rooms"]
                            if b.get("hvac") and b["hvac"]["deviceId"] == plan["deviceId"]
                        ),
                        None,
                    )
                    decision = (
                        self.environment.thermal_in(repo, binding, action["executionId"])
                        if binding
                        else {"reason": "binding_invalid", "actions": []}
                    )
                    plan["configVersion"] = repo.require_document("settings")["version"]
                    if decision.get("valid") is not True:
                        action["status"], plan["reason"] = "skipped", decision["reason"]
                    else:
                        controller_id = str(uuid4())
                        repo.put_document(
                            "controller:" + controller_id,
                            {
                                "id": controller_id,
                                "deviceId": plan["deviceId"],
                                "executionId": action["executionId"],
                                "ownerId": action["executionId"],
                                "expiresAt": expires.isoformat(),
                                "fences": plan["fences"],
                                "binding": binding,
                                "userId": saved["userId"],
                                "status": "active",
                                "reason": None,
                            },
                        )
                        plan["controllerId"] = controller_id
                        self._apply(repo, action, decision["actions"], decision["reason"])
                        repo.record_decision(plan["deviceId"], decision)
                else:
                    self._apply(repo, action, [(plan["capability"], plan["value"])], "literal")
            repo.persist_schedule(action)
            event = self._aggregate(repo, saved)
        if event:
            self.bus.publish("scene.updated", event)

    def _apply(self, repo, action, actions, reason):
        plan = action["plan"]
        if not actions:
            action["status"], plan["reason"] = "success", reason
            return
        group_id = self.control.enqueue_group(
            repo,
            plan["deviceId"],
            actions,
            plan["userId"],
            "scene",
            plan["fences"],
            self.clock.now(),
            action["executionId"],
        )
        group = repo.require_document("group:" + group_id)
        group["expiresAt"] = plan["expiresAt"]
        repo.put_document("group:" + group_id, group)
        plan["groupId"], plan["reason"] = group_id, reason
        action["status"] = "sent"

    def _aggregate(self, repo, saved):
        execution = saved["execution"]
        schedules = [
            a
            for a in repo.schedules(list(TERMINAL | {"pending", "sent"}))
            if a["executionId"] == execution["id"]
        ]
        by_id = {a["actionId"]: a for a in schedules}
        previous = deepcopy(execution)
        for item in execution["actions"]:
            if item["actionId"] in by_id:
                action = by_id[item["actionId"]]
                item.update(
                    status=action["status"],
                    reason=action["plan"].get("reason"),
                    commandRequestIds=action["plan"].get("commandRequestIds", []),
                    configVersion=action["plan"].get("configVersion", execution["configVersion"]),
                )
        counts = {k: sum(a["status"] == k for a in execution["actions"]) for k in TERMINAL}
        execution["summary"] = counts
        if any(a["status"] in {"pending", "sent"} for a in execution["actions"]):
            execution["status"] = "running"
        else:
            execution["status"] = (
                "cancelled"
                if saved["cancelled"] and counts["cancelled"]
                else "success"
                if counts["success"] == len(execution["actions"])
                else "partial"
                if counts["success"]
                else "failed"
            )
            execution["finishedAt"] = execution["finishedAt"] or self.clock.now().isoformat()
        if execution != previous:
            execution["version"] += 1
            repo.persist_execution(saved)
            return Execution(**execution)
        return None

    def reconcile(self):
        events = []
        updates = {}
        with self.uow() as repo:
            repo.document("simulator", lock=True)
            for action in repo.schedules(["sent"]):
                group = repo.require_document("group:" + action["plan"]["groupId"])
                plan = action["plan"]
                plan["commandRequestIds"] = [
                    step["requestId"] for step in group["steps"] if repo.command(step["requestId"])
                ]
                if group["status"] in TERMINAL:
                    action["status"], plan["reason"] = (
                        group["status"],
                        group.get("reason") or plan.get("reason"),
                    )
                    if group["status"] == "success" and plan["delaySeconds"] > 0:
                        saved = repo.execution(action["executionId"])
                        lease = repo.lease_info(plan["deviceId"])
                        if lease and lease["ownerId"] == action["executionId"]:
                            expires = max(
                                datetime.fromisoformat(lease["expiresAt"]),
                                self.clock.now() + timedelta(seconds=saved["scene"]["leaseSeconds"]),
                            )
                            repo.write_lease(plan["deviceId"], "scene", action["executionId"], expires)
                            updates[plan["deviceId"]] = repo.device(plan["deviceId"])
                            for key, c in repo.documents("controller:"):
                                if (
                                    c["ownerId"] == action["executionId"]
                                    and c["deviceId"] == plan["deviceId"]
                                    and c["status"] == "active"
                                ):
                                    c["expiresAt"] = expires.isoformat()
                                    repo.put_document(key, c)
                repo.persist_schedule(action)
            for saved in repo.executions():
                if saved["execution"]["status"] in {"pending", "running"}:
                    event = self._aggregate(repo, saved)
                    if event:
                        events.append(event)
        for device in updates.values():
            self.bus.publish("device.updated", device)
        for event in events:
            self.bus.publish("scene.updated", event)

    def cancel(self, execution_id, request_id, user_id):
        with self.uow() as repo:
            repo.document("simulator", lock=True)
            old = repo.document("cancel:" + request_id)
            if old and (old["executionId"] != execution_id or old["userId"] != user_id):
                raise AppError(409, "IDEMPOTENCY_CONFLICT", "取消请求号对应其他执行或用户")
            saved = repo.execution(execution_id)
            if not saved:
                raise AppError(404, "NOT_FOUND", "执行不存在")
            if saved["userId"] != user_id:
                raise AppError(403, "FORBIDDEN", "只能取消自己触发的执行")
            if not old:
                if repo.execution_request(request_id) or repo.command(request_id):
                    raise AppError(409, "IDEMPOTENCY_CONFLICT", "请求号已被使用")
                repo.put_document("cancel:" + request_id, {"executionId": execution_id, "userId": user_id})
                saved["cancelled"] = True
                for action in repo.schedules(["pending", "sent"]):
                    if action["executionId"] != execution_id:
                        continue
                    if action["status"] == "pending":
                        action["status"], action["plan"]["reason"] = "cancelled", "user_cancelled"
                    else:
                        group = repo.require_document("group:" + action["plan"]["groupId"])
                        # A group may contain a sent step followed by unsent dependent steps.
                        unsent = [
                            s
                            for s in group["steps"]
                            if not repo.command(s["requestId"])
                            or repo.command(s["requestId"]).command.status == "pending"
                        ]
                        if unsent:
                            group["cancelRequested"] = True
                            repo.put_document("group:" + group["id"], group)
                    repo.persist_schedule(action)
                # Cancellation releases only this execution's controllers and invalidates future output.
                for key, controller in repo.documents("controller:"):
                    if controller["executionId"] == execution_id and controller["status"] == "active":
                        controller.update(status="stopped", reason="cancelled")
                        repo.put_document(key, controller)
                for key, group in repo.documents("group:"):
                    if group.get("ownerId") == execution_id and group["status"] in {"pending", "sent"}:
                        group["cancelRequested"] = True
                        repo.put_document(key, group)
                repo.persist_execution(saved)
                self._aggregate(repo, saved)
            result = Execution(**saved["execution"])
        self.bus.publish("scene.updated", result)
        return result

    def controllers(self):
        now = self.clock.now()
        with self.uow() as repo:
            sim = repo.document("simulator", lock=True)
            for key, controller in repo.documents("controller:"):
                if controller["status"] != "active":
                    continue
                device = repo.device(controller["deviceId"], lock=True)
                lease = repo.lease_info(controller["deviceId"])
                reason = (
                    "device_archived"
                    if device.archived
                    else "lease_expired"
                    if datetime.fromisoformat(controller["expiresAt"]) <= now
                    else "superseded"
                    if not lease or lease["ownerId"] != controller["ownerId"]
                    else None
                )
                if not reason and any(
                    repo.current_fence(controller["deviceId"], cap) != fence
                    for cap, fence in controller["fences"].items()
                ):
                    reason = "superseded"
                if not reason and not binding_valid(repo, controller["binding"]):
                    reason = "binding_invalid"
                if not reason and controller["binding"] not in repo.require_document("bindings")["rooms"]:
                    reason = "binding_changed"
                if reason:
                    controller.update(status="stopped", reason=reason)
                    repo.put_document(key, controller)
                    continue
                if sim["paused"]:
                    continue
                saved = repo.execution(controller["executionId"])
                if self.condition_reason(repo, saved["scene"]):
                    continue
                busy = any(
                    g["deviceId"] == controller["deviceId"] and g["status"] in {"pending", "sent"}
                    for _, g in repo.documents("group:")
                )
                if busy:
                    continue
                decision = self.environment.thermal_in(repo, controller["binding"], controller["ownerId"])
                if decision["actions"]:
                    group_id = self.control.enqueue_group(
                        repo,
                        controller["deviceId"],
                        decision["actions"],
                        controller["userId"],
                        "scene",
                        controller["fences"],
                        now,
                        controller["ownerId"],
                    )
                    group = repo.require_document("group:" + group_id)
                    group["expiresAt"] = controller["expiresAt"]
                    repo.put_document("group:" + group_id, group)
                repo.record_decision(controller["deviceId"], decision)
