"""add edit_batches (recording of the coding process)

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-31 00:00:00.000000

IF NOT EXISTS: the app also runs create_all on startup, so the table may already be there.
"""
from alembic import op

revision = '0009'
down_revision = '0008'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE IF NOT EXISTS edit_batches (
            id          BIGSERIAL PRIMARY KEY,
            session_id  UUID NOT NULL REFERENCES interview_sessions(id) ON DELETE CASCADE,
            stream      VARCHAR(64) NOT NULL,
            seq         INTEGER NOT NULL,
            events      TEXT NOT NULL,
            made_at     TIMESTAMPTZ NOT NULL,
            received_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT uq_edit_batches_session_stream_seq UNIQUE (session_id, stream, seq)
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS edit_batches")
