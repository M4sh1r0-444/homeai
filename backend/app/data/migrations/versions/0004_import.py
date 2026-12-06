"""Durable owner-bound import preview and idempotency records."""
from alembic import op

revision = "0004_import"
down_revision = "0003_catalog"


def upgrade():
    op.execute("""CREATE TABLE import_tokens (
        token_hash VARCHAR(64) NOT NULL PRIMARY KEY,
        user_id VARCHAR(36) NOT NULL,
        payload_hash VARCHAR(64) NOT NULL,
        floorplan_version INTEGER NOT NULL,
        payload JSON NOT NULL,
        expires_at DATETIME(6) NOT NULL,
        request_id VARCHAR(36) NULL UNIQUE,
        result JSON NULL,
        FOREIGN KEY(user_id) REFERENCES users(id)
    )""")


def downgrade():
    raise RuntimeError("拒绝删除导入幂等记录")
