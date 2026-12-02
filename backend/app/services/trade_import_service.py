import io
import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from sqlalchemy.orm import Session

from app.models.instrument import Instrument
from app.models.strategy import Strategy, StrategyRule
from app.models.trade import Trade, TradeConditionCheck, TradeExecution
from app.schemas.trade import TradeConditionCheckCreate, TradeCreate
from app.services import log_service, pnl_service, risk_service, trade_service
from app.utils import cestr_rules
from app.utils.forex_sessions import get_forex_session

IST = timezone(timedelta(hours=5, minutes=30))
ZERO = Decimal("0")
CENT = Decimal("0.01")
FX_PREC = Decimal("0.0000000001")

EMOTIONS = ["calm", "anxious", "fomo", "overconfident", "frustrated"]
RULE_COL_RE = re.compile(r"^Rule\s*\[(\d+)\]\s*:", re.IGNORECASE)

BASE_HEADERS = [
    "opened_at_ist",
    "instrument_symbol",
    "direction",
    "size_lots",
    "entry_price",
    "stop_loss",
    "take_profit",
    "status",
    "exit_price",
    "closed_at_ist",
    "commission_usd",
    "fx_rate_to_usd",
    "emotion",
    "tags",
    "notes",
]


def _parse_ist_datetime(val: Any, field_name: str) -> Optional[datetime]:
    if val is None or (isinstance(val, str) and not val.strip()):
        return None
    if isinstance(val, datetime):
        dt = val
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=IST)
        return dt.astimezone(timezone.utc)
    if isinstance(val, date):
        return datetime(val.year, val.month, val.day, 0, 0, 0, tzinfo=IST).astimezone(timezone.utc)

    raw = str(val).strip()
    # Try ISO format first (supports YYYY-MM-DDTHH:MM:SS+05:30 or Z)
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=IST)
        return dt.astimezone(timezone.utc)
    except ValueError:
        pass

    for fmt in (
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%d-%m-%Y %H:%M:%S",
        "%d-%m-%Y %H:%M",
        "%d/%m/%Y %H:%M:%S",
        "%d/%m/%Y %H:%M",
        "%Y-%m-%d",
        "%d-%m-%Y",
        "%d/%m/%Y",
    ):
        try:
            dt = datetime.strptime(raw, fmt).replace(tzinfo=IST)
            return dt.astimezone(timezone.utc)
        except ValueError:
            continue

    raise ValueError(f"Invalid {field_name} '{raw}'. Use YYYY-MM-DD HH:MM (IST).")


def _parse_decimal(val: Any, field_name: str, required: bool = False, allow_zero: bool = False) -> Optional[Decimal]:
    if val is None or (isinstance(val, str) and not val.strip()):
        if required:
            raise ValueError(f"Missing required field '{field_name}'.")
        return None
    try:
        num = Decimal(str(val).strip())
    except (InvalidOperation, ValueError):
        raise ValueError(f"Invalid number for '{field_name}': '{val}'.")
    if allow_zero:
        if num < ZERO:
            raise ValueError(f"'{field_name}' must be >= 0.")
    else:
        if num <= ZERO:
            raise ValueError(f"'{field_name}' must be > 0.")
    return num


def _resolve_import_fx_rate(
    db: Session,
    instrument: Instrument,
    exit_price: Decimal,
    explicit_fx: Optional[Decimal],
) -> Tuple[Decimal, str]:
    if explicit_fx is not None:
        return explicit_fx.quantize(FX_PREC, rounding=ROUND_HALF_UP), "import"

    quote_ccy = (instrument.quote_ccy or "USD").strip().upper()
    if quote_ccy == "USD":
        return Decimal("1").quantize(FX_PREC), "import"

    # If the pair itself is USD/{CCY} or {CCY}/USD, derive exact rate from exit_price
    clean = (instrument.symbol or "").upper().replace("/", "").replace("=X", "")
    if clean == f"USD{quote_ccy}" and exit_price > ZERO:
        return (Decimal("1") / exit_price).quantize(FX_PREC, rounding=ROUND_HALF_UP), "implied"
    if clean == f"{quote_ccy}USD" and exit_price > ZERO:
        return exit_price.quantize(FX_PREC, rounding=ROUND_HALF_UP), "implied"

    # Fallback to cached FX rate (live or stale)
    try:
        cached_rate = pnl_service.get_usd_conversion_rate(db, quote_ccy, allow_stale=True)
        return cached_rate.quantize(FX_PREC, rounding=ROUND_HALF_UP), "stale"
    except ValueError:
        raise ValueError(
            f"No cached USD conversion rate for {quote_ccy} ({instrument.symbol}). "
            f"Fill 'fx_rate_to_usd' (quote->USD multiplier) on this row."
        )


