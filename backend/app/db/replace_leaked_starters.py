"""
One-off fix: the first version of the seed shipped complete solutions as starter code.
Replaces them with the empty templates in starter_code.py.

Only rows that still hold exactly the original seeded solution are touched, so problems
an interviewer has edited are left alone. Safe to run again.

    python -m app.db.replace_leaked_starters            # show what would change
    python -m app.db.replace_leaked_starters --apply
"""
import asyncio
import hashlib
import json
import sys

from sqlalchemy import select

from app.core.config import settings
from app.db.base import AsyncSessionLocal
from app.db.starter_code import STARTER_CODE
from app.models.problem import Problem

# sha256 of the leaked starter code, as canonical JSON
LEAKED = {
    "two-sum":           "96e0ed3f5982b8a0f51bbe9f64e91e0ec2558dc5b479286c4b4b14b9993de8cc",
    "valid-parentheses": "5ace71055963f0c6ff88c4435afaee1c72f6238a275f4851a60e74a677719e30",
    "lru-cache":         "42bc987f765690aaf63bbc6c26c13fb435f1ef16343fa5da364f57eaafc4c0de",
}


def is_leaked(slug: str, starter_code: str | None) -> bool:
    try:
        canonical = json.dumps(json.loads(starter_code or "{}"), sort_keys=True)
    except ValueError:
        return False
    return LEAKED.get(slug) == hashlib.sha256(canonical.encode()).hexdigest()


async def main(apply: bool) -> None:
    print(f"Database: {settings.DATABASE_URL.rsplit('@', 1)[-1]}")
    async with AsyncSessionLocal() as db:
        problems = (await db.execute(select(Problem).where(Problem.slug.in_(LEAKED)))).scalars().all()
        for p in problems:
            if not is_leaked(p.slug, p.starter_code):
                print(f"  leave:   {p.slug} (not the original solution)")
                continue
            print(f"  {'replace' if apply else 'would replace'}: {p.slug}")
            p.starter_code = json.dumps(STARTER_CODE[p.slug])
        if apply:
            await db.commit()


if __name__ == "__main__":
    asyncio.run(main("--apply" in sys.argv))
