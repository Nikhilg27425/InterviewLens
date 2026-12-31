"""check status, evidence stills, reviews, identity and unattended interviews

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-31 00:00:02.000000

IF NOT EXISTS throughout: create_all on startup may already have made the new tables.
"""
from alembic import op

from app.models.signal import ADD_SIGNAL_TYPES_SQL

revision = '0011'
down_revision = '0010'
branch_labels = None
depends_on = None

SESSION_COLUMNS = {
    "mode":             "VARCHAR(20) NOT NULL DEFAULT 'live'",
    "available_until":  "TIMESTAMPTZ",
    "disabled_checks":  "TEXT",
    "consented_at":     "TIMESTAMPTZ",
    "submitted_at":     "TIMESTAMPTZ",
    "identity_verdict": "VARCHAR(20)",
    "result_json":      "TEXT",
}


def upgrade() -> None:
    op.execute("ALTER TABLE edit_batches ADD COLUMN IF NOT EXISTS checks TEXT")
    for name, kind in SESSION_COLUMNS.items():
        op.execute(f"ALTER TABLE interview_sessions ADD COLUMN IF NOT EXISTS {name} {kind}")

    op.execute("""
        CREATE TABLE IF NOT EXISTS evidence (
            id              UUID PRIMARY KEY,
            session_id      UUID NOT NULL REFERENCES interview_sessions(id) ON DELETE CASCADE,
            kind            VARCHAR(20) NOT NULL,
            signal_type     VARCHAR(40),
            image           BYTEA NOT NULL,
            elapsed_seconds INTEGER,
            created_at      TIMESTAMPTZ NOT NULL,
            expires_at      TIMESTAMPTZ NOT NULL
        )
    """)
    op.execute("CREATE INDEX IF NOT EXISTS ix_evidence_session_id ON evidence (session_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_evidence_expires_at ON evidence (expires_at)")

    op.execute("""
        CREATE TABLE IF NOT EXISTS finding_reviews (
            id          UUID PRIMARY KEY,
            session_id  UUID NOT NULL REFERENCES interview_sessions(id) ON DELETE CASCADE,
            key         VARCHAR(200) NOT NULL,
            verdict     VARCHAR(20) NOT NULL,
            note        TEXT,
            reviewed_by UUID REFERENCES users(id) ON DELETE SET NULL,
            reviewed_at TIMESTAMPTZ NOT NULL,
            CONSTRAINT uq_finding_reviews_session_key UNIQUE (session_id, key)
        )
    """)
    op.execute("""
        CREATE TABLE IF NOT EXISTS explanations (
            id          UUID PRIMARY KEY,
            session_id  UUID NOT NULL REFERENCES interview_sessions(id) ON DELETE CASCADE,
            position    INTEGER NOT NULL,
            problem_id  UUID REFERENCES problems(id) ON DELETE SET NULL,
            question    TEXT NOT NULL,
            listen_for  TEXT NOT NULL,
            quote       TEXT NOT NULL,
            answer      TEXT,
            pasted      BOOLEAN NOT NULL DEFAULT FALSE,
            asked_at    TIMESTAMPTZ,
            answered_at TIMESTAMPTZ,
            CONSTRAINT uq_explanations_session_position UNIQUE (session_id, position)
        )
    """)
    op.execute(ADD_SIGNAL_TYPES_SQL)


def downgrade() -> None:
    for table in ("explanations", "finding_reviews", "evidence"):
        op.execute(f"DROP TABLE IF EXISTS {table}")
    for name in SESSION_COLUMNS:
        op.execute(f"ALTER TABLE interview_sessions DROP COLUMN IF EXISTS {name}")
    op.execute("ALTER TABLE edit_batches DROP COLUMN IF EXISTS checks")
