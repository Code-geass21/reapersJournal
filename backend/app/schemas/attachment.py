from datetime import datetime
from typing import Literal, Optional
from pydantic import BaseModel

AttachmentTag = Literal[
    "analysis",
    "entry",
    "management",
    "sl",
    "tp",
    "exit",
    "post_trade",
    "other",
]


class AttachmentUpdate(BaseModel):
    tag: Optional[AttachmentTag] = None
    caption: Optional[str] = None


class AttachmentOut(BaseModel):
    id: int
    user_id: int
    owner_type: str
    owner_id: int
    path: str
    mime: Optional[str] = None
    size: Optional[int] = None
    tag: Optional[str] = None
    caption: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True