def build_strategy_import_template(db: Session, user_id: int, strategy_id: int) -> Tuple[bytes, str]:
    strategy = db.query(Strategy).filter(
        Strategy.id == strategy_id,
        Strategy.user_id == user_id,
    ).first()
    if not strategy:
        raise HTTPException(status_code=404, detail="Strategy not found.")

    rules = (
        db.query(StrategyRule)
        .filter(StrategyRule.strategy_id == strategy_id)
        .order_by(StrategyRule.sort_order.asc(), StrategyRule.id.asc())
        .all()
    )
    instruments = (
        db.query(Instrument)
        .filter(Instrument.is_active.is_(True), Instrument.market_code == strategy.market)
        .order_by(Instrument.symbol.asc())
        .all()
    )

    wb = Workbook()

    # ---------------- Sheet 1: Trades_Import ----------------
    ws = wb.active
    ws.title = "Trades_Import"

    rule_headers = [f"Rule [{r.id}]: {r.label}" for r in rules]
    all_headers = BASE_HEADERS + rule_headers
    ws.append(all_headers)

    header_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    header_font = Font(name="Calibri", size=10, bold=True, color="22D3EE")
    rule_fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
    rule_font = Font(name="Calibri", size=10, bold=True, color="86EFAC")

    ws.freeze_panes = "A2"
    for col_idx, text_val in enumerate(all_headers, start=1):
        cell = ws.cell(row=1, column=col_idx)
        is_rule_col = col_idx > len(BASE_HEADERS)
        cell.fill = rule_fill if is_rule_col else header_fill
        cell.font = rule_font if is_rule_col else header_font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws.column_dimensions[get_column_letter(col_idx)].width = max(len(text_val) + 4, 16)

    # ---------------- Sheet 2: Instructions_&_Reference ----------------
    ws_ref = wb.create_sheet("Instructions_&_Reference")
    ws_ref.append(["Reaper's Journal — Bulk Trade Import Template", ""])
    ws_ref.append(["Strategy Name", strategy.name])
    ws_ref.append(["Strategy ID", strategy.id])
    ws_ref.append(["Market", strategy.market])
    ws_ref.append(["Timezone", "Asia/Kolkata (IST) — e.g. 2026-11-28 14:30"])
    ws_ref.append(["Guardrails", "Daily trade limit & risk hard-blocks are automatically overridden on bulk upload for historical trades."])
    ws_ref.append(["", ""])

    ws_ref.append(["Column", "Guide / Requirement"])
    guides = [
        ("opened_at_ist", "REQUIRED. Entry date & time in IST (YYYY-MM-DD HH:MM)."),
        ("instrument_symbol", "REQUIRED. Exact symbol from Active Instruments list below (e.g. EUR/USD)."),
        ("direction", "REQUIRED. 'long' or 'short'."),
        ("size_lots", "REQUIRED. Position size in lots (must be > 0, e.g. 0.10)."),
        ("entry_price", "REQUIRED. Entry price (> 0)."),
        ("stop_loss", "Optional. Initial stop loss price (> 0). Needed for R-Multiple."),
        ("take_profit", "Optional. Take profit target price (> 0)."),
        ("status", "Optional. 'closed' or 'open'. If blank: 'closed' when exit_price is filled, else 'open'."),
        ("exit_price", "Required if status is 'closed'. Exit price (> 0)."),
        ("closed_at_ist", "Optional for closed trades (defaults to opened_at_ist if blank). Must be >= opened_at_ist."),
        ("commission_usd", "Optional. Broker commission in USD (>= 0, default 0)."),
        ("fx_rate_to_usd", "Optional. Quote->USD rate for non-USD cross pairs (e.g. 0.006667 for JPY). Leave blank for USD pairs or USD/JPY."),
        ("emotion", "Optional. calm | anxious | fomo | overconfident | frustrated"),
        ("tags", "Optional. Comma-separated tags (e.g. breakout, london)."),
        ("notes", "Optional. Trade journal notes."),
        ("Rule [ID]: ...", "Optional. Enter PASS or FAIL for each strategy rule column."),
    ]
    for col_name, desc in guides:
        ws_ref.append([col_name, desc])

    ws_ref.append(["", ""])
    ws_ref.append(["Active Instruments (Valid Values)", "Quote CCY", "Pip Size", "Contract Size"])
    inst_start_row = ws_ref.max_row + 1
    for inst in instruments:
        ws_ref.append([inst.symbol, inst.quote_ccy, float(inst.pip_size), inst.contract_size])
    inst_end_row = ws_ref.max_row

    # Style Reference Sheet
    ws_ref["A1"].font = Font(name="Calibri", size=12, bold=True, color="0284C7")
    ws_ref.column_dimensions["A"].width = 34
    ws_ref.column_dimensions["B"].width = 76
    ws_ref.column_dimensions["C"].width = 14
    ws_ref.column_dimensions["D"].width = 16

    # ---------------- Data Validations on Trades_Import (rows 2..500) ----------------
    max_template_row = 500
    if instruments:
        dv_inst = DataValidation(
            type="list",
            formula1=f"='Instructions_&_Reference'!$A${inst_start_row}:$A${inst_end_row}",
            allow_blank=True,
        )
        ws.add_data_validation(dv_inst)
        dv_inst.add(f"B2:B{max_template_row}")

    dv_dir = DataValidation(type="list", formula1='"long,short"', allow_blank=True)
    ws.add_data_validation(dv_dir)
    dv_dir.add(f"C2:C{max_template_row}")

    dv_status = DataValidation(type="list", formula1='"closed,open"', allow_blank=True)
    ws.add_data_validation(dv_status)
    dv_status.add(f"H2:H{max_template_row}")

    dv_emotion = DataValidation(type="list", formula1=f'"{",".join(EMOTIONS)}"', allow_blank=True)
    ws.add_data_validation(dv_emotion)
    dv_emotion.add(f"M2:M{max_template_row}")

    if rules:
        for idx, r in enumerate(rules):
            col_letter = get_column_letter(len(BASE_HEADERS) + idx + 1)
            r_params = r.params or {}
            dt = r_params.get("data_type") or "boolean"
            if dt == "boolean":
                dv_rule = DataValidation(type="list", formula1='"PASS,FAIL"', allow_blank=True)
                ws.add_data_validation(dv_rule)
                dv_rule.add(f"{col_letter}2:{col_letter}{max_template_row}")
            elif dt == "choice" and r_params.get("options"):
                opts_csv = ",".join(str(o).replace('"', '') for o in r_params["options"])
                if len(opts_csv) < 240:
                    dv_opt = DataValidation(type="list", formula1=f'"{opts_csv}"', allow_blank=True)
                    ws.add_data_validation(dv_opt)
                    dv_opt.add(f"{col_letter}2:{col_letter}{max_template_row}")

    out = io.BytesIO()
    wb.save(out)
    safe_name = re.sub(r"[^A-Za-z0-9_-]+", "_", strategy.name).strip("_") or f"strategy_{strategy.id}"
    filename = f"reapers_import_template_{safe_name}.xlsx"
    return out.getvalue(), filename


