from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks, UploadFile, File, Form, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session
from typing import List
import logging

from app.database import get_db
from app.models.trade import Trade
from app.schemas.trade import TradeCreate, TradeUpdate, TradeOut, TradeExecutionCreate, TradeSwapCreate
from app.api.deps import get_current_user
from app.models.user import User
from app.services import trade_service, attachment_service, log_service, trade_import_service
from app.jobs import fetch_prices, check_alerts


router = APIRouter(prefix="/trades", tags=["Trades"])
logger = logging.getLogger(__name__)


def trigger_background_price_and_alerts():
    """Helper function to run pricing and alerts sequentially in the background."""
    try:
        fetch_prices.run()
        check_alerts.run()
    except Exception as e:
        logger.error(f"Background price/alert trigger failed: {e}")


@router.get("/", response_model=List[TradeOut])
def get_trades(
    strategy_id: int = None,
    status: str = None,
    session: str = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    query = db.query(Trade).filter(Trade.user_id == current_user.id)
    if strategy_id:
        query = query.filter(Trade.strategy_id == strategy_id)
    if status:
        query = query.filter(Trade.status == status)
    if session:
        query = query.filter(Trade.forex_session == session)
    return query.order_by(Trade.opened_at.desc()).all()


@router.get("/import-template")
def download_import_template(
    strategy_id: int = Query(..., description="Strategy ID for rule-specific Excel template"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    xlsx_bytes, filename = trade_import_service.build_strategy_import_template(
        db=db,
        user_id=current_user.id,
        strategy_id=strategy_id,
    )
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/import")
def bulk_import_trades(
    strategy_id: int = Form(...),
    override_guardrails: bool = Form(True),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if not file.filename or not file.filename.lower().endswith(".xlsx"):
        raise HTTPException(status_code=400, detail="Only .xlsx Excel template files are supported.")
    file_bytes = file.file.read()
    return trade_import_service.import_trades_from_excel(
        db=db,
        user_id=current_user.id,
        strategy_id=strategy_id,
        file_bytes=file_bytes,
        override_guardrails=override_guardrails,
    )


@router.get("/{trade_id}", response_model=TradeOut)
def get_trade(
    trade_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    trade = db.query(Trade).filter(Trade.id == trade_id, Trade.user_id == current_user.id).first()
    if not trade:
        raise HTTPException(status_code=404, detail="Trade not found")
    return trade


@router.post("/", response_model=TradeOut)
def create_trade(
    trade_in: TradeCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    # 1. Save the trade normally
    new_trade = trade_service.create_trade(db, current_user.id, trade_in)

    # 2. Fire the price check and alert engine immediately in the background
    background_tasks.add_task(trigger_background_price_and_alerts)

    return new_trade


@router.put("/{trade_id}", response_model=TradeOut)
def update_trade(
    trade_id: int,
    trade_in: TradeUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    return trade_service.update_trade(db, current_user.id, trade_id, trade_in)


@router.delete("/{trade_id}", status_code=204)
def delete_trade(
    trade_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    trade = db.query(Trade).filter(Trade.id == trade_id, Trade.user_id == current_user.id).first()
    if not trade:
        raise HTTPException(status_code=404, detail="Trade not found")

    # Audit log the deletion (Before deleting the trade data)
    log_service.write(
        db, action="trade.delete", user_id=current_user.id,
        entity_type="trade", entity_id=trade_id,
        before={"status": trade.status, "direction": trade.direction}
    )

    # FIX FOR BUG 25: Clean up physical attachment files and rows
    attachment_service.delete_all_for_owner(db, owner_type='trade', owner_id=trade.id)

    db.delete(trade)
    db.commit()
    return None


@router.post("/{trade_id}/executions", response_model=TradeOut)
def add_trade_execution(
    trade_id: int,
    exec_in: TradeExecutionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    return trade_service.add_execution(db, current_user.id, trade_id, exec_in)


@router.post("/{trade_id}/swaps", response_model=TradeOut)
def add_trade_swap(
    trade_id: int,
    swap_in: TradeSwapCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return trade_service.add_swap(db, current_user.id, trade_id, swap_in)


@router.delete("/{trade_id}/swaps/{swap_id}", response_model=TradeOut)
def delete_trade_swap(
    trade_id: int,
    swap_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return trade_service.delete_swap(db, current_user.id, trade_id, swap_id)
