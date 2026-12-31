"""Per-user and admin-global LLM provider configuration with encrypted-at-rest API keys.

Credentials are stored outside `settings` (`ai-cred:user:<id>` / `ai-cred:global`), encrypted
using SecretBox, and never returned in plaintext over HTTP or written to logs/exports.
"""

from datetime import UTC, datetime

from app.core.errors import AppError
from app.core.secrets import SecretBox, mask_secret
from app.data.ports.home import HomeUnitOfWork
from app.models.ai import AIConfigState, AIConfigTestResult, ProviderSlot
from app.services.strategy.provider import (
    ModelParser,
    normalize_endpoint_url,
    validate_api_key,
    validate_endpoint_url,
)

GLOBAL_KEY = "ai-cred:global"


def user_key(user_id: str) -> str:
    return "ai-cred:user:" + user_id


class AIConfigService:
    def __init__(self, uow: HomeUnitOfWork, env_provider: ModelParser, box: SecretBox, permissions=None):
        self.uow = uow
        self.env_provider = env_provider
        self.box = box
        self.permissions = permissions

    def _slot(self, doc: dict | None) -> ProviderSlot:
        if not doc or not doc.get("url") or not doc.get("model") or not doc.get("cipher"):
            return ProviderSlot(configured=False)
        return ProviderSlot(
            configured=True,
            url=doc["url"],
            model=doc["model"],
            keyMask=doc.get("keyMask") or "••••",
            updatedAt=doc.get("updatedAt"),
        )

    def _parser_from_doc(self, doc: dict | None) -> ModelParser | None:
        if not doc or not doc.get("cipher"):
            return None
        key = self.box.decrypt(doc["cipher"])
        if not key:
            return None
        return ModelParser(
            url=normalize_endpoint_url(doc["url"]),
            key=key,
            model=doc["model"],
            transport=self.env_provider.transport,
        )

    def resolve_in(self, repo, user_id: str, fallback_provider: ModelParser | None = None):
        """Resolve effective (ModelParser, source) with priority: personal > global > env."""
        base = fallback_provider or self.env_provider
        personal = self._parser_from_doc(repo.document(user_key(user_id)))
        if personal and not personal.unavailable():
            return personal, "personal"
        global_doc = self._parser_from_doc(repo.document(GLOBAL_KEY))
        if global_doc and not global_doc.unavailable():
            return global_doc, "global"
        if not base.unavailable():
            return base, "env"
        return base, "none"

    def resolve(self, user_id: str, fallback_provider: ModelParser | None = None):
        with self.uow() as repo:
            return self.resolve_in(repo, user_id, fallback_provider)

    def state(self, user) -> AIConfigState:
        with self.uow() as repo:
            p_doc = repo.document(user_key(user.id))
            g_doc = repo.document(GLOBAL_KEY)
            parser, source = self.resolve_in(repo, user.id)
            can_personal = (
                self.permissions.can_manage_personal_in(repo, user)
                if self.permissions
                else user.role in {"admin", "member"}
            )
        personal = self._slot(p_doc)
        global_slot = self._slot(g_doc)
        env_ok = self.env_provider.unavailable() is None
        return AIConfigState(
            configured=source != "none",
            activeSource=source,
            activeModel=parser.model if source != "none" else None,
            activeUrl=parser.url if source != "none" else None,
            personal=personal,
            globalConfig=global_slot,
            envConfigured=env_ok,
            envModel=self.env_provider.model if env_ok else None,
            canManageGlobal=user.role == "admin",
            canManagePersonal=can_personal,
        )

    def _ensure_scope_allowed(self, scope: str, user, action_desc: str):
        if scope == "global" and user.role != "admin":
            msg = f"仅管理员可{action_desc}全局大模型配置"
            if self.permissions:
                self.permissions.record_denial(user, ["manage_global_model"], msg, f"{action_desc}全局模型配置")
            raise AppError(403, "FORBIDDEN", msg)
        if scope == "personal" and self.permissions:
            with self.uow() as repo:
                allowed = self.permissions.can_manage_personal_in(repo, user)
            if not allowed:
                msg = f"管理员已禁止家庭成员自行{action_desc}个人大模型配置"
                self.permissions.record_denial(
                    user, ["manage_personal_model"], msg, f"{action_desc}个人模型配置"
                )
                raise AppError(403, "FORBIDDEN", msg)

    def save(self, body, user) -> AIConfigState:
        self._ensure_scope_allowed(body.scope, user, "修改")
        url = normalize_endpoint_url(body.url)
        model = body.model.strip()
        if err := validate_endpoint_url(url):
            raise AppError(422, "VALIDATION_ERROR", err, {"fields": [{"path": "url", "message": err}]})
        if not model:
            raise AppError(
                422, "VALIDATION_ERROR", "模型 ID 不能为空", {"fields": [{"path": "model", "message": "必填"}]}
            )
        doc_key = GLOBAL_KEY if body.scope == "global" else user_key(user.id)
        raw_key = (body.apiKey or "").strip()
        with self.uow() as repo:
            existing = repo.document(doc_key, lock=True)
            if raw_key:
                if err := validate_api_key(raw_key):
                    raise AppError(
                        422, "VALIDATION_ERROR", err, {"fields": [{"path": "apiKey", "message": err}]}
                    )
                cipher = self.box.encrypt(raw_key)
                masked = mask_secret(raw_key)
            elif existing and existing.get("cipher"):
                cipher = existing["cipher"]
                masked = existing.get("keyMask") or "••••"
            else:
                raise AppError(
                    422,
                    "VALIDATION_ERROR",
                    "首次配置必须提供 API Key",
                    {"fields": [{"path": "apiKey", "message": "请输入 API Key"}]},
                )
            now = datetime.now(UTC)
            repo.put_document(
                doc_key,
                {
                    "url": url,
                    "model": model,
                    "cipher": cipher,
                    "keyMask": masked,
                    "updatedAt": now.isoformat(),
                    "updatedBy": user.id,
                },
            )
            repo.audit_automation("ai.config.save." + body.scope, user.id, now)
        return self.state(user)

    def clear(self, scope: str, user) -> AIConfigState:
        if scope not in {"personal", "global"}:
            raise AppError(422, "VALIDATION_ERROR", "scope 必须为 personal 或 global")
        self._ensure_scope_allowed(scope, user, "清除")
        doc_key = GLOBAL_KEY if scope == "global" else user_key(user.id)
        with self.uow() as repo:
            removed = repo.delete_document(doc_key)
            if removed:
                repo.audit_automation("ai.config.clear." + scope, user.id, datetime.now(UTC))
        return self.state(user)

    async def test(self, body, user) -> AIConfigTestResult:
        if body.scope in {"global", "personal"} and any((body.url, body.model, body.apiKey)):
            self._ensure_scope_allowed(body.scope, user, "测试草稿")
        source = "draft"
        parser = None
        if body.url or body.model or body.apiKey:
            url = normalize_endpoint_url(body.url or "") if body.url else ""
            model = (body.model or "").strip()
            raw_key = (body.apiKey or "").strip()
            if not raw_key and body.scope in {"personal", "global"}:
                with self.uow() as repo:
                    doc = repo.document(GLOBAL_KEY if body.scope == "global" else user_key(user.id))
                if doc and doc.get("cipher"):
                    raw_key = self.box.decrypt(doc["cipher"]) or ""
                    url = url or normalize_endpoint_url(doc.get("url", ""))
                    model = model or doc.get("model", "")
            if err := validate_endpoint_url(url):
                return AIConfigTestResult(ok=False, source="draft", model=model or None, latencyMs=0, message=err)
            if not model:
                return AIConfigTestResult(ok=False, source="draft", model=None, latencyMs=0, message="请填写模型 ID")
            if err := validate_api_key(raw_key):
                return AIConfigTestResult(ok=False, source="draft", model=model, latencyMs=0, message=err)
            parser = ModelParser(url=url, key=raw_key, model=model, transport=self.env_provider.transport)
        else:
            with self.uow() as repo:
                if body.scope == "personal":
                    parser = self._parser_from_doc(repo.document(user_key(user.id)))
                    source = "personal" if parser else "none"
                elif body.scope == "global":
                    parser = self._parser_from_doc(repo.document(GLOBAL_KEY))
                    source = "global" if parser else "none"
                else:
                    parser, source = self.resolve_in(repo, user.id)
        if not parser or source == "none":
            return AIConfigTestResult(
                ok=False, source="none", model=None, latencyMs=0, message="尚未配置可用的大模型连接"
            )
        ok, meta, message = await parser.ping()
        usage = meta.get("usage") or {}
        return AIConfigTestResult(
            ok=ok,
            source=source,
            model=meta.get("model") or parser.model,
            latencyMs=meta.get("latencyMs", 0),
            message=message,
            promptTokens=usage.get("promptTokens"),
            completionTokens=usage.get("completionTokens"),
            totalTokens=usage.get("totalTokens"),
        )
