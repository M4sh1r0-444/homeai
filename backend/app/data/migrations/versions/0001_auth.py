"""Authentication only. Business tables are deferred until T03 review gate."""
import sqlalchemy as sa
from alembic import op

revision = "0001_auth"
down_revision = None


def upgrade():
    op.create_table("users", sa.Column("id", sa.String(36), primary_key=True),
                    sa.Column("username", sa.String(100, collation="utf8mb4_bin"), nullable=False, unique=True),
                    sa.Column("password_hash", sa.String(255), nullable=False),
                    sa.Column("role", sa.String(16), nullable=False),
                    sa.CheckConstraint("role IN ('admin', 'member')", name="ck_users_role"))
    op.create_table("sessions", sa.Column("token_hash", sa.String(64), primary_key=True),
                    sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
                    sa.Column("expires_at", sa.DateTime(), nullable=False))
    op.create_index("ix_sessions_expires_at", "sessions", ["expires_at"])
    op.create_table("login_rates", sa.Column("key_hash", sa.String(64), primary_key=True),
                    sa.Column("window_start", sa.DateTime(), nullable=False),
                    sa.Column("failures", sa.Integer(), nullable=False))
    op.create_table("audit_logs", sa.Column("id", sa.String(36), primary_key=True),
                    sa.Column("action", sa.String(40), nullable=False),
                    sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=True),
                    sa.Column("at", sa.DateTime(), nullable=False))
    op.create_index("ix_audit_logs_at", "audit_logs", ["at"])


def downgrade():
    raise RuntimeError("不提供隐式清库或破坏性降级；请另行评审数据迁移")
