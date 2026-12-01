import math
import re
from typing import Any, Dict, List, Literal, Optional, Tuple
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError

CESTR_PILLARS = ("condition", "entry", "stop", "target", "risk")
LEGACY_PILLAR_ALIASES = {"filter": "condition", "exit": "target"}
LEGACY_RISK_KEYS = {"requires_sl", "max_lot_size", "min_rr"}
LEGACY_FILTER_KEYS = {"sessions", "max_daily_trades"}


class LegacyRiskRuleParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    requires_sl: Optional[bool] = None
    max_lot_size: Optional[float] = Field(None, gt=0, allow_inf_nan=False)
    min_rr: Optional[float] = Field(None, gt=0, allow_inf_nan=False)


class LegacyFilterRuleParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sessions: Optional[List[str]] = None
    max_daily_trades: Optional[int] = Field(None, ge=1)


class CestrRuleParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    data_type: Literal["boolean", "percent", "number", "choice", "text"] = "boolean"
    operator: Optional[Literal[">=", "<=", ">", "<", "=", "between", "equals", "contains", "any"]] = None
    target_value: Optional[Any] = None
    target_max: Optional[float] = Field(None, allow_inf_nan=False)
    unit: Optional[str] = None
    options: Optional[List[str]] = None
    match_mode: Optional[Literal["any", "exact"]] = None
    true_label: Optional[str] = None
    false_label: Optional[str] = None


def canonical_pillar(rule_type: str) -> str:
    rt = (rule_type or "condition").strip().lower()
    return LEGACY_PILLAR_ALIASES.get(rt, rt)


def _to_finite_float(raw: Any, field_name: str) -> float:
    if raw is None or raw == "":
        raise HTTPException(status_code=400, detail=f"Invalid rule parameters: '{field_name}' is required.")
    try:
        val = float(raw)
    except (ValueError, TypeError):
        raise HTTPException(status_code=400, detail=f"Invalid rule parameters: '{field_name}' must be a valid number.")
    if not math.isfinite(val):
        raise HTTPException(status_code=400, detail=f"Invalid rule parameters: '{field_name}' must be finite.")
    return val


def sanitize_rule_params(rule_type: str, params: Optional[dict]) -> dict:
    """Validates and normalizes CESTR typed rule params while preserving legacy risk/filter rules."""
    if not params:
        return {}

    # Preserve backward compatibility for pre-CESTR legacy risk/filter JSON rules
    if "data_type" not in params:
        try:
            if rule_type == "risk" and any(k in params for k in LEGACY_RISK_KEYS):
                return LegacyRiskRuleParams(**params).model_dump(exclude_none=True)
            if rule_type == "filter" and any(k in params for k in LEGACY_FILTER_KEYS):
                return LegacyFilterRuleParams(**params).model_dump(exclude_none=True)
        except ValidationError as e:
            errors = [f"{err['loc'][0]}: {err['msg']}" for err in e.errors()]
            raise HTTPException(status_code=400, detail=f"Invalid rule parameters: {', '.join(errors)}")

    try:
        parsed = CestrRuleParams(**params)
    except ValidationError as e:
        errors = [f"{err['loc'][0]}: {err['msg']}" for err in e.errors()]
        raise HTTPException(status_code=400, detail=f"Invalid rule parameters: {', '.join(errors)}")

    dt = parsed.data_type

    if dt == "boolean":
        out: Dict[str, Any] = {"data_type": "boolean"}
        if parsed.true_label and parsed.true_label.strip():
            out["true_label"] = parsed.true_label.strip()[:40]
        if parsed.false_label and parsed.false_label.strip():
            out["false_label"] = parsed.false_label.strip()[:40]
        return out

    if dt in ("percent", "number"):
        op = parsed.operator or ">="
        if op not in (">=", "<=", ">", "<", "=", "between"):
            raise HTTPException(status_code=400, detail=f"Invalid operator '{op}' for {dt} rule.")
        tv = _to_finite_float(parsed.target_value, "target_value")
        out = {
            "data_type": dt,
            "operator": op,
            "target_value": tv,
        }
        if op == "between":
            tmax = _to_finite_float(parsed.target_max, "target_max")
            if tmax < tv:
                raise HTTPException(status_code=400, detail="Invalid rule parameters: 'target_max' must be >= 'target_value'.")
            out["target_max"] = tmax
        if dt == "percent":
            out["unit"] = "%"
        elif parsed.unit and parsed.unit.strip():
            out["unit"] = parsed.unit.strip()[:20]
        return out

    if dt == "choice":
        raw_opts = parsed.options or []
        seen = set()
        clean_opts: List[str] = []
        for item in raw_opts:
            val = str(item).strip()
            if val and val.lower() not in seen:
                seen.add(val.lower())
                clean_opts.append(val[:60])
        if not clean_opts:
            raise HTTPException(status_code=400, detail="Choice rule requires at least one option.")
        mode = parsed.match_mode or "any"
        out = {
            "data_type": "choice",
            "options": clean_opts,
            "match_mode": mode,
        }
        if mode == "exact":
            tv = str(parsed.target_value or "").strip()
            if not tv or tv.lower() not in seen:
                raise HTTPException(status_code=400, detail="Exact choice rule requires 'target_value' to match one of the options.")
            out["target_value"] = next(o for o in clean_opts if o.lower() == tv.lower())
        return out

    if dt == "text":
        op = parsed.operator or ("equals" if parsed.target_value else "any")
        if op not in ("equals", "contains", "any"):
            raise HTTPException(status_code=400, detail=f"Invalid operator '{op}' for text rule.")
        tv = str(parsed.target_value or "").strip()
        if op in ("equals", "contains") and not tv:
            raise HTTPException(status_code=400, detail=f"Text rule with operator '{op}' requires an expected word/value.")
        out = {"data_type": "text", "operator": op}
        if tv:
            out["target_value"] = tv[:120]
        return out

    return {}


