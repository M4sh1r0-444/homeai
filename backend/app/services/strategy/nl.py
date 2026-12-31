import asyncio
import hashlib
import json
import secrets
from datetime import datetime, timedelta
from uuid import UUID, uuid4
from weakref import WeakValueDictionary

from pydantic import ValidationError

from app.core.errors import AppError
from app.core.ports.clock import UtcClock
from app.data.ports.home import HomeUnitOfWork
from app.models.home import CommandRequest
from app.models.planned import Intent, NLAccepted, NLExecution, NLPreview
from app.services.strategy.ai_permissions import PermissionDenied
from app.services.strategy.intents import Catalog, Refused, keyword, safe_text


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, default=str, allow_nan=False).encode()
    ).hexdigest()


def conflict(message="预览已失效或内容发生变化，请重新解析。"):
    return AppError(409, "CONDITION_BLOCKED", message)


def tokens(request_id, salt):
    # Reconstruct only on an identical parse retry. Neither request UUID nor token is persisted.
    return tuple(UUID(digest([kind, request_id, salt])[:32], version=4) for kind in ("parse", "confirm"))


def preview(body, record):
    pid, cid = tokens(body.requestId, record["salt"])
    plan = record["plan"]
    return NLPreview(
        parseId=pid,
        confirmationId=cid if plan["status"] == "needs_confirmation" else None,
        expiresAt=record["until"],
        parser=record["parser"],
        fallbackReason=record["fallbackReason"],
        intents=record["intents"],
        **{k: plan[k] for k in ("status", "reason", "actions", "candidates", "clarificationIndex")},
    )


def authorize(user):
    if user.role not in {"admin", "member"}:
        raise AppError(403, "FORBIDDEN", "无设备控制权限")


def prior(repo, body, user, operation):
    previous = repo.document("nl-request:" + digest(body.requestId))
    if previous:
        if previous["signature"] != digest([operation, user.id, body.model_dump(mode="json")]):
            raise AppError(409, "IDEMPOTENCY_CONFLICT", "请求号已用于其他用户或内容。")
        return previous["response"]


def remember(repo, body, user, operation, response):
    repo.put_document(
        "nl-request:" + digest(body.requestId),
        {"signature": digest([operation, user.id, body.model_dump(mode="json")]), "response": response},
    )


