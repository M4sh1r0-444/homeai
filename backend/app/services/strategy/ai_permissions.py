"""Role-based permission control and interception audit for the Home Assistant.

Hard security invariants (from docs/01):
- admin always has full assistant permissions.
- Scene CRUD (create/update/delete), space/wall/furniture mutations, global model config,
  and permission management are strictly admin-only and can never be delegated to member.
- Admin can dynamically configure member's delegable assistant permissions:
  controlDevice, runScene, personalModelConfig, and allowedRoomIds.
- Every blocked member attempt is intercepted in backend strategy/config/execution layers
  and persisted to an audit trail without storing secrets.
"""

import re
from datetime import UTC, datetime
from uuid import UUID, uuid4

from pydantic import ValidationError

from app.core.errors import AppError, DependencyError
from app.data.ports.home import HomeUnitOfWork
from app.models.ai import (
    AIMemberPolicy,
    AIPermissionAuditEntry,
    AIPermissionsState,
    AIPermissionsWrite,
    AIRoleCapabilityItem,
)
from app.services.strategy.environment import version_check

POLICY_KEY = "ai-permissions"
AUDIT_KEY = "ai-permission-audit"
MAX_AUDIT_ENTRIES = 50

ADMIN_ONLY_OPS = {
    "create_scene",
    "update_scene",
    "delete_scene",
    "add_room",
    "resize_room",
    "update_wall",
    "add_furniture",
    "move_furniture",
}
ALL_OPS = [
    "control_device",
    "run_scene",
    "create_scene",
    "update_scene",
    "delete_scene",
    "add_room",
    "resize_room",
    "update_wall",
    "add_furniture",
    "move_furniture",
]
OP_LABELS = {
    "control_device": "控制设备",
    "run_scene": "执行场景",
    "create_scene": "创建场景",
    "update_scene": "编辑场景",
    "delete_scene": "删除场景",
    "add_room": "新增房间",
    "resize_room": "调整房间尺寸",
    "update_wall": "调整墙体",
    "add_furniture": "新增家具",
    "move_furniture": "移动家具",
    "room_scope": "跨房间控制",
    "manage_personal_model": "配置个人模型 Key",
    "manage_global_model": "配置全局大模型",
    "manage_permissions": "管理助手权限",
}

_ADMIN_TEXT_PATTERNS = [
    (
        "update_scene",
        re.compile(r"(?:编辑|修改|改名|重命名|禁用|停用|启用|调整).*(?:场景|模式)"),
    ),
    (
        "create_scene",
        re.compile(r"(?:创建|新建|生成|添加).*(?:场景|模式)"),
    ),
    (
        "delete_scene",
        re.compile(r"(?:删除|移除|去掉).*(?:场景|模式)"),
    ),
    (
        "move_furniture",
        re.compile(r"(?:调整|优化|重排|移动|旋转|挪动|摆放).*(?:布局|家具|沙发|墙体|墙壁|房间)"),
    ),
    (
        "add_room",
        re.compile(r"(?:新增|增加|添加|新建|扩建|删除|移除).*(?:房间|书房|卧室|厨房|阳台|卫生间|墙体|墙壁|家具)"),
    ),
]


class PermissionDenied(Exception):
    def __init__(self, blocked_ops: list[str], reason: str):
        super().__init__(reason)
        self.blocked_ops = list(dict.fromkeys(blocked_ops))
        self.reason = reason