def _fmt_num(val: Any) -> str:
    try:
        f = float(val)
        return str(int(f)) if f.is_integer() else f"{f:g}"
    except (ValueError, TypeError):
        return str(val)


def format_rule_spec(params: Optional[dict]) -> str:
    """Human-readable condition summary for UI pills, Activity Logs, and CSV exports."""
    p = params or {}
    dt = p.get("data_type")
    if not dt:
        if any(k in p for k in LEGACY_RISK_KEYS | LEGACY_FILTER_KEYS):
            return ", ".join(f"{k}: {v}" for k, v in p.items())
        return "Checkbox (True / False)"

    if dt == "boolean":
        t_lbl = p.get("true_label") or "True"
        f_lbl = p.get("false_label") or "False"
        return f"Check ({t_lbl} / {f_lbl})"

    if dt in ("percent", "number"):
        unit = "%" if dt == "percent" else (p.get("unit") or "")
        suffix = "%" if unit == "%" else (f" {unit}" if unit else "")
        op = p.get("operator", ">=")
        tv = _fmt_num(p.get("target_value", 0))
        if op == "between":
            tmax = _fmt_num(p.get("target_max", 0))
            return f"Between {tv}{suffix} and {tmax}{suffix}"
        return f"{op} {tv}{suffix}"

    if dt == "choice":
        opts = p.get("options") or []
        if p.get("match_mode") == "exact" and p.get("target_value"):
            return f"Must be: {p['target_value']}"
        return f"Any of: {', '.join(opts)}"

    if dt == "text":
        op = p.get("operator", "any")
        tv = p.get("target_value") or ""
        if op == "equals":
            return f"Word = '{tv}'"
        if op == "contains":
            return f"Contains '{tv}'"
        return "Any custom note/word"

    return ""


def _parse_observed_number(raw: str, unit: str = "") -> Optional[float]:
    cleaned = raw.strip()
    if unit and cleaned.lower().endswith(unit.lower()):
        cleaned = cleaned[: -len(unit)].strip()
    cleaned = cleaned.rstrip("%").strip()
    m = re.match(r"^[+-]?\d+(?:\.\d+)?$", cleaned)
    if not m:
        return None
    try:
        val = float(cleaned)
        return val if math.isfinite(val) else None
    except ValueError:
        return None


