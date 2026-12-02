import io
import math
import re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.attachment import Attachment
from app.models.instrument import Instrument
from app.models.study import InstrumentStudy, StudySample
from app.schemas.study import StudyCreate, StudySampleCreate, StudySampleUpdate, StudyUpdate
from app.services import attachment_service, log_service
from app.utils.forex_sessions import get_forex_session

IST = timezone(timedelta(hours=5, minutes=30))
TIMEFRAME_ORDER = ["M1", "M5", "M15", "M30", "H1", "H4", "D1", "W1"]
SESSION_ORDER = ["Sydney", "Tokyo", "London", "London_NY_Overlap", "New_York"]
REGIME_OPTIONS = ["Trending", "Sideways", "Volatile", "Breakout", "Reversal"]


def _to_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _fmt_ist_date(dt: Optional[datetime]) -> Optional[str]:
    u = _to_utc(dt)
    return u.astimezone(IST).strftime("%Y-%m-%d") if u else None


def _fmt_ist_human(dt: Optional[datetime]) -> str:
    u = _to_utc(dt)
    return u.astimezone(IST).strftime("%Y-%m-%d %H:%M") if u else ""


def _fmt_num(val: float) -> str:
    return str(int(val)) if float(val).is_integer() else f"{val:g}"


def _parse_primary_value(metric: dict, raw_val: Any) -> Tuple[str, Optional[Decimal]]:
    dt = (metric or {}).get("data_type") or "text"
    unit = (metric or {}).get("unit") or ("%" if dt == "percent" else "")
    raw_str = str(raw_val).strip()
    if not raw_str:
        raise HTTPException(status_code=400, detail="Primary value cannot be empty.")

    if dt in ("percent", "number"):
        cleaned = raw_str
        if unit and cleaned.lower().endswith(unit.lower()):
            cleaned = cleaned[: -len(unit)].strip()
        cleaned = cleaned.rstrip("%").strip()
        try:
            dec = Decimal(cleaned)
            fval = float(dec)
            if not math.isfinite(fval):
                raise ValueError
        except (InvalidOperation, ValueError):
            raise HTTPException(
                status_code=400,
                detail=f"'{raw_str}' is not a valid number for metric '{metric.get('label', 'Value')}'.",
            )
        return _fmt_num(fval), dec.quantize(Decimal("0.000001"))

    if dt == "boolean":
        low = raw_str.lower()
        if low in ("true", "yes", "1", "y", "pass"):
            return "Yes", None
        if low in ("false", "no", "0", "n", "fail"):
            return "No", None
        raise HTTPException(status_code=400, detail=f"Invalid boolean value '{raw_str}'. Use Yes or No.")

    if dt == "choice":
        options = [str(o).strip() for o in (metric.get("options") or []) if str(o).strip()]
        opt_map = {o.lower(): o for o in options}
        if options and raw_str.lower() in opt_map:
            return opt_map[raw_str.lower()], None
        return raw_str[:120], None

    return raw_str[:250], None


