import json
import logging
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from starlette.exceptions import HTTPException

from app.api.ai import install_ai
from app.api.catalog import install_catalog
from app.api.configuration import install_configuration
from app.api.contracts import install_openapi
from app.api.devices import install_devices
from app.api.environment import install_environment
from app.api.imports import install_imports
from app.api.nl import install_nl
from app.api.scenes import install_scenes
from app.api.spaces import install_spaces
from app.core.errors import AppError, DependencyError
from app.models.auth import AuthResponse, LoginRequest

MANAGEMENT = {"categories", "device-types", "furniture-types", "floorplans", "rooms", "furniture",
              "settings", "simulator", "automation-bindings"}
PLANNED = MANAGEMENT | {"devices", "state", "commands", "scenes", "scene-executions",
                        "env", "decision-logs", "nl", "ai"}


def create_app(settings, auth, ready, runtime=None):
    @asynccontextmanager
    async def lifespan(app):
        if runtime:
            runtime.bus.start()
            await runtime.control.start()
            await runtime.environment.start()
            await runtime.scenes.start()
        try:
            yield
        finally:
            if runtime:
                await runtime.scenes.stop()
                await runtime.environment.stop()
                await runtime.control.stop()

    app = FastAPI(title="HomeAI", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    install_openapi(app)

    def error(request, status, code, message, details=None):
        headers = {"Cache-Control": "no-store", "X-Request-ID": request.state.request_id}
        if status == 429:
            headers["Retry-After"] = str(details["retryAfterSeconds"])
        result = JSONResponse(status_code=status, content={"error": {"code": code, "message": message,
                              "requestId": request.state.request_id, "details": details or {"fields": []}}},
                              headers=headers)
        if status == 401:
            result.delete_cookie("session", path="/", secure=settings.secure, httponly=True, samesite="strict")
        return result

    @app.middleware("http")
    async def security(request: Request, call_next):
        request.state.request_id = str(uuid4())
        try:
            origin = request.headers.get("origin")
            write = request.method not in {"GET", "HEAD", "OPTIONS"}
            if (origin and origin != settings.origin) or (write and origin != settings.origin):
                raise AppError(403, "FORBIDDEN", "Origin 校验失败")
            path = request.url.path
            public = (request.method, path) in {("GET", "/api/health"), ("POST", "/api/auth/login")}
            if not public:
                token = request.cookies.get("session")
                request.state.identity = auth.authenticate(token)
                if (request.method == "GET" and path in {"/api/simulator", "/api/furniture/export"}
                        and request.state.identity.user.role != "admin"):
                    raise AppError(403, "FORBIDDEN", "需要管理员权限")
                if write:
                    auth.check_csrf(token, request.headers.get("x-csrf-token"))
                    parts = path.split("/")
                    resource = parts[2] if len(parts) > 2 else ""
                    scene_edit = resource == "scenes" and len(parts) <= 4
                    ai_perm_write = resource == "ai" and len(parts) > 3 and parts[3] == "permissions"
                    if (resource in MANAGEMENT or scene_edit or ai_perm_write) and request.state.identity.user.role != "admin":
                        raise AppError(403, "FORBIDDEN", "需要管理员权限")
            response = await call_next(request)
            response.headers.update({"Cache-Control": "no-store", "X-Request-ID": request.state.request_id,
                                     "X-Content-Type-Options": "nosniff"})
            return response
        except AppError as exc:
            return error(request, exc.status, exc.code, exc.message, exc.details)
        except DependencyError:
            # Dependency exceptions must not echo SQL, connection URLs, headers or credentials.
            return error(request, 503, "DEPENDENCY_UNAVAILABLE", "服务依赖暂不可用")
        except Exception:  # noqa: BLE001 -- final HTTP boundary; never echo request data or internals.
            logging.getLogger("homeai").error("Internal request failure requestId=%s", request.state.request_id)
            return error(request, 500, "INTERNAL_ERROR", "服务内部错误，请稍后重试")

    @app.exception_handler(AppError)
    async def app_error(request, exc):
        return error(request, exc.status, exc.code, exc.message, exc.details)

    @app.exception_handler(RequestValidationError)
    async def validation(request, exc):
        bad_json = any(item["type"] == "json_invalid" for item in exc.errors())
        fields = [{"path": ".".join(map(str, item["loc"])), "message": "字段格式或范围无效"}
                  for item in exc.errors()]
        return error(request, 400 if bad_json else 422, "BAD_REQUEST" if bad_json else "VALIDATION_ERROR",
                     "请求内容无效", {"fields": fields})

    @app.exception_handler(HTTPException)
    async def http_error(request, exc):
        code = "NOT_FOUND" if exc.status_code == 404 else "BAD_REQUEST"
        return error(request, exc.status_code, code, "资源不存在" if exc.status_code == 404 else "请求无效")

    @app.get("/api/health")
    def health():
        try:
            ok = ready()
        except DependencyError:
            ok = False
        if not ok:
            raise AppError(503, "DEPENDENCY_UNAVAILABLE", "服务尚未就绪")
        return {"ready": True}

    @app.post("/api/auth/login", response_model=AuthResponse)
    async def login(request: Request, response: Response):
        if request.headers.get("content-type", "").split(";")[0].strip() != "application/json":
            raise AppError(400, "BAD_REQUEST", "登录仅接受 JSON")
        body = await request.body()
        if len(body) > 16384:
            raise AppError(400, "BAD_REQUEST", "登录请求过大")
        try:
            payload = json.loads(body)
        except (ValueError, UnicodeDecodeError):
            raise AppError(400, "BAD_REQUEST", "JSON 无法解析")
        from pydantic import ValidationError
        try:
            values = LoginRequest.model_validate(payload)
        except ValidationError as exc:
            raise RequestValidationError(exc.errors()) from None
        token, result = auth.login(values.username, values.password, request.client.host,
                                  request.cookies.get("session"))
        response.set_cookie("session", token, max_age=28800, expires=result.expiresAt,
                            httponly=True, secure=settings.secure, samesite="strict", path="/")
        return result

    @app.get("/api/auth/me", response_model=AuthResponse)
    def me(request: Request):
        return request.state.identity

    @app.post("/api/auth/logout", status_code=204)
    def logout(request: Request):
        auth.logout(request.cookies["session"])
        response = Response(status_code=204)
        response.delete_cookie("session", path="/", httponly=True, secure=settings.secure, samesite="strict")
        return response

    install_devices(app, settings, auth, runtime)
    install_imports(app, runtime)
    install_spaces(app, runtime)
    install_catalog(app, runtime)
    install_environment(app, runtime)
    install_scenes(app, runtime)
    install_configuration(app, runtime)
    install_nl(app, runtime)
    install_ai(app, runtime)

    @app.api_route("/api/{path:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH"], include_in_schema=False)
    def future(path: str):
        if path.split("/")[0] in PLANNED:
            raise AppError(501, "NOT_IMPLEMENTED", "该功能尚未实现，请查看当前阶段说明")
        raise AppError(404, "NOT_FOUND", "资源不存在")

    return app
