import os

from app.core.config import Settings
from app.data.database import engine_from
from app.data.home import home_uow
from app.services.catalog.floorplan import FloorplanService


def main():
    settings = Settings.from_env()
    if settings.app_env == "production" or (settings.app_env != "test" and os.environ.get("DEMO_MODE") != "true"):
        raise SystemExit("单灯种子只允许显式测试或DEMO_MODE=true的非生产环境；未连接数据库")
    engine = engine_from(settings)
    try:
        created = FloorplanService(home_uow(engine)).seed_single_light()
        print("Created single-light space." if created else "Existing space preserved; no seed changes.")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