class AIPermissionService:
    def __init__(self, uow: HomeUnitOfWork):
        self.uow = uow

    def _raw_policy_in(self, repo) -> tuple[int, AIMemberPolicy, str | None, str | None]:
        doc = repo.document(POLICY_KEY)
        if not doc:
            return 1, AIMemberPolicy(), None, None
        return (
            int(doc.get("policyVersion") or doc.get("version", 1)),
            AIMemberPolicy(**(doc.get("memberPolicy") or {})),
            doc.get("updatedAt"),
            doc.get("updatedBy"),
        )

    def policy_in(self, repo) -> AIMemberPolicy:
        _, policy, _, _ = self._raw_policy_in(repo)
        return policy

    def allowed_operations_in(self, repo, user) -> list[str]:
        if user.role == "admin":
            return list(ALL_OPS)
        if user.role != "member":
            return []
        policy = self.policy_in(repo)
        ops = []
        if policy.controlDevice:
            ops.append("control_device")
        if policy.runScene:
            ops.append("run_scene")
        return ops

    def allowed_room_ids_in(self, repo, user) -> list[UUID]:
        if user.role == "admin":
            return []
        return list(self.policy_in(repo).allowedRoomIds)

    def can_manage_personal_in(self, repo, user) -> bool:
        if user.role == "admin":
            return True
        if user.role != "member":
            return False
        return bool(self.policy_in(repo).personalModelConfig)

    def _capabilities(self, policy: AIMemberPolicy) -> list[AIRoleCapabilityItem]:
        return [
            AIRoleCapabilityItem(
                key="control_device",
                label="控制设备",
                description="通过自然语言开关设备、调温、调光、控制窗帘",
                adminAllowed=True,
                memberAllowed=policy.controlDevice,
                configurable=True,
            ),
            AIRoleCapabilityItem(
                key="run_scene",
                label="执行已有场景",
                description="触发回家、睡眠、离家及已启用的自定义场景",
                adminAllowed=True,
                memberAllowed=policy.runScene,
                configurable=True,
            ),
            AIRoleCapabilityItem(
                key="manage_personal_model",
                label="配置个人模型 Key",
                description="自行填写或清除个人大模型接口与 API Key",
                adminAllowed=True,
                memberAllowed=policy.personalModelConfig,
                configurable=True,
            ),
            AIRoleCapabilityItem(
                key="manage_scenes",
                label="创建 / 编辑 / 删除场景",
                description="通过助手新建、修改或删除场景定义（硬性仅管理员）",
                adminAllowed=True,
                memberAllowed=False,
                configurable=False,
            ),
            AIRoleCapabilityItem(
                key="manage_space",
                label="修改空间、墙体与家具布局",
                description="新增房间、调整尺寸与墙体、增删移动家具（硬性仅管理员）",
                adminAllowed=True,
                memberAllowed=False,
                configurable=False,
            ),
            AIRoleCapabilityItem(
                key="manage_global_model",
                label="配置全局大模型",
                description="设置全家庭共享的默认大模型接口与密钥（硬性仅管理员）",
                adminAllowed=True,
                memberAllowed=False,
                configurable=False,
            ),
            AIRoleCapabilityItem(
                key="manage_permissions",
                label="管理家庭助手权限",
                description="修改成员授权策略与管理越权拦截审计记录（硬性仅管理员）",
                adminAllowed=True,
                memberAllowed=False,
                configurable=False,
            ),
        ]

    def _audit_entries_in(self, repo, user) -> list[AIPermissionAuditEntry]:
        doc = repo.document(AUDIT_KEY) or {}
        items = []
        for raw in doc.get("items", []):
            try:
                entry = AIPermissionAuditEntry(**raw)
            except (ValidationError, TypeError, KeyError):
                continue
            if user.role == "admin" or entry.userId == user.id:
                items.append(entry)
        return items

    def state(self, user) -> AIPermissionsState:
        if user.role not in {"admin", "member"}:
            raise AppError(403, "FORBIDDEN", "无权查看家庭助手权限配置")
        with self.uow() as repo:
            version, policy, updated_at, updated_by = self._raw_policy_in(repo)
            rooms = repo.floorplan().rooms
            room_ids = {r.id for r in rooms}
            valid_allowed = [rid for rid in policy.allowedRoomIds if rid in room_ids]
            effective_policy = policy.model_copy(update={"allowedRoomIds": valid_allowed})
            effective_ops = self.allowed_operations_in(repo, user)
            audits = self._audit_entries_in(repo, user)
        return AIPermissionsState(
            version=version,
            updatedAt=updated_at,
            updatedBy=updated_by,
            canManage=user.role == "admin",
            currentRole=user.role,
            memberPolicy=effective_policy,
            capabilities=self._capabilities(effective_policy),
            effectiveAllowedOperations=effective_ops,
            effectiveAllowedRoomIds=[] if user.role == "admin" else valid_allowed,
            auditLogs=audits,
        )

    def update(self, body: AIPermissionsWrite, user) -> AIPermissionsState:
        if user.role != "admin":
            self.record_denial(
                user,
                ["manage_permissions"],
                "仅管理员可修改家庭助手权限策略",
                "PUT /api/ai/permissions",
            )
            raise AppError(403, "FORBIDDEN", "仅管理员可修改家庭助手权限策略")
        with self.uow() as repo:
            repo.document("simulator", lock=True)
            version, _, _, _ = self._raw_policy_in(repo)
            version_check({"version": version}, body.expectedVersion)
            rooms = repo.floorplan().rooms
            valid_room_ids = {r.id for r in rooms}
            deduped_rooms = list(dict.fromkeys(body.memberPolicy.allowedRoomIds))
            unknown = [str(rid) for rid in deduped_rooms if rid not in valid_room_ids]
            if unknown:
                raise AppError(
                    422,
                    "VALIDATION_ERROR",
                    "授权房间列表中包含不存在的房间，请刷新后重试。",
                    {"fields": [{"path": "memberPolicy.allowedRoomIds", "message": "房间不存在"}]},
                )
            cleaned = body.memberPolicy.model_copy(update={"allowedRoomIds": deduped_rooms})
            now = datetime.now(UTC)
            repo.put_document(
                POLICY_KEY,
                {
                    "policyVersion": version + 1,
                    "memberPolicy": cleaned.model_dump(mode="json"),
                    "updatedAt": now.isoformat(),
                    "updatedBy": user.username,
                },
            )
            repo.audit_automation("ai.permissions.save", user.id, now)
        return self.state(user)

    def clear_audit(self, user) -> AIPermissionsState:
        if user.role != "admin":
            self.record_denial(
                user,
                ["manage_permissions"],
                "仅管理员可清空家庭助手权限拦截记录",
                "DELETE /api/ai/permissions/audit",
            )
            raise AppError(403, "FORBIDDEN", "仅管理员可清空家庭助手权限拦截记录")
        with self.uow() as repo:
            repo.document("simulator", lock=True)
            repo.put_document(AUDIT_KEY, {"items": []})
            repo.audit_automation("ai.permissions.audit.clear", user.id, datetime.now(UTC))
        return self.state(user)

    def record_denial_in(
        self, repo, user, operations: list[str], reason: str, text_preview: str
    ) -> None:
        now = datetime.now(UTC)
        op_label = "、".join(OP_LABELS.get(op, op) for op in dict.fromkeys(operations)) or "未授权操作"
        entry = AIPermissionAuditEntry(
            id=uuid4(),
            timestamp=now,
            userId=user.id,
            username=user.username,
            role=user.role if user.role in {"admin", "member"} else "member",
            operation=op_label,
            reason=reason[:300],
            textPreview=(text_preview or "").strip()[:120],
        )
        doc = repo.document(AUDIT_KEY) or {"items": []}
        items = [entry.model_dump(mode="json"), *doc.get("items", [])][:MAX_AUDIT_ENTRIES]
        repo.put_document(AUDIT_KEY, {"items": items})
        repo.audit_automation("ai.permission.denied", user.id, now)

    def record_denial(self, user, operations: list[str], reason: str, text_preview: str) -> None:
        try:
            with self.uow() as repo:
                repo.document("simulator", lock=True)
                self.record_denial_in(repo, user, operations, reason, text_preview)
        except (AppError, DependencyError):
            # Never mask the primary 403 error if audit persistence fails transiently.
            pass

    def check_plan_ops_in(self, repo, user, ops) -> None:
        if user.role == "admin":
            return
        if user.role != "member":
            raise PermissionDenied(["control_device"], "权限不足：当前账号无家庭助手使用权限。")

        policy = self.policy_in(repo)
        blocked_admin = [op.kind for op in ops if op.kind in ADMIN_ONLY_OPS]
        if blocked_admin:
            labels = "、".join(dict.fromkeys(OP_LABELS.get(k, k) for k in blocked_admin))
            raise PermissionDenied(
                blocked_admin,
                f"权限不足：家庭成员无权执行「{labels}」，该操作需要管理员权限。",
            )

        blocked_member = []
        reasons = []
        if any(op.kind == "control_device" for op in ops) and not policy.controlDevice:
            blocked_member.append("control_device")
            reasons.append("管理员已禁止家庭成员通过家庭助手控制设备")
        if any(op.kind == "run_scene" for op in ops) and not policy.runScene:
            blocked_member.append("run_scene")
            reasons.append("管理员已禁止家庭成员通过家庭助手执行场景")
        if blocked_member:
            raise PermissionDenied(blocked_member, "权限不足：" + "；".join(reasons) + "。")

    def check_room_scope_in(self, repo, user, catalog, actions: list[dict], candidates: list[dict]):
        """Verify member room scope for expanded actions and disambiguation candidates."""
        if user.role == "admin":
            return candidates
        policy = self.policy_in(repo)
        if not policy.allowedRoomIds:
            return candidates

        allowed_ids = {str(rid) for rid in policy.allowedRoomIds}
        allowed_names = [catalog.rooms.get(rid) for rid in policy.allowedRoomIds if catalog.rooms.get(rid)]
        scope_desc = "、".join(allowed_names) if allowed_names else "无可用房间"

        for act in actions:
            dev = catalog.devices.get(str(act["deviceId"]))
            room_id = str(dev.roomId) if dev and dev.roomId else None
            if not room_id or room_id not in allowed_ids:
                room_label = catalog.rooms.get(dev.roomId) if dev else None
                dev_label = dev.name if dev else act.get("device") or str(act["deviceId"])
                raise PermissionDenied(
                    ["room_scope"],
                    f"权限不足：设备「{dev_label}」（{room_label or '未分区'}）不在成员可控房间范围内（当前仅允许：{scope_desc}）。",
                )

        if candidates:
            in_scope = [
                c for c in candidates if c.get("roomId") and str(c["roomId"]) in allowed_ids
            ]
            if not in_scope:
                raise PermissionDenied(
                    ["room_scope"],
                    f"权限不足：匹配的设备均不在成员可控房间范围内（当前仅允许：{scope_desc}）。",
                )
            return in_scope
        return candidates

    def check_keyword_admin_attempt(self, user, text: str) -> None:
        """Detect explicit management requests by member when keyword fallback couldn't parse them."""
        if user.role == "admin":
            return
        raw = text.strip()
        for kind, pattern in _ADMIN_TEXT_PATTERNS:
            if pattern.search(raw):
                raise PermissionDenied(
                    [kind],
                    f"权限不足：家庭成员无权执行「{OP_LABELS[kind]}」，该操作需要管理员权限。",
                )

    def check_nl_intents_in(self, repo, user, catalog, intents, plan: dict) -> dict:
        """Enforce member policy on legacy /api/nl/* endpoints as well."""
        if user.role == "admin":
            return plan
        policy = self.policy_in(repo)
        if any(i.action == "设置" for i in intents) and not policy.controlDevice:
            raise PermissionDenied(
                ["control_device"], "权限不足：管理员已禁止家庭成员通过家庭助手控制设备。"
            )
        if any(i.action == "执行场景" for i in intents) and not policy.runScene:
            raise PermissionDenied(
                ["run_scene"], "权限不足：管理员已禁止家庭成员通过家庭助手执行场景。"
            )
        if plan.get("status") in {"ready", "needs_confirmation", "needs_clarification"}:
            filtered = self.check_room_scope_in(
                repo, user, catalog, plan.get("actions", []), plan.get("candidates", [])
            )
            if filtered is not plan.get("candidates"):
                plan = {**plan, "candidates": filtered}
        return plan
