from contextlib import contextmanager
from datetime import UTC, timedelta
from uuid import uuid4

from sqlalchemy import select, text
from sqlalchemy.dialects.mysql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session as DbSession

from app.core.errors import DependencyError
from app.data.orm.auth import AuditLog, LoginRate, Session, User
from app.models.auth import SessionRecord, UserRecord


def user_record(user: User) -> UserRecord:
    return UserRecord(user.id, user.username, user.password_hash, user.role)


class SqlAuthRepository:
    def __init__(self, db):
        self.db = db

    def user_by_name(self, username):
        user = self.db.scalar(select(User).where(User.username == username))
        return user_record(user) if user else None

    def add_user(self, user):
        self.db.add(User(id=user.id, username=user.username, password_hash=user.password_hash, role=user.role))
        self.db.flush()

    def session(self, digest):
        row = self.db.get(Session, digest)
        if not row:
            return None
        user = self.db.get(User, row.user_id)
        return SessionRecord(row.token_hash, user_record(user), row.expires_at.replace(tzinfo=UTC))

    def add_session(self, digest, user_id, expires_at):
        self.db.add(Session(token_hash=digest, user_id=user_id, expires_at=expires_at.replace(tzinfo=None)))

    def revoke_session(self, digest):
        row = self.db.get(Session, digest)
        if row:
            self.db.delete(row)

    def lock_rates(self, keys, now):
        result = []
        naive = now.replace(tzinfo=None)
        # Stable order and upsert row locks serialize concurrent failure budgets.
        for key in sorted(keys):
            stmt = insert(LoginRate).values(key_hash=key, window_start=naive, failures=0)
            self.db.execute(stmt.on_duplicate_key_update(key_hash=key))
            row = self.db.scalar(select(LoginRate).where(LoginRate.key_hash == key).with_for_update())
            if naive - row.window_start >= timedelta(seconds=60):
                row.window_start, row.failures = naive, 0
            result.append((key, row.failures, row.window_start.replace(tzinfo=UTC)))
        return result

    def record_failure(self, keys):
        for key in keys:
            self.db.get(LoginRate, key).failures += 1

    def audit(self, action, user_id, now):
        self.db.add(AuditLog(id=str(uuid4()), action=action, user_id=user_id, at=now.replace(tzinfo=None)))


def unit_of_work(engine):
    @contextmanager
    def open_transaction():
        try:
            with DbSession(engine) as db, db.begin():
                yield SqlAuthRepository(db)
        except SQLAlchemyError:
            raise DependencyError("数据库事务失败") from None
    return open_transaction


def readiness(engine):
    from pathlib import Path

    from alembic.script import ScriptDirectory
    expected = ScriptDirectory(str(Path(__file__).parent / "migrations")).get_current_head()
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
            return connection.scalar(text("SELECT version_num FROM alembic_version")) == expected
    except SQLAlchemyError:
        raise DependencyError("数据库尚未就绪") from None
