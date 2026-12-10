"""Additive T11 persistence; existing space, auth and confirmed state are preserved."""
import json
from pathlib import Path

from alembic import op
from sqlalchemy import text

revision = "0005_environment"
down_revision = "0004_import"


def upgrade():
    op.execute("""CREATE TABLE automation_documents (
        `key` VARCHAR(100) PRIMARY KEY, version INTEGER NOT NULL, data JSON NOT NULL)""")
    op.execute("""CREATE TABLE env_readings (
        id VARCHAR(36) PRIMARY KEY, room_id VARCHAR(36) NOT NULL, metric VARCHAR(32) NOT NULL,
        observed_at DATETIME(6) NOT NULL, reading JSON NOT NULL,
        FOREIGN KEY(room_id) REFERENCES rooms(id),
        INDEX ix_env_room_metric_at(room_id,metric,observed_at))""")
    # Frozen migration input, independent of evolving application defaults.
    data = json.loads(Path(__file__).with_suffix(".json").read_text(encoding="utf-8"))
    for key, value in data.items():
        op.get_bind().execute(text("INSERT INTO automation_documents (`key`,version,data) VALUES (:key,1,:data)"),
                              {"key": key, "data": json.dumps(value)})


def downgrade():
    raise RuntimeError("拒绝删除环境历史与运行态")