def evaluate_rule_check(
    rule: Any,
    actual_value: Optional[str],
    passed_flag: Optional[bool],
) -> Tuple[bool, Optional[str], Optional[str]]:
    """
    Evaluates a trade condition check against a StrategyRule's typed CESTR definition.
    Returns (passed, normalized_actual_value, failure_reason_or_None).
    """
    params = getattr(rule, "params", None) or {}
    dt = params.get("data_type") or "boolean"
    clean_actual = str(actual_value).strip() if actual_value is not None and str(actual_value).strip() != "" else None

    # 1. Boolean / Checkbox (with optional custom words)
    if dt == "boolean":
        true_lbl = (params.get("true_label") or "True").strip()
        false_lbl = (params.get("false_label") or "False").strip()
        if clean_actual is not None:
            low = clean_actual.lower()
            if low in ("true", "yes", "pass", "1", "y", true_lbl.lower()):
                return True, true_lbl if low == true_lbl.lower() else clean_actual, None
            if low in ("false", "no", "fail", "0", "n", false_lbl.lower()):
                return False, false_lbl if low == false_lbl.lower() else clean_actual, f"Observed '{clean_actual}' (expected {true_lbl})"
        ok = bool(passed_flag)
        if ok and clean_actual is None and params.get("true_label"):
            clean_actual = true_lbl
        return ok, clean_actual, None if ok else f"Was not met (expected {true_lbl})"

    # 2. Percent & Number
    if dt in ("percent", "number"):
        unit = "%" if dt == "percent" else (params.get("unit") or "")
        suffix = "%" if unit == "%" else (f" {unit}" if unit else "")
        spec = format_rule_spec(params)

        if clean_actual is None:
            if passed_flag is True:
                return True, None, None
            return False, None, f"No value entered (requires {spec})"

        val = _parse_observed_number(clean_actual, unit)
        if val is None:
            return False, clean_actual, f"Invalid number '{clean_actual}' (requires {spec})"

        op = params.get("operator", ">=")
        tv = float(params.get("target_value", 0))
        tmax = float(params.get("target_max", tv)) if params.get("target_max") is not None else tv

        if op == ">=":
            ok = val >= tv
        elif op == "<=":
            ok = val <= tv
        elif op == ">":
            ok = val > tv
        elif op == "<":
            ok = val < tv
        elif op == "=":
            ok = abs(val - tv) < 1e-9
        elif op == "between":
            ok = tv <= val <= tmax
        else:
            ok = False

        val_str = _fmt_num(val)
        return ok, val_str, None if ok else f"Observed {val_str}{suffix} failed condition ({spec})"

    # 3. Choice / Pattern Options
    if dt == "choice":
        options = params.get("options") or []
        opt_map = {str(o).strip().lower(): str(o).strip() for o in options if str(o).strip()}
        mode = params.get("match_mode") or "any"
        spec = format_rule_spec(params)

        if clean_actual is None:
            if passed_flag is True:
                return True, None, None
            return False, None, f"No option selected (requires {spec})"

        low = clean_actual.lower()
        if mode == "exact" and params.get("target_value"):
            ok = low == str(params["target_value"]).strip().lower()
        else:
            ok = low in opt_map

        canonical = opt_map.get(low, clean_actual)
        return ok, canonical, None if ok else f"Observed '{clean_actual}' failed condition ({spec})"

    # 4. Text / Custom Word
    if dt == "text":
        op = params.get("operator") or "any"
        tv = str(params.get("target_value") or "").strip()
        spec = format_rule_spec(params)

        if clean_actual is None:
            if passed_flag is True:
                return True, None, None
            return False, None, f"No value entered (requires {spec})"

        if op == "equals":
            ok = clean_actual.lower() == tv.lower()
        elif op == "contains":
            ok = tv.lower() in clean_actual.lower()
        else:
            ok = bool(clean_actual)

        return ok, clean_actual, None if ok else f"Observed '{clean_actual}' failed condition ({spec})"

    ok = bool(passed_flag)
    return ok, clean_actual, None if ok else "Condition not met"