def import_trades_from_excel(
    db: Session,
    user_id: int,
    strategy_id: int,
    file_bytes: bytes,
    override_guardrails: bool = True,
) -> Dict[str, Any]:
    strategy = db.query(Strategy).filter(
        Strategy.id == strategy_id,
        Strategy.user_id == user_id,
    ).first()
    if not strategy:
        raise HTTPException(status_code=404, detail="Strategy not found.")
    if not strategy.is_active:
        raise HTTPException(status_code=400, detail="Cannot import trades into an archived strategy.")

    try:
        wb = load_workbook(io.BytesIO(file_bytes), data_only=True)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid Excel file. Please upload a valid .xlsx template.")

    ws = wb["Trades_Import"] if "Trades_Import" in wb.sheetnames else wb.active
    rows_iter = list(ws.iter_rows(values_only=True))
    if not rows_iter or not any(rows_iter[0]):
        raise HTTPException(status_code=400, detail="Spreadsheet is empty.")

    raw_headers = [str(h).strip() if h is not None else "" for h in rows_iter[0]]
    col_index: Dict[str, int] = {}
    rule_col_map: Dict[int, int] = {}  # col_idx -> rule_id

    strategy_rules = db.query(StrategyRule).filter(StrategyRule.strategy_id == strategy_id).all()
    valid_rule_ids = {r.id for r in strategy_rules}
    rule_by_id = {r.id: r for r in strategy_rules}

    for idx, h in enumerate(raw_headers):
        if not h:
            continue
        m = RULE_COL_RE.match(h)
        if m:
            rid = int(m.group(1))
            if rid in valid_rule_ids:
                rule_col_map[idx] = rid
        else:
            col_index[h.lower()] = idx

    required_cols = {"opened_at_ist", "instrument_symbol", "direction", "size_lots", "entry_price"}
    missing_cols = sorted(required_cols - set(col_index.keys()))
    if missing_cols:
        raise HTTPException(
            status_code=400,
            detail=f"Template is missing required columns: {', '.join(missing_cols)}",
        )

    # Load all instruments (match case-insensitively by symbol or provider_symbol)
    all_insts = db.query(Instrument).all()
    inst_by_sym: Dict[str, Instrument] = {}
    for inst in all_insts:
        inst_by_sym[inst.symbol.strip().upper()] = inst
        if inst.provider_symbol:
            inst_by_sym[inst.provider_symbol.strip().upper()] = inst

    parsed_rows: List[Dict[str, Any]] = []
    errors: List[str] = []

    def cell(row_tuple, key: str):
        cidx = col_index.get(key)
        if cidx is None or cidx >= len(row_tuple):
            return None
        return row_tuple[cidx]

    def first_non_empty(row_tuple, *keys: str):
        for k in keys:
            v = cell(row_tuple, k)
            if v is not None and str(v).strip() != "":
                return v
        return None

    # Phase 1: Validate every non-empty row before writing anything
    for excel_row_num, row in enumerate(rows_iter[1:], start=2):
        if not any(v is not None and str(v).strip() != "" for v in row):
            continue  # Skip completely blank rows

        try:
            opened_utc = _parse_ist_datetime(cell(row, "opened_at_ist"), "opened_at_ist")
            if opened_utc is None:
                raise ValueError("Missing required 'opened_at_ist'.")

            raw_sym = cell(row, "instrument_symbol")
            if not raw_sym or not str(raw_sym).strip():
                raise ValueError("Missing required 'instrument_symbol'.")
            sym_key = str(raw_sym).strip().upper()
            inst = inst_by_sym.get(sym_key)
            if not inst:
                raise ValueError(f"Unknown instrument '{raw_sym}'. Add it in Settings -> Instruments first.")

            raw_dir = str(cell(row, "direction") or "").strip().lower()
            if raw_dir not in ("long", "short"):
                raise ValueError("Invalid 'direction'. Must be 'long' or 'short'.")

            size_d = _parse_decimal(cell(row, "size_lots"), "size_lots", required=True)
            size_q = size_d.quantize(CENT, rounding=ROUND_HALF_UP)
            if size_q <= ZERO:
                raise ValueError("'size_lots' must be >= 0.01.")

            entry_d = _parse_decimal(cell(row, "entry_price"), "entry_price", required=True)
            sl_d = _parse_decimal(cell(row, "stop_loss"), "stop_loss", required=False)
            tp_d = _parse_decimal(cell(row, "take_profit"), "take_profit", required=False)
            exit_d = _parse_decimal(cell(row, "exit_price"), "exit_price", required=False)
            commission_d = (
                _parse_decimal(
                    first_non_empty(row, "commission_usd", "commission", "fees_usd", "fee_usd", "fees"),
                    "commission_usd",
                    required=False,
                    allow_zero=True,
                ) or ZERO
            ).quantize(CENT, rounding=ROUND_HALF_UP)
            fx_d = _parse_decimal(cell(row, "fx_rate_to_usd"), "fx_rate_to_usd", required=False)

            raw_status = str(cell(row, "status") or "").strip().lower()
            if not raw_status:
                status_val = "closed" if exit_d is not None else "open"
            elif raw_status in ("open", "closed"):
                status_val = raw_status
            else:
                raise ValueError("Invalid 'status'. Must be 'open' or 'closed'.")

            closed_utc: Optional[datetime] = None
            fx_rate_resolved: Optional[Decimal] = None
            fx_source: Optional[str] = None

            if status_val == "closed":
                if exit_d is None:
                    raise ValueError("'exit_price' is required when status is 'closed'.")
                closed_utc = _parse_ist_datetime(cell(row, "closed_at_ist"), "closed_at_ist") or opened_utc
                if closed_utc < opened_utc:
                    raise ValueError("'closed_at_ist' cannot be earlier than 'opened_at_ist'.")
                fx_rate_resolved, fx_source = _resolve_import_fx_rate(db, inst, exit_d, fx_d)

            raw_emotion = str(cell(row, "emotion") or "").strip().lower()
            emotion_val = raw_emotion if raw_emotion else None

            raw_tags = cell(row, "tags")
            tags_list = [t.strip() for t in str(raw_tags).split(",") if t.strip()] if raw_tags else []

            notes_raw = cell(row, "notes")
            notes_val = str(notes_raw).strip() if notes_raw is not None and str(notes_raw).strip() != "" else None

            checks: List[TradeConditionCheckCreate] = []
            for cidx, rid in rule_col_map.items():
                if cidx >= len(row):
                    continue
                rval = row[cidx]
                if rval is None or str(rval).strip() == "":
                    continue
                raw_str = str(rval).strip()
                sval = raw_str.lower()
                rule_obj = rule_by_id.get(rid)
                dt = ((rule_obj.params or {}).get("data_type") or "boolean") if rule_obj else "boolean"

                if dt == "boolean":
                    passed_val, clean_val, _ = cestr_rules.evaluate_rule_check(rule_obj, raw_str, None)
                    if sval not in ("pass", "true", "yes", "1", "y", "fail", "false", "no", "0", "n") and clean_val not in (
                        (rule_obj.params or {}).get("true_label"),
                        (rule_obj.params or {}).get("false_label"),
                    ):
                        raise ValueError(f"Invalid rule value '{rval}' in column '{raw_headers[cidx]}'. Use PASS or FAIL.")
                    checks.append(TradeConditionCheckCreate(rule_id=rid, passed=passed_val, actual_value=clean_val))
                else:
                    if sval in ("pass", "true", "yes"):
                        checks.append(TradeConditionCheckCreate(rule_id=rid, passed=True))
                    elif sval in ("fail", "false", "no"):
                        checks.append(TradeConditionCheckCreate(rule_id=rid, passed=False))
                    else:
                        passed_val, clean_val, _ = cestr_rules.evaluate_rule_check(rule_obj, raw_str, None)
                        checks.append(TradeConditionCheckCreate(rule_id=rid, passed=passed_val, actual_value=clean_val))

            parsed_rows.append({
                "excel_row": excel_row_num,
                "opened_utc": opened_utc,
                "closed_utc": closed_utc,
                "instrument": inst,
                "direction": raw_dir,
                "size": size_q,
                "entry_price": entry_d,
                "stop_loss": sl_d,
                "take_profit": tp_d,
                "status": status_val,
                "exit_price": exit_d,
                "commission": commission_d,
                "fx_rate": fx_rate_resolved,
                "fx_source": fx_source,
                "emotion": emotion_val,
                "tags": tags_list,
                "notes": notes_val,
                "checks": checks,
            })
        except ValueError as ve:
            errors.append(f"Row {excel_row_num}: {ve}")

    if errors:
        raise HTTPException(
            status_code=400,
            detail="Import failed validation:\n" + "\n".join(errors[:25]),
        )

    if not parsed_rows:
        raise HTTPException(status_code=400, detail="No trade rows found in the uploaded file.")

    # Phase 2: Insert chronologically in a single transaction
    parsed_rows.sort(key=lambda r: (r["opened_utc"], r["excel_row"]))
    open_count = 0
    closed_count = 0
    imported_ids: List[int] = []

    try:
        for item in parsed_rows:
            inst = item["instrument"]
            eval_model = TradeCreate(
                strategy_id=strategy_id,
                instrument_id=inst.id,
                direction=item["direction"],
                entry_price=float(item["entry_price"]),
                size=float(item["size"]),
                stop_loss=float(item["stop_loss"]) if item["stop_loss"] is not None else None,
                take_profit=float(item["take_profit"]) if item["take_profit"] is not None else None,
                commission=float(item["commission"]),
                fees=0.0,
                opened_at=item["opened_utc"],
                condition_checks=item["checks"],
            )

            violations = trade_service._evaluate_rule_violations(db, strategy_id, eval_model)

            # Only enforce Hard Block guardrails if user explicitly opted NOT to override
            if not override_guardrails:
                risk_violations, enforcement_mode = risk_service.evaluate_trade_risk(
                    db=db,
                    user_id=user_id,
                    strategy_id=strategy_id,
                    trade_payload={
                        "instrument_id": inst.id,
                        "direction": item["direction"],
                        "entry_price": float(item["entry_price"]),
                        "stop_loss": float(item["stop_loss"]) if item["stop_loss"] is not None else None,
                        "take_profit": float(item["take_profit"]) if item["take_profit"] is not None else None,
                        "size": float(item["size"]),
                    },
                )
                if enforcement_mode == "block" and risk_violations:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Row {item['excel_row']} blocked by strategy guardrails: " + " | ".join(risk_violations.values()),
                    )
                violations.update(risk_violations)

            new_trade = Trade(
                user_id=user_id,
                strategy_id=strategy_id,
                instrument_id=inst.id,
                direction=item["direction"],
                status=item["status"],
                entry_price=item["entry_price"],
                size=item["size"],
                stop_loss=item["stop_loss"],
                initial_stop_loss=item["stop_loss"],
                take_profit=item["take_profit"],
                opened_at=item["opened_utc"],
                closed_at=item["closed_utc"],
                exit_price=item["exit_price"],
                commission=item["commission"],
                fees=ZERO,
                notes=item["notes"],
                tags=item["tags"],
                emotion=item["emotion"],
                forex_session=get_forex_session(item["opened_utc"]),
                rule_violations=violations,
            )
            db.add(new_trade)
            db.flush()

            db.add(TradeExecution(
                trade_id=new_trade.id,
                execution_type="entry",
                price=item["entry_price"],
                size=item["size"],
                executed_at=item["opened_utc"],
                note="Bulk import",
            ))

            if item["status"] == "closed":
                db.add(TradeExecution(
                    trade_id=new_trade.id,
                    execution_type="exit",
                    price=item["exit_price"],
                    size=item["size"],
                    executed_at=item["closed_utc"],
                    exchange_rate=item["fx_rate"],
                    rate_source=item["fx_source"],
                    note="Bulk import",
                ))
                db.flush()
                trade_service._recalculate_trade_metrics(db, new_trade, inst)
                closed_count += 1
            else:
                open_count += 1

            for ck in item["checks"]:
                db.add(TradeConditionCheck(
                    trade_id=new_trade.id,
                    rule_id=ck.rule_id,
                    passed=ck.passed,
                    actual_value=ck.actual_value,
                    note=ck.note,
                ))

            imported_ids.append(new_trade.id)

        log_service.write(
            db,
            action="trade.bulk_import",
            user_id=user_id,
            entity_type="strategy",
            entity_id=strategy_id,
            after={
                "imported_count": len(imported_ids),
                "closed_count": closed_count,
                "open_count": open_count,
                "override_guardrails": override_guardrails,
            },
        )
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Bulk import failed: {str(e)}")

    return {
        "strategy_id": strategy_id,
        "imported_count": len(imported_ids),
        "closed_count": closed_count,
        "open_count": open_count,
        "override_guardrails": override_guardrails,
    }
