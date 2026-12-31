"""Migration 0009 builds the same table as the model, and tolerates create_all having run first."""
import asyncio

import asyncpg
from alembic import command
from alembic.config import Config

from tests.conftest import PG_HOST, PG_PASS, PG_PORT, PG_USER, make_test_url
from tests.test_migration_0008 import BACKEND_DIR, _admin_exec

TEST_DB = "il_mig_0009_test"


def test_upgrade_is_idempotent_and_reversible():
    async def columns():
        c = await asyncpg.connect(host=PG_HOST, port=PG_PORT, user=PG_USER, password=PG_PASS, database=TEST_DB)
        rows = await c.fetch("SELECT column_name FROM information_schema.columns WHERE table_name = 'edit_batches'")
        await c.close()
        return {r[0] for r in rows}

    from app.models.editlog import EditBatch
    expected = {c.name for c in EditBatch.__table__.columns} - {"checks"}    # added by 0011

    asyncio.run(_admin_exec(f"DROP DATABASE IF EXISTS {TEST_DB}"))
    asyncio.run(_admin_exec(f"CREATE DATABASE {TEST_DB}"))
    try:
        cfg = Config(str(BACKEND_DIR / "alembic.ini"))
        cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
        cfg.attributes["database_url"] = make_test_url(TEST_DB)
        command.upgrade(cfg, "0009")
        assert asyncio.run(columns()) == expected
        command.stamp(cfg, "0008")
        command.upgrade(cfg, "0009")
        assert asyncio.run(columns()) == expected
        command.downgrade(cfg, "0008")
        assert asyncio.run(columns()) == set()
    finally:
        asyncio.run(_admin_exec(f"DROP DATABASE IF EXISTS {TEST_DB}"))


def test_0010_builds_the_reference_table():
    from app.models.reference import ReferenceSolution
    db = "il_mig_0010_test"

    async def columns():
        c = await asyncpg.connect(host=PG_HOST, port=PG_PORT, user=PG_USER, password=PG_PASS, database=db)
        rows = await c.fetch("SELECT column_name FROM information_schema.columns WHERE table_name = 'reference_solutions'")
        await c.close()
        return {r[0] for r in rows}

    asyncio.run(_admin_exec(f"DROP DATABASE IF EXISTS {db}"))
    asyncio.run(_admin_exec(f"CREATE DATABASE {db}"))
    try:
        cfg = Config(str(BACKEND_DIR / "alembic.ini"))
        cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
        cfg.attributes["database_url"] = make_test_url(db)
        command.upgrade(cfg, "head")
        assert asyncio.run(columns()) == {c.name for c in ReferenceSolution.__table__.columns}
        command.downgrade(cfg, "0009")
        assert asyncio.run(columns()) == set()
        command.upgrade(cfg, "head")
    finally:
        asyncio.run(_admin_exec(f"DROP DATABASE IF EXISTS {db}"))


def test_0011_matches_the_models_and_tolerates_create_all():
    from app.models.editlog import EditBatch
    from app.models.review import Evidence, Explanation, FindingReview
    from app.models.session import InterviewSession
    db = "il_mig_0011_test"

    async def columns(table):
        c = await asyncpg.connect(host=PG_HOST, port=PG_PORT, user=PG_USER, password=PG_PASS, database=db)
        rows = await c.fetch("SELECT column_name FROM information_schema.columns WHERE table_name = $1", table)
        await c.close()
        return {r[0] for r in rows}

    asyncio.run(_admin_exec(f"DROP DATABASE IF EXISTS {db}"))
    asyncio.run(_admin_exec(f"CREATE DATABASE {db}"))
    try:
        cfg = Config(str(BACKEND_DIR / "alembic.ini"))
        cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
        cfg.attributes["database_url"] = make_test_url(db)
        command.upgrade(cfg, "head")
        for model in (EditBatch, Evidence, Explanation, FindingReview, InterviewSession):
            assert asyncio.run(columns(model.__tablename__)) == {c.name for c in model.__table__.columns}, model
        command.stamp(cfg, "0010")
        command.upgrade(cfg, "head")      # everything already there
        command.downgrade(cfg, "0010")
        assert asyncio.run(columns("evidence")) == set()
        assert "mode" not in asyncio.run(columns("interview_sessions"))
    finally:
        asyncio.run(_admin_exec(f"DROP DATABASE IF EXISTS {db}"))
