import time

from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import Settings
from app.data.database import engine_from


def main():
    settings = Settings.from_env()
    engine = engine_from(settings)
    for attempt in range(60):
        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
            break
        except SQLAlchemyError:
            if attempt == 59:
                raise SystemExit("数据库在60次就绪探测内不可用；未执行迁移或重置") from None
            time.sleep(1)
    engine.dispose()
    try:
        command.upgrade(Config("alembic.ini"), "head")
    except SQLAlchemyError:
        raise SystemExit("迁移失败，请检查数据库及迁移版本；未执行清库") from None
    print("Migration complete (no data reset).")


if __name__ == "__main__":
    main()
