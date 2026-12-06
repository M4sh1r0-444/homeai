"""T03 baseline; additive only. Scene tables are schema, not implemented scene services."""
from pathlib import Path

from alembic import op

revision = "0002_home"
down_revision = "0001_auth"


def upgrade():
    # Frozen MySQL DDL never imports mutable future ORM definitions.
    for statement in Path(__file__).with_suffix(".sql").read_text(encoding="utf-8").split(";"):
        if statement.strip():
            op.execute(statement)


def downgrade():
    raise RuntimeError("拒绝隐式删除业务数据；需要单独的数据迁移方案")
