from typing import List, Optional
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database import get_db
from app.models.user import User
from app.schemas.study import (
    StudyCreate, StudyOut, StudySampleCreate, StudySampleOut, StudySampleUpdate, StudyUpdate,
)
from app.services import study_service

router = APIRouter(prefix="/studies", tags=["Behaviour Studies"])


@router.get("/", response_model=List[StudyOut])
def get_studies(
    instrument_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return study_service.list_studies(db, current_user.id, instrument_id)


@router.post("/", response_model=StudyOut)
def create_study(
    payload: StudyCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return study_service.create_study(db, current_user.id, payload)


@router.get("/{study_id}", response_model=StudyOut)
def get_study(
    study_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return study_service.get_study_detail(db, current_user.id, study_id)


@router.put("/{study_id}", response_model=StudyOut)
def update_study(
    study_id: int,
    payload: StudyUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return study_service.update_study(db, current_user.id, study_id, payload)


@router.delete("/{study_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_study(
    study_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    study_service.delete_study(db, current_user.id, study_id)
    return None


@router.get("/{study_id}/summary")
def get_study_summary(
    study_id: int,
    timeframe: Optional[str] = Query(None),
    session: Optional[str] = Query(None),
    regime: Optional[str] = Query(None),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return study_service.get_study_summary(
        db, current_user.id, study_id, timeframe, session, regime, start_date, end_date
    )


@router.get("/{study_id}/samples", response_model=List[StudySampleOut])
def get_study_samples(
    study_id: int,
    timeframe: Optional[str] = Query(None),
    session: Optional[str] = Query(None),
    regime: Optional[str] = Query(None),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return study_service.list_samples(
        db, current_user.id, study_id, timeframe, session, regime, start_date, end_date
    )


@router.post("/{study_id}/samples", response_model=StudySampleOut)
def create_study_sample(
    study_id: int,
    payload: StudySampleCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return study_service.create_sample(db, current_user.id, study_id, payload)


@router.put("/{study_id}/samples/{sample_id}", response_model=StudySampleOut)
def update_study_sample(
    study_id: int,
    sample_id: int,
    payload: StudySampleUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return study_service.update_sample(db, current_user.id, study_id, sample_id, payload)


@router.delete("/{study_id}/samples/{sample_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_study_sample(
    study_id: int,
    sample_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    study_service.delete_sample(db, current_user.id, study_id, sample_id)
    return None


@router.get("/{study_id}/import-template")
def download_study_template(
    study_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    xlsx_bytes, filename = study_service.build_study_import_template(db, current_user.id, study_id)
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/{study_id}/import")
def bulk_import_study_samples(
    study_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if not file.filename or not file.filename.lower().endswith(".xlsx"):
        raise HTTPException(status_code=400, detail="Only .xlsx Excel template files are supported.")
    return study_service.import_samples_from_excel(db, current_user.id, study_id, file.file.read())


@router.get("/{study_id}/export")
def export_study_excel(
    study_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    xlsx_bytes, filename = study_service.export_study_excel(db, current_user.id, study_id)
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