def _percentile(sorted_vals: List[float], p: float) -> Optional[float]:
    if not sorted_vals:
        return None
    if len(sorted_vals) == 1:
        return round(sorted_vals[0], 3)
    k = (len(sorted_vals) - 1) * (p / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return round(sorted_vals[int(k)], 3)
    return round(sorted_vals[f] + (k - f) * (sorted_vals[c] - sorted_vals[f]), 3)


def _auto_bucket_size(vals: List[float], data_type: str, configured: Optional[float]) -> float:
    if configured and configured > 0:
        return float(configured)
    if not vals:
        return 10.0
    mn, mx = min(vals), max(vals)
    span = mx - mn
    all_int = all(float(v).is_integer() for v in vals)
    if all_int and span <= 12:
        return 1.0
    if data_type == "percent" and mn >= 0 and mx <= 100:
        return 10.0
    if span <= 0:
        return 1.0
    raw_step = span / 8.0
    mag = 10 ** math.floor(math.log10(raw_step))
    norm = raw_step / mag
    if norm <= 1.2:
        step = 1.0 * mag
    elif norm <= 2.5:
        step = 2.0 * mag
    elif norm <= 6.0:
        step = 5.0 * mag
    else:
        step = 10.0 * mag
    return round(step, 6)


def _build_numeric_histogram(vals: List[float], data_type: str, unit: str, configured_bucket: Optional[float]) -> List[Dict[str, Any]]:
    if not vals:
        return []
    n = len(vals)
    step = _auto_bucket_size(vals, data_type, configured_bucket)
    suffix = "%" if data_type == "percent" else (f" {unit}" if unit else "")

    # Exact integer value bars when step == 1 and all values are integers
    if abs(step - 1.0) < 1e-9 and all(float(v).is_integer() for v in vals):
        counts = Counter(int(v) for v in vals)
        out = []
        for k in sorted(counts.keys()):
            cnt = counts[k]
            out.append({
                "bucket": f"{k}{suffix}",
                "count": cnt,
                "pct": round((cnt / n) * 100.0, 1),
            })
        return out

    bucket_counts: Dict[int, int] = defaultdict(int)
    for v in vals:
        idx = int(math.floor(v / step))
        bucket_counts[idx] += 1

    min_idx = min(bucket_counts.keys())
    max_idx = max(bucket_counts.keys())
    # Fill intermediate empty buckets if total bars <= 20 for a clean bell-curve visual
    indices = list(range(min_idx, max_idx + 1)) if (max_idx - min_idx) <= 20 else sorted(bucket_counts.keys())

    out = []
    for idx in indices:
        lo = round(idx * step, 4)
        hi = round((idx + 1) * step, 4)
        cnt = bucket_counts.get(idx, 0)
        out.append({
            "bucket": f"{_fmt_num(lo)}–{_fmt_num(hi)}{suffix}",
            "count": cnt,
            "pct": round((cnt / n) * 100.0, 1),
        })
    return out


def _serialize_study(
    study: InstrumentStudy,
    inst_map: Dict[int, str],
    agg_map: Dict[int, Tuple[int, Optional[datetime], Optional[datetime]]],
) -> Dict[str, Any]:
    cnt, min_dt, max_dt = agg_map.get(study.id, (0, None, None))
    return {
        "id": study.id,
        "user_id": study.user_id,
        "instrument_id": study.instrument_id,
        "instrument_symbol": inst_map.get(study.instrument_id, f"#{study.instrument_id}"),
        "name": study.name,
        "category": study.category or "Custom",
        "description": study.description,
        "timeframes": list(study.timeframes or []),
        "primary_metric": study.primary_metric or {"label": "Value", "data_type": "number"},
        "extra_fields": list(study.extra_fields or []),
        "conclusions": study.conclusions,
        "is_active": bool(study.is_active),
        "sample_count": cnt,
        "date_from_ist": _fmt_ist_date(min_dt),
        "date_to_ist": _fmt_ist_date(max_dt),
        "created_at": study.created_at,
        "updated_at": study.updated_at,
    }


def list_studies(db: Session, user_id: int, instrument_id: Optional[int] = None) -> List[Dict[str, Any]]:
    query = db.query(InstrumentStudy).filter(InstrumentStudy.user_id == user_id)
    if instrument_id:
        query = query.filter(InstrumentStudy.instrument_id == instrument_id)
    studies = query.order_by(InstrumentStudy.is_active.desc(), InstrumentStudy.updated_at.desc(), InstrumentStudy.id.desc()).all()
    if not studies:
        return []

    inst_ids = {s.instrument_id for s in studies}
    inst_map = {i.id: i.symbol for i in db.query(Instrument.id, Instrument.symbol).filter(Instrument.id.in_(inst_ids)).all()}

    study_ids = [s.id for s in studies]
    agg_rows = (
        db.query(
            StudySample.study_id,
            func.count(StudySample.id),
            func.min(StudySample.observed_at),
            func.max(StudySample.observed_at),
        )
        .filter(StudySample.study_id.in_(study_ids))
        .group_by(StudySample.study_id)
        .all()
    )
    agg_map = {sid: (int(cnt), mn, mx) for sid, cnt, mn, mx in agg_rows}

    return [_serialize_study(s, inst_map, agg_map) for s in studies]


def get_study_or_404(db: Session, user_id: int, study_id: int) -> InstrumentStudy:
    study = db.query(InstrumentStudy).filter(
        InstrumentStudy.id == study_id,
        InstrumentStudy.user_id == user_id,
    ).first()
    if not study:
        raise HTTPException(status_code=404, detail="Study not found")
    return study


def get_study_detail(db: Session, user_id: int, study_id: int) -> Dict[str, Any]:
    study = get_study_or_404(db, user_id, study_id)
    inst = db.query(Instrument).filter(Instrument.id == study.instrument_id).first()
    inst_map = {study.instrument_id: inst.symbol if inst else f"#{study.instrument_id}"}
    agg = (
        db.query(func.count(StudySample.id), func.min(StudySample.observed_at), func.max(StudySample.observed_at))
        .filter(StudySample.study_id == study.id)
        .one()
    )
    agg_map = {study.id: (int(agg[0] or 0), agg[1], agg[2])}
    return _serialize_study(study, inst_map, agg_map)


def create_study(db: Session, user_id: int, payload: StudyCreate) -> Dict[str, Any]:
    inst = db.query(Instrument).filter(Instrument.id == payload.instrument_id).first()
    if not inst:
        raise HTTPException(status_code=400, detail="Invalid instrument.")

    metric = payload.primary_metric.model_dump()
    if metric["data_type"] == "percent" and not metric.get("unit"):
        metric["unit"] = "%"
    if metric["data_type"] == "choice":
        metric["options"] = [o.strip() for o in (metric.get("options") or []) if o.strip()]
        if not metric["options"]:
            raise HTTPException(status_code=400, detail="Choice metric requires at least one option.")

    clean_extras = []
    seen_keys = set()
    for ef in payload.extra_fields:
        k = re.sub(r"[^a-z0-9_]+", "_", ef.key.strip().lower()).strip("_") or f"field_{len(clean_extras) + 1}"
        if k in seen_keys:
            continue
        seen_keys.add(k)
        d = ef.model_dump()
        d["key"] = k
        d["options"] = [o.strip() for o in (d.get("options") or []) if o.strip()]
        clean_extras.append(d)

    study = InstrumentStudy(
        user_id=user_id,
        instrument_id=payload.instrument_id,
        name=payload.name.strip(),
        category=(payload.category or "Custom").strip(),
        description=payload.description.strip() if payload.description else None,
        timeframes=[tf.strip().upper() for tf in payload.timeframes if tf.strip()],
        primary_metric=metric,
        extra_fields=clean_extras,
        conclusions=payload.conclusions.strip() if payload.conclusions else None,
    )
    db.add(study)
    db.flush()

    log_service.write(
        db, action="study.create", user_id=user_id,
        entity_type="instrument_study", entity_id=study.id,
        after={"name": study.name, "instrument": inst.symbol, "category": study.category},
    )
    db.commit()
    db.refresh(study)
    return get_study_detail(db, user_id, study.id)


def update_study(db: Session, user_id: int, study_id: int, payload: StudyUpdate) -> Dict[str, Any]:
    study = get_study_or_404(db, user_id, study_id)
    data = payload.model_dump(exclude_unset=True)

    if "name" in data and data["name"] is not None:
        study.name = data["name"].strip()
    if "category" in data and data["category"] is not None:
        study.category = data["category"].strip() or "Custom"
    if "description" in data:
        study.description = data["description"].strip() if data["description"] else None
    if "timeframes" in data and data["timeframes"] is not None:
        study.timeframes = [tf.strip().upper() for tf in data["timeframes"] if tf.strip()]
    if "primary_metric" in data and data["primary_metric"] is not None:
        metric = data["primary_metric"]
        if metric.get("data_type") == "percent" and not metric.get("unit"):
            metric["unit"] = "%"
        study.primary_metric = metric
    if "extra_fields" in data and data["extra_fields"] is not None:
        study.extra_fields = data["extra_fields"]
    if "conclusions" in data:
        study.conclusions = data["conclusions"].strip() if data["conclusions"] else None
    if "is_active" in data and data["is_active"] is not None:
        study.is_active = bool(data["is_active"])

    db.flush()
    log_service.write(
        db, action="study.update", user_id=user_id,
        entity_type="instrument_study", entity_id=study.id,
        after={"name": study.name},
    )
    db.commit()
    return get_study_detail(db, user_id, study.id)


def delete_study(db: Session, user_id: int, study_id: int) -> None:
    study = get_study_or_404(db, user_id, study_id)
    sample_ids = [r[0] for r in db.query(StudySample.id).filter(StudySample.study_id == study.id).all()]
    for sid in sample_ids:
        attachment_service.delete_all_for_owner(db, owner_type="study_sample", owner_id=sid)

    log_service.write(
        db, action="study.delete", user_id=user_id,
        entity_type="instrument_study", entity_id=study.id,
        before={"name": study.name, "sample_count": len(sample_ids)},
    )
    db.delete(study)
    db.commit()


def list_samples(
    db: Session,
    user_id: int,
    study_id: int,
    timeframe: Optional[str] = None,
    session: Optional[str] = None,
    regime: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> List[Dict[str, Any]]:
    get_study_or_404(db, user_id, study_id)
    query = _filtered_sample_query(db, study_id, timeframe, session, regime, start_date, end_date)
    samples = query.order_by(StudySample.observed_at.desc(), StudySample.id.desc()).all()
    if not samples:
        return []

    sample_ids = [s.id for s in samples]
    att_counts = dict(
        db.query(Attachment.owner_id, func.count(Attachment.id))
        .filter(Attachment.owner_type == "study_sample", Attachment.owner_id.in_(sample_ids))
        .group_by(Attachment.owner_id)
        .all()
    )

    return [
        {
            "id": s.id,
            "study_id": s.study_id,
            "user_id": s.user_id,
            "observed_at": s.observed_at,
            "timeframe": s.timeframe,
            "forex_session": s.forex_session,
            "market_regime": s.market_regime,
            "primary_value": s.primary_value,
            "primary_numeric": float(s.primary_numeric) if s.primary_numeric is not None else None,
            "extra_values": s.extra_values or {},
            "notes": s.notes,
            "attachment_count": int(att_counts.get(s.id, 0)),
            "created_at": s.created_at,
        }
        for s in samples
    ]


def _filtered_sample_query(
    db: Session,
    study_id: int,
    timeframe: Optional[str] = None,
    session: Optional[str] = None,
    regime: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
):
    query = db.query(StudySample).filter(StudySample.study_id == study_id)
    if timeframe:
        query = query.filter(StudySample.timeframe == timeframe.strip().upper())
    if session:
        query = query.filter(StudySample.forex_session == session.strip())
    if regime:
        query = query.filter(StudySample.market_regime == regime.strip())
    if start_date:
        try:
            d = date.fromisoformat(start_date.strip())
            start_utc = datetime(d.year, d.month, d.day, 0, 0, 0, tzinfo=IST).astimezone(timezone.utc)
            query = query.filter(StudySample.observed_at >= start_utc)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid start_date. Use YYYY-MM-DD.")
    if end_date:
        try:
            d = date.fromisoformat(end_date.strip())
            end_utc = datetime(d.year, d.month, d.day, 23, 59, 59, 999999, tzinfo=IST).astimezone(timezone.utc)
            query = query.filter(StudySample.observed_at <= end_utc)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid end_date. Use YYYY-MM-DD.")
    return query


def create_sample(db: Session, user_id: int, study_id: int, payload: StudySampleCreate) -> Dict[str, Any]:
    study = get_study_or_404(db, user_id, study_id)
    obs_utc = _to_utc(payload.observed_at) or datetime.now(timezone.utc)
    clean_val, numeric_val = _parse_primary_value(study.primary_metric or {}, payload.primary_value)

    clean_extra = {k: str(v).strip() for k, v in (payload.extra_values or {}).items() if v is not None and str(v).strip() != ""}
    sample = StudySample(
        study_id=study.id,
        user_id=user_id,
        observed_at=obs_utc,
        timeframe=(payload.timeframe or "H1").strip().upper(),
        forex_session=get_forex_session(obs_utc),
        market_regime=payload.market_regime.strip() if payload.market_regime and payload.market_regime.strip() else None,
        primary_value=clean_val,
        primary_numeric=numeric_val,
        extra_values=clean_extra,
        notes=payload.notes.strip() if payload.notes and payload.notes.strip() else None,
    )
    db.add(sample)
    db.commit()
    db.refresh(sample)
    return {
        "id": sample.id,
        "study_id": sample.study_id,
        "user_id": sample.user_id,
        "observed_at": sample.observed_at,
        "timeframe": sample.timeframe,
        "forex_session": sample.forex_session,
        "market_regime": sample.market_regime,
        "primary_value": sample.primary_value,
        "primary_numeric": float(sample.primary_numeric) if sample.primary_numeric is not None else None,
        "extra_values": sample.extra_values or {},
        "notes": sample.notes,
        "attachment_count": 0,
        "created_at": sample.created_at,
    }


def update_sample(db: Session, user_id: int, study_id: int, sample_id: int, payload: StudySampleUpdate) -> Dict[str, Any]:
    study = get_study_or_404(db, user_id, study_id)
    sample = db.query(StudySample).filter(
        StudySample.id == sample_id,
        StudySample.study_id == study.id,
        StudySample.user_id == user_id,
    ).first()
    if not sample:
        raise HTTPException(status_code=404, detail="Sample not found")

    data = payload.model_dump(exclude_unset=True)
    if "observed_at" in data and data["observed_at"] is not None:
        obs_utc = _to_utc(data["observed_at"])
        sample.observed_at = obs_utc
        sample.forex_session = get_forex_session(obs_utc)
    if "timeframe" in data and data["timeframe"] is not None:
        sample.timeframe = data["timeframe"].strip().upper()
    if "market_regime" in data:
        sample.market_regime = data["market_regime"].strip() if data["market_regime"] and data["market_regime"].strip() else None
    if "primary_value" in data and data["primary_value"] is not None:
        clean_val, numeric_val = _parse_primary_value(study.primary_metric or {}, data["primary_value"])
        sample.primary_value = clean_val
        sample.primary_numeric = numeric_val
    if "extra_values" in data and data["extra_values"] is not None:
        sample.extra_values = {k: str(v).strip() for k, v in data["extra_values"].items() if v is not None and str(v).strip() != ""}
    if "notes" in data:
        sample.notes = data["notes"].strip() if data["notes"] and data["notes"].strip() else None

    db.commit()
    db.refresh(sample)
    att_count = db.query(func.count(Attachment.id)).filter(
        Attachment.owner_type == "study_sample", Attachment.owner_id == sample.id
    ).scalar() or 0
    return {
        "id": sample.id,
        "study_id": sample.study_id,
        "user_id": sample.user_id,
        "observed_at": sample.observed_at,
        "timeframe": sample.timeframe,
        "forex_session": sample.forex_session,
        "market_regime": sample.market_regime,
        "primary_value": sample.primary_value,
        "primary_numeric": float(sample.primary_numeric) if sample.primary_numeric is not None else None,
        "extra_values": sample.extra_values or {},
        "notes": sample.notes,
        "attachment_count": int(att_count),
        "created_at": sample.created_at,
    }


def delete_sample(db: Session, user_id: int, study_id: int, sample_id: int) -> None:
    get_study_or_404(db, user_id, study_id)
    sample = db.query(StudySample).filter(
        StudySample.id == sample_id,
        StudySample.study_id == study_id,
        StudySample.user_id == user_id,
    ).first()
    if not sample:
        raise HTTPException(status_code=404, detail="Sample not found")

    attachment_service.delete_all_for_owner(db, owner_type="study_sample", owner_id=sample.id)
    db.delete(sample)
    db.commit()


def get_study_summary(
    db: Session,
    user_id: int,
    study_id: int,
    timeframe: Optional[str] = None,
    session: Optional[str] = None,
    regime: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> Dict[str, Any]:
    study = get_study_or_404(db, user_id, study_id)
    metric = study.primary_metric or {"label": "Value", "data_type": "number"}
    dt = metric.get("data_type") or "number"
    unit = metric.get("unit") or ("%" if dt == "percent" else "")
    is_numeric = dt in ("percent", "number")

    samples = (
        _filtered_sample_query(db, study.id, timeframe, session, regime, start_date, end_date)
        .order_by(StudySample.observed_at.asc(), StudySample.id.asc())
        .all()
    )

    n = len(samples)
    if n == 0:
        return {
            "sample_count": 0,
            "is_numeric": is_numeric,
            "unit": unit,
            "date_from_ist": None,
            "date_to_ist": None,
            "timeframes_observed": [],
            "numeric_stats": None,
            "peak_bucket": None,
            "histogram": [],
            "timeframe_breakdown": [],
            "session_breakdown": [],
            "regime_breakdown": [],
            "extra_field_summaries": [],
        }

    obs_times = [s.observed_at for s in samples if s.observed_at is not None]
    date_from = _fmt_ist_date(min(obs_times)) if obs_times else None
    date_to = _fmt_ist_date(max(obs_times)) if obs_times else None
    tfs_seen = sorted(
        {s.timeframe for s in samples if s.timeframe},
        key=lambda x: TIMEFRAME_ORDER.index(x) if x in TIMEFRAME_ORDER else 99,
    )

    numeric_stats = None
    histogram: List[Dict[str, Any]] = []

    if is_numeric:
        vals = sorted(float(s.primary_numeric) for s in samples if s.primary_numeric is not None)
        if vals:
            mean_v = sum(vals) / len(vals)
            numeric_stats = {
                "min": round(vals[0], 3),
                "max": round(vals[-1], 3),
                "mean": round(mean_v, 3),
                "median": _percentile(vals, 50),
                "p25": _percentile(vals, 25),
                "p75": _percentile(vals, 75),
                "p85": _percentile(vals, 85),
                "p90": _percentile(vals, 90),
            }
            histogram = _build_numeric_histogram(vals, dt, unit, metric.get("bucket_size"))
    else:
        counts = Counter(s.primary_value for s in samples)
        ordered_keys = list(metric.get("options") or [])
        for k, _ in counts.most_common():
            if k not in ordered_keys:
                ordered_keys.append(k)
        for k in ordered_keys:
            cnt = counts.get(k, 0)
            if cnt > 0:
                histogram.append({
                    "bucket": k,
                    "count": cnt,
                    "pct": round((cnt / n) * 100.0, 1),
                })

    peak_bucket = max(histogram, key=lambda b: b["count"]) if histogram else None

    def _group_breakdown(key_fn, sort_order: Optional[List[str]] = None) -> List[Dict[str, Any]]:
        buckets: Dict[str, List[StudySample]] = defaultdict(list)
        for s in samples:
            k = key_fn(s)
            if k:
                buckets[k].append(s)

        keys = list(buckets.keys())
        if sort_order:
            keys.sort(key=lambda x: sort_order.index(x) if x in sort_order else 99)
        else:
            keys.sort(key=lambda x: -len(buckets[x]))

        rows = []
        for k in keys:
            grp = buckets[k]
            row: Dict[str, Any] = {
                "group": k,
                "count": len(grp),
                "share_pct": round((len(grp) / n) * 100.0, 1),
            }
            if is_numeric:
                gvals = sorted(float(s.primary_numeric) for s in grp if s.primary_numeric is not None)
                if gvals:
                    row.update({
                        "mean": round(sum(gvals) / len(gvals), 3),
                        "median": _percentile(gvals, 50),
                        "p75": _percentile(gvals, 75),
                        "p85": _percentile(gvals, 85),
                        "min": round(gvals[0], 3),
                        "max": round(gvals[-1], 3),
                    })
            else:
                top_val, top_cnt = Counter(s.primary_value for s in grp).most_common(1)[0]
                row["top_value"] = top_val
                row["top_share_pct"] = round((top_cnt / len(grp)) * 100.0, 1)
            rows.append(row)
        return rows

    # Summarize secondary/context fields (e.g., Outcome: Continued 74% vs Reversed 26%)
    extra_summaries = []
    for ef in (study.extra_fields or []):
        ekey = ef.get("key")
        elabel = ef.get("label") or ekey
        edt = ef.get("data_type") or "text"
        eunit = ef.get("unit") or ("%" if edt == "percent" else "")
        raw_vals = [
            str((s.extra_values or {}).get(ekey)).strip()
            for s in samples
            if (s.extra_values or {}).get(ekey) not in (None, "")
        ]
        if not raw_vals:
            continue
        if edt in ("number", "percent"):
            nums = []
            for rv in raw_vals:
                try:
                    nums.append(float(rv.rstrip("%").strip()))
                except ValueError:
                    pass
            if nums:
                nums.sort()
                extra_summaries.append({
                    "key": ekey,
                    "label": elabel,
                    "data_type": edt,
                    "unit": eunit,
                    "count": len(nums),
                    "mean": round(sum(nums) / len(nums), 3),
                    "median": _percentile(nums, 50),
                    "p85": _percentile(nums, 85),
                })
        else:
            cnts = Counter(raw_vals)
            extra_summaries.append({
                "key": ekey,
                "label": elabel,
                "data_type": edt,
                "count": len(raw_vals),
                "breakdown": [
                    {"value": v, "count": c, "pct": round((c / len(raw_vals)) * 100.0, 1)}
                    for v, c in cnts.most_common(10)
                ],
            })

    return {
        "sample_count": n,
        "is_numeric": is_numeric,
        "unit": unit,
        "date_from_ist": date_from,
        "date_to_ist": date_to,
        "timeframes_observed": tfs_seen,
        "numeric_stats": numeric_stats,
        "peak_bucket": peak_bucket,
        "histogram": histogram,
        "timeframe_breakdown": _group_breakdown(lambda s: s.timeframe, TIMEFRAME_ORDER),
        "session_breakdown": _group_breakdown(lambda s: s.forex_session or "Unknown", SESSION_ORDER),
        "regime_breakdown": _group_breakdown(lambda s: s.market_regime or "Unspecified", REGIME_OPTIONS),
        "extra_field_summaries": extra_summaries,
    }


def _parse_ist_datetime(raw: Any) -> datetime:
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return datetime.now(timezone.utc)
    if isinstance(raw, datetime):
        dt = raw if raw.tzinfo else raw.replace(tzinfo=IST)
        return dt.astimezone(timezone.utc)
    if isinstance(raw, date):
        return datetime(raw.year, raw.month, raw.day, 0, 0, 0, tzinfo=IST).astimezone(timezone.utc)

    text_val = str(raw).strip()
    try:
        dt = datetime.fromisoformat(text_val.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=IST)
        return dt.astimezone(timezone.utc)
    except ValueError:
        pass

    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%d-%m-%Y %H:%M", "%d/%m/%Y %H:%M", "%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(text_val, fmt).replace(tzinfo=IST).astimezone(timezone.utc)
        except ValueError:
            continue
    raise ValueError(f"Invalid observed_at_ist '{text_val}'. Use YYYY-MM-DD HH:MM (IST).")


def build_study_import_template(db: Session, user_id: int, study_id: int) -> Tuple[bytes, str]:
    study = get_study_or_404(db, user_id, study_id)
    inst = db.query(Instrument).filter(Instrument.id == study.instrument_id).first()
    metric = study.primary_metric or {"label": "Value", "data_type": "number"}
    extra_fields = study.extra_fields or []

    wb = Workbook()
    ws = wb.active
    ws.title = "Samples_Import"

    primary_col = f"primary_value ({metric.get('label', 'Value')})"
    extra_cols = [f"extra:{ef['key']} ({ef.get('label', ef['key'])})" for ef in extra_fields]
    headers = ["observed_at_ist", "timeframe", "market_regime", primary_col] + extra_cols + ["notes"]
    ws.append(headers)

    header_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    header_font = Font(name="Calibri", size=10, bold=True, color="22D3EE")
    ws.freeze_panes = "A2"
    for c_idx, h in enumerate(headers, start=1):
        cell = ws.cell(1, c_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws.column_dimensions[get_column_letter(c_idx)].width = max(len(h) + 4, 18)

    # Dropdown validations
    max_r = 500
    tf_list = study.timeframes if study.timeframes else TIMEFRAME_ORDER
    dv_tf = DataValidation(type="list", formula1=f'"{",".join(tf_list)}"', allow_blank=True)
    ws.add_data_validation(dv_tf)
    dv_tf.add(f"B2:B{max_r}")

    dv_reg = DataValidation(type="list", formula1=f'"{",".join(REGIME_OPTIONS)}"', allow_blank=True)
    ws.add_data_validation(dv_reg)
    dv_reg.add(f"C2:C{max_r}")

    if metric.get("data_type") == "choice" and metric.get("options"):
        opts = ",".join(str(o).replace('"', "") for o in metric["options"])
        if len(opts) < 240:
            dv_p = DataValidation(type="list", formula1=f'"{opts}"', allow_blank=True)
            ws.add_data_validation(dv_p)
            dv_p.add(f"D2:D{max_r}")
    elif metric.get("data_type") == "boolean":
        dv_p = DataValidation(type="list", formula1='"Yes,No"', allow_blank=True)
        ws.add_data_validation(dv_p)
        dv_p.add(f"D2:D{max_r}")

    for idx, ef in enumerate(extra_fields):
        col_letter = get_column_letter(5 + idx)
        if ef.get("data_type") == "choice" and ef.get("options"):
            opts = ",".join(str(o).replace('"', "") for o in ef["options"])
            if len(opts) < 240:
                dv_e = DataValidation(type="list", formula1=f'"{opts}"', allow_blank=True)
                ws.add_data_validation(dv_e)
                dv_e.add(f"{col_letter}2:{col_letter}{max_r}")
        elif ef.get("data_type") == "boolean":
            dv_e = DataValidation(type="list", formula1='"Yes,No"', allow_blank=True)
            ws.add_data_validation(dv_e)
            dv_e.add(f"{col_letter}2:{col_letter}{max_r}")

    ws_ref = wb.create_sheet("Guide")
    ws_ref.append(["Reaper's Journal — Behaviour Study Import Template", ""])
    ws_ref.append(["Instrument", inst.symbol if inst else str(study.instrument_id)])
    ws_ref.append(["Study Name", study.name])
    ws_ref.append(["Primary Metric", f"{metric.get('label')} ({metric.get('data_type')})"])
    ws_ref.append(["Date Format", "YYYY-MM-DD HH:MM (IST) — e.g. 2026-05-14 14:30. Forex Session auto-detects from this timestamp."])
    ws_ref.column_dimensions["A"].width = 24
    ws_ref.column_dimensions["B"].width = 80

    out = io.BytesIO()
    wb.save(out)
    safe = re.sub(r"[^A-Za-z0-9_-]+", "_", f"{inst.symbol if inst else 'pair'}_{study.name}").strip("_")
    return out.getvalue(), f"study_template_{safe}.xlsx"


def import_samples_from_excel(db: Session, user_id: int, study_id: int, file_bytes: bytes) -> Dict[str, Any]:
    study = get_study_or_404(db, user_id, study_id)
    metric = study.primary_metric or {"label": "Value", "data_type": "number"}
    valid_extra_keys = {ef["key"] for ef in (study.extra_fields or [])}

    try:
        wb = load_workbook(io.BytesIO(file_bytes), data_only=True)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid Excel file. Upload a valid .xlsx template.")

    ws = wb["Samples_Import"] if "Samples_Import" in wb.sheetnames else wb.active
    rows = list(ws.iter_rows(values_only=True))
    if not rows or not any(rows[0]):
        raise HTTPException(status_code=400, detail="Spreadsheet is empty.")

    raw_headers = [str(h).strip() if h is not None else "" for h in rows[0]]
    col_map: Dict[str, int] = {}
    extra_col_map: Dict[int, str] = {}
    primary_col_idx: Optional[int] = None

    for idx, h in enumerate(raw_headers):
        hl = h.lower()
        if hl.startswith("primary_value"):
            primary_col_idx = idx
        elif hl.startswith("extra:"):
            m = re.match(r"^extra:([a-z0-9_]+)", hl)
            if m and m.group(1) in valid_extra_keys:
                extra_col_map[idx] = m.group(1)
        elif hl in ("observed_at_ist", "timeframe", "market_regime", "notes"):
            col_map[hl] = idx

    if primary_col_idx is None:
        raise HTTPException(status_code=400, detail="Missing required 'primary_value' column.")

    parsed = []
    errors = []
    for r_num, row in enumerate(rows[1:], start=2):
        if not any(v is not None and str(v).strip() != "" for v in row):
            continue
        try:
            obs_raw = row[col_map["observed_at_ist"]] if "observed_at_ist" in col_map and col_map["observed_at_ist"] < len(row) else None
            obs_utc = _parse_ist_datetime(obs_raw)

            tf_raw = row[col_map["timeframe"]] if "timeframe" in col_map and col_map["timeframe"] < len(row) else None
            tf = str(tf_raw).strip().upper() if tf_raw and str(tf_raw).strip() else (study.timeframes[0] if study.timeframes else "H1")

            reg_raw = row[col_map["market_regime"]] if "market_regime" in col_map and col_map["market_regime"] < len(row) else None
            reg = str(reg_raw).strip() if reg_raw and str(reg_raw).strip() else None

            pval_raw = row[primary_col_idx] if primary_col_idx < len(row) else None
            if pval_raw is None or str(pval_raw).strip() == "":
                raise ValueError("Missing required primary_value.")
            clean_val, numeric_val = _parse_primary_value(metric, pval_raw)

            extra_vals = {}
            for cidx, ekey in extra_col_map.items():
                if cidx < len(row) and row[cidx] is not None and str(row[cidx]).strip() != "":
                    extra_vals[ekey] = str(row[cidx]).strip()

            note_raw = row[col_map["notes"]] if "notes" in col_map and col_map["notes"] < len(row) else None
            note_val = str(note_raw).strip() if note_raw is not None and str(note_raw).strip() != "" else None

            parsed.append(StudySample(
                study_id=study.id,
                user_id=user_id,
                observed_at=obs_utc,
                timeframe=tf,
                forex_session=get_forex_session(obs_utc),
                market_regime=reg,
                primary_value=clean_val,
                primary_numeric=numeric_val,
                extra_values=extra_vals,
                notes=note_val,
            ))
        except HTTPException as he:
            errors.append(f"Row {r_num}: {he.detail}")
        except ValueError as ve:
            errors.append(f"Row {r_num}: {ve}")

    if errors:
        raise HTTPException(status_code=400, detail="Import failed validation:\n" + "\n".join(errors[:25]))
    if not parsed:
        raise HTTPException(status_code=400, detail="No sample rows found in uploaded file.")

    for obj in parsed:
        db.add(obj)

    log_service.write(
        db, action="study.bulk_import", user_id=user_id,
        entity_type="instrument_study", entity_id=study.id,
        after={"imported_count": len(parsed), "study_name": study.name},
    )
    db.commit()
    return {"study_id": study.id, "imported_count": len(parsed)}


def export_study_excel(db: Session, user_id: int, study_id: int) -> Tuple[bytes, str]:
    study = get_study_or_404(db, user_id, study_id)
    inst = db.query(Instrument).filter(Instrument.id == study.instrument_id).first()
    summary = get_study_summary(db, user_id, study_id)
    samples = (
        db.query(StudySample)
        .filter(StudySample.study_id == study.id)
        .order_by(StudySample.observed_at.desc(), StudySample.id.desc())
        .all()
    )
    metric = study.primary_metric or {"label": "Value", "data_type": "number"}
    extra_fields = study.extra_fields or []

    wb = Workbook()
    header_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    header_font = Font(name="Calibri", size=10, bold=True, color="22D3EE")

    # Sheet 1: Summary
    ws_sum = wb.active
    ws_sum.title = "Summary"
    ws_sum.append(["Field", "Value"])
    ws_sum.append(["Instrument", inst.symbol if inst else str(study.instrument_id)])
    ws_sum.append(["Study Name", study.name])
    ws_sum.append(["Category", study.category or "Custom"])
    ws_sum.append(["Primary Metric", f"{metric.get('label')} ({metric.get('data_type')})"])
    ws_sum.append(["Total Samples (N)", summary["sample_count"]])
    ws_sum.append(["Date Coverage (IST)", f"{summary['date_from_ist'] or '—'} to {summary['date_to_ist'] or '—'}"])
    if summary.get("peak_bucket"):
        ws_sum.append(["Most Common Zone (Mode)", f"{summary['peak_bucket']['bucket']} ({summary['peak_bucket']['pct']}%)"])
    if summary.get("numeric_stats"):
        ns = summary["numeric_stats"]
        ws_sum.append(["Median (P50)", ns["median"]])
        ws_sum.append(["Mean (Average)", ns["mean"]])
        ws_sum.append(["75th Percentile (P75)", ns["p75"]])
        ws_sum.append(["85th Percentile (P85)", ns["p85"]])
        ws_sum.append(["90th Percentile (P90)", ns["p90"]])
        ws_sum.append(["Min / Max", f"{ns['min']} / {ns['max']}"])
    if study.conclusions:
        ws_sum.append(["Playbook Takeaways", study.conclusions])

    ws_sum.append([])
    ws_sum.append(["Distribution Bucket", "Count", "Share %"])
    for b in summary.get("histogram", []):
        ws_sum.append([b["bucket"], b["count"], b["pct"]])

    for c in range(1, 3):
        ws_sum.cell(1, c).fill = header_fill
        ws_sum.cell(1, c).font = header_font
    ws_sum.column_dimensions["A"].width = 28
    ws_sum.column_dimensions["B"].width = 48
    ws_sum.column_dimensions["C"].width = 14

    # Sheet 2: Samples
    ws_s = wb.create_sheet("Samples")
    s_headers = (
        ["Sample ID", "Chart Date (IST)", "Timeframe", "Forex Session", "Market Regime", metric.get("label", "Value")]
        + [ef.get("label", ef["key"]) for ef in extra_fields]
        + ["Notes"]
    )
    ws_s.append(s_headers)
    ws_s.freeze_panes = "A2"
    for c_idx, h in enumerate(s_headers, start=1):
        ws_s.cell(1, c_idx).fill = header_fill
        ws_s.cell(1, c_idx).font = header_font
        ws_s.column_dimensions[get_column_letter(c_idx)].width = max(len(h) + 4, 16)

    for s in samples:
        ev = s.extra_values or {}
        row_vals = [
            s.id,
            _fmt_ist_human(s.observed_at),
            s.timeframe,
            s.forex_session or "",
            s.market_regime or "",
            float(s.primary_numeric) if s.primary_numeric is not None else s.primary_value,
        ] + [ev.get(ef["key"], "") for ef in extra_fields] + [s.notes or ""]
        ws_s.append(row_vals)

    out = io.BytesIO()
    wb.save(out)
    safe = re.sub(r"[^A-Za-z0-9_-]+", "_", f"{inst.symbol if inst else 'pair'}_{study.name}").strip("_")
    return out.getvalue(), f"study_report_{safe}.xlsx"