class Assistant:
    def __init__(self, uow: HomeUnitOfWork, manual, scenes, provider, config_service=None, permissions=None):
        self.provider = provider
        self.config_service = config_service
        self.permissions = permissions
        self.parse_locks = WeakValueDictionary()
        self.uow, self.manual, self.scenes = uow, manual, scenes
        self.clock = UtcClock()

    def load(self, repo, parse_id, user):
        key = "nl-preview:" + digest(parse_id)
        record = repo.document(key, lock=True)
        if not record or record["user"] != user.id:
            raise AppError(403, "FORBIDDEN", "预览不存在或不属于当前用户。")
        if record["used"] or datetime.fromisoformat(record["until"]) <= self.clock.now():
            raise conflict("预览已使用、取消或过期，请重新解析。")
        if record["hash"] != self.snapshot(record):
            raise conflict()
        return key, record

    @staticmethod
    def snapshot(record):
        return digest(
            {k: record[k] for k in ("user", "until", "intents", "choices", "plan", "confirmation", "input")}
        )

    def reserve(self, body, user):
        with self.uow() as repo:
            repo.document("simulator", lock=True)
            existing = prior(repo, body, user, "parse")
            if existing:
                return preview(body, repo.require_document(existing))
            key = "nl-rate:" + user.id
            now = self.clock.now().timestamp()
            hits = [v for v in (repo.document(key) or {}).get("hits", []) if v > now - 60]
            if len(hits) >= 10:
                raise AppError(
                    429,
                    "RATE_LIMITED",
                    "每分钟最多解析 10 次，请稍后再试。",
                    {"retryAfterSeconds": int(hits[0] + 60 - now) + 1},
                )
            repo.put_document(key, {"hits": hits + [now]})

    def context(self):
        with self.uow() as repo:
            catalog = Catalog(repo)
            return {
                "rooms": list(catalog.rooms.values()),
                "devices": [
                    {
                        "room": catalog.rooms.get(d.roomId),
                        "name": d.name,
                        "type": catalog.types[d.deviceTypeId].name,
                    }
                    for d in catalog.devices.values()
                ],
                "types": {
                    t.name: [
                        c.model_dump(exclude={"defaultValue"}, exclude_none=True)
                        for c in t.capabilities
                        if c.writable
                    ]
                    for t in catalog.types.values()
                },
                "scenes": [s.name for s in repo.scenes() if s.enabled],
            }

    async def parse(self, body, user):
        authorize(user)
        # The single worker shares one in-flight model call for simultaneous retries.
        async with self.parse_locks.setdefault(body.requestId, asyncio.Lock()):
            return await self.parse_once(body, user)

    async def parse_once(self, body, user):
        replay = await asyncio.to_thread(self.reserve, body, user)
        if replay:
            return replay
        output = fallback = refusal = None
        try:
            safe_text(body.text)
            if body.mode == "auto" and not body.clarification:
                if self.config_service and self.provider.transport is None:
                    active_provider, _ = await asyncio.to_thread(
                        self.config_service.resolve, user.id, self.provider
                    )
                else:
                    active_provider = self.provider
                fallback = active_provider.unavailable()
                if not fallback:
                    context = await asyncio.to_thread(self.context)
                    output, fallback = await active_provider.parse(body.text, context)
        except Refused as exc:
            refusal = str(exc)
        # Never hold the arbitration lock, a transaction or a DB connection over network I/O.
        return await asyncio.to_thread(self.finish, body, user, output, fallback, refusal)

    def finish(self, body, user, output, fallback, refusal):
        parser = "llm" if output else "keyword"
        with self.uow() as repo:
            repo.document("simulator", lock=True)
            existing = prior(repo, body, user, "parse")
            if existing:
                return preview(body, repo.require_document(existing))
            catalog = Catalog(repo)
            choices = {}
            intents = []
            fingerprint = digest([body.text, body.mode])
            try:
                if refusal:
                    raise Refused(refusal)
                if c := body.clarification:
                    key, old = self.load(repo, c.parseId, user)
                    plan = old["plan"]
                    selected = list(map(str, c.deviceIds))
                    if (
                        old["input"] != fingerprint
                        or plan["status"] != "needs_clarification"
                        or len(set(selected)) != len(selected)
                        or not set(selected) <= {d["id"] for d in plan["candidates"]}
                    ):
                        raise conflict("只能选择本轮列出的候选设备。")
                    choices = {**old["choices"], str(plan["clarificationIndex"]): selected}
                    intents = [Intent(**i) for i in old["intents"]]
                    parser, fallback = old["parser"], old["fallbackReason"]
                    repo.put_document(key, {**old, "used": True})
                else:
                    parsed = output or keyword(body.text, catalog.rooms.values())
                    intents = [i.dto() for i in parsed.intents]
                plan = catalog.expand(repo, self.scenes, intents, choices)
                if output:
                    checked = catalog.check_explicit_targets(body.text, intents)
                    if checked != intents:
                        intents = checked
                        plan = catalog.expand(repo, self.scenes, intents, choices)
                if self.permissions:
                    plan = self.permissions.check_nl_intents_in(repo, user, catalog, intents, plan)
            except PermissionDenied as exc:
                self.permissions.record_denial_in(repo, user, exc.blocked_ops, exc.reason, body.text)
                plan = dict(
                    status="rejected",
                    reason=exc.reason,
                    candidates=[],
                    actions=[],
                    clarificationIndex=None,
                )
                intents = []
            except (Refused, ValidationError) as exc:
                plan = dict(
                    status="rejected",
                    reason=str(exc) if isinstance(exc, Refused) else "指令格式无效。",
                    candidates=[],
                    actions=[],
                    clarificationIndex=None,
                )
                intents = []
            salt = secrets.token_hex(16)
            pid, cid = tokens(body.requestId, salt)
            key = "nl-preview:" + digest(pid)
            record = dict(
                user=user.id,
                input=fingerprint,
                salt=salt,
                parser=parser,
                fallbackReason=fallback,
                intents=[i.model_dump(mode="json") for i in intents],
                choices=choices,
                plan=plan,
                confirmation=digest(cid if plan["status"] == "needs_confirmation" else None),
                until=(self.clock.now() + timedelta(seconds=60)).isoformat(),
                used=False,
            )
            record["hash"] = self.snapshot(record)
            repo.put_document(key, record)
            remember(repo, body, user, "parse", key)
            return preview(body, record)

    def cancel(self, body, user):
        authorize(user)
        with self.uow() as repo:
            repo.document("simulator", lock=True)
            if prior(repo, body, user, "cancel"):
                return
            key, record = self.load(repo, body.parseId, user)
            repo.put_document(key, {**record, "used": True})
            remember(repo, body, user, "cancel", True)

    def execute(self, body, user):
        authorize(user)
        updates = []
        scene = None
        with self.uow() as repo:
            repo.document("simulator", lock=True)
            existing = prior(repo, body, user, "execute")
            if existing:
                return NLAccepted(**existing)
            key, record = self.load(repo, body.parseId, user)
            plan = record["plan"]
            if (
                plan["status"] not in {"ready", "needs_confirmation"}
                or digest(body.confirmationId) != record["confirmation"]
            ):
                raise conflict("预览不可执行或确认凭据不匹配。")
            for device_id in sorted(plan["stamps"]):
                repo.device(device_id, lock=True)
            try:
                catalog = Catalog(repo)
                intents_live = [Intent(**i) for i in record["intents"]]
                current = catalog.expand(repo, self.scenes, intents_live, record["choices"])
                if self.permissions:
                    current = self.permissions.check_nl_intents_in(
                        repo, user, catalog, intents_live, current
                    )
            except PermissionDenied as exc:
                denied_nl = exc
            except Refused as exc:
                raise conflict(str(exc) + " 请重新解析。") from None
            else:
                denied_nl = None
            if denied_nl is None:
                if digest(current) != digest(plan) or datetime.fromisoformat(record["until"]) <= self.clock.now():
                    raise conflict()
                execution_id = str(uuid4())
                ids = []
                if plan["sceneId"]:
                    scene, changed = self.scenes.admit_in(
                        repo, plan["sceneId"], str(uuid4()), user.id, self.scenes.clock.now()
                    )
                else:
                    for a in plan["actions"]:
                        device = repo.device(a["deviceId"], lock=True)
                        request = CommandRequest(
                            requestId=uuid4(), capability=a["capability"], value=a["value"]
                        )
                        command = self.manual.admit_in(
                            repo, device, request, user.id, digest(["nl", execution_id, a]), "nl"
                        )
                        ids.append(str(command.requestId))
                        updates.append((repo.device(a["deviceId"]), command))
                accepted = dict(executionId=execution_id, commandRequestIds=ids)
                repo.put_document(key, {**record, "used": True, "executionId": execution_id})
                repo.put_document(
                    "nl-exec:" + execution_id,
                    dict(user=user.id, ids=ids, scene=str(scene.id) if scene else None),
                )
                remember(repo, body, user, "execute", accepted)
        if denied_nl is not None:
            self.permissions.record_denial(
                user, denied_nl.blocked_ops, denied_nl.reason, "POST /api/nl/execute"
            )
            raise AppError(403, "FORBIDDEN", denied_nl.reason)
        if scene:
            self.scenes.publish(scene, changed)
        for update in updates:
            self.manual.publish(*update)
        return NLAccepted(**accepted)

    def execution(self, key, user):
        authorize(user)
        with self.uow() as repo:
            saved = repo.require_document("nl-exec:" + key)
            if saved["user"] != user.id:
                raise AppError(403, "FORBIDDEN", "仅本人可查看执行进度。")
            scene = repo.execution(saved["scene"])["execution"] if saved["scene"] else None
            ids = [rid for a in scene["actions"] for rid in a["commandRequestIds"]] if scene else saved["ids"]
            return NLExecution(
                executionId=key,
                commandRequestIds=ids,
                scene=scene,
                commands=[repo.command(rid).command for rid in ids],
            )
