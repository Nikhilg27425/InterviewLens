import uuid
from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field

Language = Literal["JavaScript", "TypeScript", "Python", "Java", "C++"]


class ReferenceCreate(BaseModel):
    language: Language
    code: str = Field(min_length=1, max_length=100_000)
    label: str = Field(default="Reference solution", min_length=1, max_length=200)


class ReferenceGenerate(BaseModel):
    language: Language


class ReferenceOut(BaseModel):
    id: uuid.UUID
    language: str
    label: str
    code: str
    source: str
    created_at: datetime

    model_config = {"from_attributes": True}


class GenerateResult(BaseModel):
    added: list[ReferenceOut]
    rejected: int      # generated, but failed the problem's tests


class ReferenceList(BaseModel):
    ai_enabled: bool
    references: list[ReferenceOut]
