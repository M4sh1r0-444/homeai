from alembic import context

from app.core.config import Settings
from app.data.database import engine_from
from app.data.orm.auth import Base

engine = engine_from(Settings.from_env())
with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
