from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_admin_user, get_current_user
from app.database import get_db
from app.models.instrument import Instrument, Market
from app.models.study import InstrumentStudy
from app.models.trade import Trade
from app.models.user import User
from app.schemas.instrument import InstrumentCreate, InstrumentOut
from app.services import log_service

router = APIRouter(prefix="/instruments", tags=["Instruments"])


@router.get("/", response_model=List[InstrumentOut])
def get_instruments(
    market: Optional[str] = None,
    include_inactive: bool = False,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    query = db.query(Instrument)
    if not include_inactive:
        query = query.filter(Instrument.is_active == True)
    if market:
        query = query.filter(Instrument.market_code == market)
    return query.order_by(Instrument.symbol.asc()).all()


@router.post("/", response_model=InstrumentOut)
def create_instrument(
    instrument_in: InstrumentCreate,
    db: Session = Depends(get_db),
    admin: User = Depends(get_admin_user),
):
    # Verify the market exists
    market = db.query(Market).filter(Market.code == instrument_in.market_code).first()
    if not market:
        raise HTTPException(status_code=400, detail="Invalid market code")

    # Check for existing instrument in the same market
    existing = (
        db.query(Instrument)
        .filter(
            Instrument.symbol == instrument_in.symbol,
            Instrument.market_code == instrument_in.market_code,
        )
        .first()
    )

    if existing:
        if existing.is_active:
            raise HTTPException(status_code=400, detail="Instrument symbol already exists")

        # Reactivate a previously archived instrument.
        # Protect historical P&L by only updating specs if no trades reference it.
        trade_count = db.query(Trade).filter(Trade.instrument_id == existing.id).count()
        existing.is_active = True
        if trade_count == 0:
            existing.provider_symbol = instrument_in.provider_symbol
            existing.pip_size = instrument_in.pip_size
            existing.contract_size = instrument_in.contract_size
            existing.quote_ccy = instrument_in.quote_ccy

        log_service.write(
            db,
            action="instrument.reactivate",
            user_id=admin.id,
            entity_type="instrument",
            entity_id=existing.id,
            after={"symbol": existing.symbol, "market_code": existing.market_code},
        )
        db.commit()
        db.refresh(existing)
        return existing

    new_instrument = Instrument(**instrument_in.model_dump())
    db.add(new_instrument)
    db.flush()

    log_service.write(
        db,
        action="instrument.create",
        user_id=admin.id,
        entity_type="instrument",
        entity_id=new_instrument.id,
        after={
            "symbol": new_instrument.symbol,
            "provider_symbol": new_instrument.provider_symbol,
        },
    )
    db.commit()
    db.refresh(new_instrument)
    return new_instrument


@router.delete("/{instrument_id}")
def delete_instrument(
    instrument_id: int,
    db: Session = Depends(get_db),
    admin: User = Depends(get_admin_user),
):
    instrument = db.query(Instrument).filter(Instrument.id == instrument_id).first()
    if not instrument:
        raise HTTPException(status_code=404, detail="Instrument not found")

    trade_count = db.query(Trade).filter(Trade.instrument_id == instrument_id).count()
    study_count = db.query(InstrumentStudy).filter(InstrumentStudy.instrument_id == instrument_id).count()

    if trade_count > 0 or study_count > 0:
        instrument.is_active = False
        log_service.write(
            db,
            action="instrument.archive",
            user_id=admin.id,
            entity_type="instrument",
            entity_id=instrument.id,
            before={"symbol": instrument.symbol, "is_active": True},
            after={"symbol": instrument.symbol, "is_active": False},
        )
        db.commit()
        return {
            "action": "archived",
            "id": instrument_id,
            "detail": f"Archived {instrument.symbol} because {trade_count} trade(s) and {study_count} study/studies reference it.",
        }

    log_service.write(
        db,
        action="instrument.delete",
        user_id=admin.id,
        entity_type="instrument",
        entity_id=instrument.id,
        before={
            "symbol": instrument.symbol,
            "provider_symbol": instrument.provider_symbol,
        },
    )
    db.delete(instrument)
    db.commit()
    return {
        "action": "deleted",
        "id": instrument_id,
        "detail": f"Deleted {instrument.symbol}.",
    }
