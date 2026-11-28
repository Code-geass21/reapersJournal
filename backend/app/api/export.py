import os
from typing import Optional
from fastapi import APIRouter, BackgroundTasks, Depends, Query
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database import get_db
from app.models.user import User
from app.services import analytics_export_service, log_service

router = APIRouter(prefix="/export", tags=["Export"])


def _cleanup_file(path: str) -> None:
    if path and os.path.exists(path):
        try:
            os.remove(path)
        except OSError:
            pass


@router.get("/analytics")
def export_analytics_bundle(
    background_tasks: BackgroundTasks,
    strategy_id: Optional[int] = Query(None, description="Optional strategy ID; omit for all strategies"),
    start_date: Optional[str] = Query(None, description="Optional start date YYYY-MM-DD (IST)"),
    end_date: Optional[str] = Query(None, description="Optional end date YYYY-MM-DD (IST)"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    zip_path, filename = analytics_export_service.build_analytics_bundle(
        db=db,
        current_user=current_user,
        strategy_id=strategy_id,
        start_date=start_date,
        end_date=end_date,
    )

    log_service.write(
        db,
        action="export.analytics",
        user_id=current_user.id,
        entity_type="export",
        entity_id=strategy_id,
        after={
            "strategy_id": strategy_id,
            "start_date": start_date,
            "end_date": end_date,
            "filename": filename,
        },
    )
    db.commit()

    background_tasks.add_task(_cleanup_file, zip_path)
    return FileResponse(
        path=zip_path,
        filename=filename,
        media_type="application/zip",
    )
