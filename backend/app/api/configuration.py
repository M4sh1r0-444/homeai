from fastapi import Request

from app.core.errors import AppError
from app.models.planned import Bindings, BindingsWrite, SettingsWrite, StrategySettings


def install_configuration(app, runtime):
    def current():
        if runtime is None:
            raise AppError(501, "NOT_IMPLEMENTED", "当前测试切片未装配策略配置")
        return runtime.configuration

    @app.get("/api/settings/strategy", response_model=StrategySettings)
    def settings():
        return current().settings()

    @app.put("/api/settings/strategy", response_model=StrategySettings)
    def save_settings(body: SettingsWrite, request: Request):
        return current().save_settings(body, request.state.identity.user.id)

    @app.get("/api/automation-bindings", response_model=Bindings)
    def bindings():
        return current().bindings()

    @app.put("/api/automation-bindings", response_model=Bindings)
    def save_bindings(body: BindingsWrite, request: Request):
        return current().save_bindings(body, request.state.identity.user.id)
