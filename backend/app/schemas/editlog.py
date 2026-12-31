import uuid
from typing import Literal
from pydantic import BaseModel, Field, field_validator


class EditEvent(BaseModel):
    """
    open — the editor showed problem `p` in language `l`; `ins` is the full text
    edit — at `pos`, `rm` characters were removed and `ins` inserted
    away / back — the window lost / regained focus

    Positions count UTF-16 units, as JavaScript strings do.
    """
    k: Literal["open", "edit", "away", "back"]
    t: float = Field(ge=0)                    # ms on the browser's own clock
    p: uuid.UUID | None = None
    l: str | None = Field(default=None, max_length=40)
    pos: int = Field(default=0, ge=0)
    rm: int = Field(default=0, ge=0)
    ins: str = Field(default="", max_length=100_000)
    src: str | None = Field(default=None, max_length=20)   # the browser's word for how it happened


class CheckStatus(BaseModel):
    """The browser's own report. It can be forged, but silence and failures show up."""
    camera:   bool                    # a live camera picture
    detector: Literal["ok", "loading", "unavailable", "off"]
    screen:   bool                    # the screen is being shared


class EditBatchIn(BaseModel):
    stream: str = Field(min_length=8, max_length=64)
    seq: int = Field(ge=1, le=10_000_000)
    # Same browser clock as the events; only differences between them are used
    made: float = Field(ge=0)
    sent: float = Field(ge=0)
    checks: CheckStatus | None = None
    events: list[EditEvent] = Field(default=[], max_length=5000)

    @field_validator("stream")
    @classmethod
    def not_reserved(cls, v: str) -> str:
        if not v.isascii() or not v.replace("-", "").isalnum():
            raise ValueError("Invalid stream id")
        return v
