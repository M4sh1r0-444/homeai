import hmac
import secrets
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from app.core.errors import AppError
from app.core.security import csrf_token, hash_password, token_hash, verify_password
from app.data.ports.auth import AuthUnitOfWork
from app.models.auth import AuthResponse, PublicUser, UserRecord


class AuthService:
    def __init__(self, uow: AuthUnitOfWork, clock=lambda: datetime.now(UTC)):
        self.uow, self.clock = uow, clock
        self.dummy_hash = hash_password(secrets.token_urlsafe(32))

    def bootstrap(self, accounts):
        with self.uow() as repo:
            for username, password, role in accounts:
                username = username.strip().lower()
                if not username or len(username) > 100 or not 12 <= len(password) <= 256:
                    raise ValueError("初始化用户名无效或口令长度不在12～256之间")
                if not repo.user_by_name(username):
                    user = UserRecord(str(uuid4()), username, hash_password(password), role)
                    repo.add_user(user)
                    repo.audit("account.initialized", user.id, self.clock())

    def login(self, username, password, source, previous_token=None):
        now = self.clock()
        keys = [token_hash("account:" + username.lower()), token_hash("source:" + source)]
        failed = False
        with self.uow() as repo:
            rates = repo.lock_rates(keys, now)
            blocked = [start + timedelta(seconds=60) for _, count, start in rates if count >= 5]
            if blocked:
                retry = max(1, int((max(blocked) - now).total_seconds()) + 1)
                raise AppError(429, "RATE_LIMITED", "登录尝试过多，请稍后重试", {"retryAfterSeconds": retry})
            user = repo.user_by_name(username.lower())
            valid = verify_password(password, user.password_hash if user else self.dummy_hash)
            if not user or not valid:
                repo.record_failure(keys)
                repo.audit("login.failed", None, now)
                failed = True
            else:
                if previous_token:
                    repo.revoke_session(token_hash(previous_token))
                token = secrets.token_urlsafe(32)
                # MySQL DATETIME persists seconds; return exactly the stored deadline.
                expires = (now + timedelta(hours=8)).replace(microsecond=0)
                repo.add_session(token_hash(token), user.id, expires)
                repo.audit("login.success", user.id, now)
        if failed:
            raise AppError(401, "UNAUTHENTICATED", "账号或密码错误")
        return token, self.response(user, token, expires)

    def authenticate(self, token):
        if not token or len(token) > 128:
            raise AppError(401, "UNAUTHENTICATED", "请重新登录")
        with self.uow() as repo:
            session = repo.session(token_hash(token))
        if not session or session.expires_at <= self.clock():
            raise AppError(401, "UNAUTHENTICATED", "会话已失效，请重新登录")
        return self.response(session.user, token, session.expires_at)

    def response(self, user, token, expires):
        return AuthResponse(user=PublicUser(id=user.id, username=user.username, role=user.role),
                            csrfToken=csrf_token(token), expiresAt=expires)

    def check_csrf(self, token, received):
        if not received or not hmac.compare_digest(csrf_token(token), received):
            raise AppError(403, "FORBIDDEN", "CSRF 校验失败")

    def logout(self, token):
        with self.uow() as repo:
            session = repo.session(token_hash(token))
            repo.revoke_session(token_hash(token))
            repo.audit("logout", session.user.id if session else None, self.clock())
