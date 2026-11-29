from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel


class LogFieldChange(BaseModel):
    field: str
    before: str
    after: str


class LogOut(BaseModel):
    id: int
    ts: datetime
    level: str
    user_id: Optional[int] = None
    action: str
    entity_type: Optional[str] = None
    entity_id: Optional[int] = None
    before: Optional[Dict[str, Any]] = None
    after: Optional[Dict[str, Any]] = None
    source: str
    error_text: Optional[str] = None
    request_id: Optional[str] = None

    # User-friendly activity fields
    category: str = "System"
    title: str = ""
    summary: str = ""
    entity_label: str = "—"
    actor: Optional[str] = None
    changes: List[LogFieldChange] = []

    class Config:
        from_attributes = True
