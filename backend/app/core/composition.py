import os
from types import SimpleNamespace

from app.api.application import create_app
from app.core.config import Settings
from app.core.events import EventBus
from app.core.secrets import SecretBox
from app.data.auth import readiness, unit_of_work
from app.data.database import engine_from
from app.data.gateway import SqlGatewayJournal
from app.data.home import home_uow
from app.services.catalog.auth import AuthService
from app.services.catalog.floorplan import FloorplanService
from app.services.catalog.imports import ImportService
from app.services.catalog.types import TypeService
from app.services.control.commands import CommandController
from app.services.device.environment import integrate
from app.services.device.virtual import VirtualGateway
from app.services.strategy.ai_config import AIConfigService
from app.services.strategy.ai_permissions import AIPermissionService
from app.services.strategy.ai_planner import AIPlanner
from app.services.strategy.configuration import ConfigurationStrategy
from app.services.strategy.environment import EnvironmentStrategy
from app.services.strategy.manual import ManualStrategy
from app.services.strategy.nl import Assistant
from app.services.strategy.provider import ModelParser
from app.services.strategy.scenes import SceneStrategy


def build():
    settings = Settings.from_env()
    engine = engine_from(settings)
    uow, bus = home_uow(engine), EventBus()
    control = CommandController(uow, VirtualGateway(SqlGatewayJournal(engine)), bus)
    strategy = ManualStrategy(uow, control, bus)
    runtime = SimpleNamespace(uow=uow, bus=bus, control=control, strategy=strategy,
                              floorplan=FloorplanService(uow, bus),
                              catalog=TypeService(uow, bus),
                              demo=os.environ.get("DEMO_MODE") == "true" and settings.app_env != "production")
    runtime.imports = ImportService(uow, runtime.floorplan, bus)
    runtime.environment = EnvironmentStrategy(uow, control, bus, integrate)
    runtime.scenes = SceneStrategy(uow, control, runtime.environment, bus)
    provider = ModelParser(*(os.getenv(name, "").strip() for name in ("NL_MODEL_URL", "NL_MODEL_KEY", "NL_MODEL_NAME")))
    runtime.ai_permissions = AIPermissionService(uow)
    runtime.ai_config = AIConfigService(uow, provider, SecretBox(settings.db_password), runtime.ai_permissions)
    runtime.assistant = Assistant(uow, strategy, runtime.scenes, provider, runtime.ai_config, runtime.ai_permissions)
    runtime.ai_planner = AIPlanner(uow, strategy, runtime.scenes, runtime.ai_config, runtime.ai_permissions)
    runtime.configuration = ConfigurationStrategy(uow, bus)
    app = create_app(settings, AuthService(unit_of_work(engine)), lambda: readiness(engine) and control.ready, runtime)
    app.state.engine = engine
    app.state.runtime = runtime
    return app
