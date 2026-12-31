"""reference_solutions table; signal types for camera and screen checks

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-31 00:00:01.000000
"""
from alembic import op

from app.models.signal import ADD_SIGNAL_TYPES_SQL

revision = '0010'
down_revision = '0009'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE IF NOT EXISTS reference_solutions (
            id          UUID PRIMARY KEY,
            problem_id  UUID NOT NULL REFERENCES problems(id) ON DELETE CASCADE,
            language    VARCHAR(40) NOT NULL,
            label       VARCHAR(200) NOT NULL,
            code        TEXT NOT NULL,
            source      VARCHAR(20) NOT NULL,
            created_by  UUID REFERENCES users(id) ON DELETE SET NULL,
            created_at  TIMESTAMPTZ NOT NULL
        )
    """)
    op.execute("CREATE INDEX IF NOT EXISTS ix_reference_solutions_problem_id ON reference_solutions (problem_id)")
    op.execute(ADD_SIGNAL_TYPES_SQL)


def downgrade() -> None:
    # PostgreSQL can't remove enum values; the extra signal types are harmless
    op.execute("DROP TABLE IF EXISTS reference_solutions")
