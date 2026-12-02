from typing import List, Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database import get_db
from app.models.app_log import AppLog
from app.models.user import User
from app.schemas.log import LogOut
from app.services import log_formatter

router = APIRouter(prefix="/logs", tags=["Logs"])

ENTITY_GROUPS = {
    "trade": ["trade", "trades"],
    "strategy": ["strategy", "strategies", "strategy_rules", "strategy_deposits"],
    "funding": ["strategy_deposits"],
    "rule": ["strategy_rules"],
    "instrument": ["instrument", "instruments"],
    "study": ["instrument_study", "instrument_studies"],
    "user": ["user", "users"],
    "export": ["export"],
}


@router.get("/", response_model=List[LogOut])
def get_logs(
    level: Optional[str] = None,
    entity_type: Optional[str] = None,
    view: str = Query("friendly", pattern="^(friendly|raw)$"),
    search: Optional[str] = None,
    limit: int = Query(100, le=1000),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    query = db.query(AppLog)

    # Security: Normal users only see their own logs. Admins see everything.
    if current_user.role != "admin":
        query = query.filter(AppLog.user_id == current_user.id)

    if level:
        query = query.filter(AppLog.level == level)

    if entity_type:
        et = entity_type.strip().lower()
        if et == "system":
            query = query.filter(or_(AppLog.source == "worker", AppLog.entity_type == "system", AppLog.entity_type.is_(None)))
        elif et in ENTITY_GROUPS:
            query = query.filter(AppLog.entity_type.in_(ENTITY_GROUPS[et]))
        else:
            query = query.filter(AppLog.entity_type == et)

    # Over-fetch slightly in friendly mode so merging paired API + DB trigger rows still fills `limit`
    fetch_limit = min(limit * 3, 1500) if (view == "friendly" or search) else limit
    raw_logs = query.order_by(AppLog.ts.desc(), AppLog.id.desc()).limit(fetch_limit).all()

    return log_formatter.format_logs(
        db=db,
        raw_logs=raw_logs,
        view=view,
        limit=limit,
        search=search,
    )
