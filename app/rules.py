"""Care-gap rules: load them from JSON and evaluate one patient on one date.

All thresholds and codes come from rules/care_gaps.json. This module only knows
how to apply each rule *type*; a rule file may add rules of a known type or
change their parameters without a code change.
"""

import calendar
import json
import logging
from datetime import UTC, date, datetime
from pathlib import Path

log = logging.getLogger(__name__)

RULES_PATH = Path(__file__).resolve().parent.parent / "rules" / "care_gaps.json"
COMMON_FIELDS = ("id", "version", "name", "type", "action")


class RuleError(ValueError):
    """A rule in the JSON file is malformed or has an unknown type."""


def add_months(day, months):
    """`day` shifted by whole months (negative = earlier), clamped to month end."""
    index = day.year * 12 + day.month - 1 + months
    year, month = divmod(index, 12)
    month += 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def _moment(text):
    """Parse an ISO date or datetime; naive values are taken as UTC. None if unusable."""
    try:
        value = datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return None
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def _day(text):
    moment = _moment(text)
    return moment.astimezone(UTC).date() if moment else None


def _age_on(birth, on):
    return on.year - birth.year - ((on.month, on.day) < (birth.month, birth.day))


def _in_window(text, start, end):
    day = _day(text)
    return day is not None and start <= day <= end


def _age_without_encounter_code(rule, patient, on):
    try:
        birth = date.fromisoformat(patient.get("birth_date") or "")
    except ValueError:
        log.warning("rule %s skipped patient %s: no usable birth date", rule["id"], patient["id"])
        return False
    if _age_on(birth, on) < rule["min_age"]:
        return False
    start = add_months(on, -rule["lookback_months"])
    wanted = set(rule["hcpcs_codes"])
    return not any(
        wanted & set(e["hcpcs_codes"]) and _in_window(e["start_time"], start, on)
        for e in patient["encounters"]
    )


def _condition_without_observation(rule, patient, on):
    if not any(c.startswith(rule["icd10_prefix"]) for c in patient["conditions"]):
        return False
    start = add_months(on, -rule["lookback_months"])
    return not any(
        o["loinc_code"] == rule["loinc_code"] and _in_window(o["effective_date"], start, on)
        for o in patient["observations"]
    )


def _acute_after_ambulatory(rule, patient, on):
    seen = []
    for e in patient["encounters"]:
        moment = _moment(e["start_time"])
        if moment is not None and moment.astimezone(UTC).date() <= on:
            seen.append((moment, e["class_code"]))
    last_amb = max((m for m, c in seen if c == rule["ambulatory_class"]), default=None)
    return any(c in rule["acute_classes"] and (last_amb is None or m > last_amb) for m, c in seen)


# rule type -> (required parameters, evaluator)
RULE_TYPES = {
    "age_without_encounter_code": (
        ("min_age", "hcpcs_codes", "lookback_months"),
        _age_without_encounter_code,
    ),
    "condition_without_observation": (
        ("icd10_prefix", "loinc_code", "lookback_months"),
        _condition_without_observation,
    ),
    "acute_after_ambulatory": (("acute_classes", "ambulatory_class"), _acute_after_ambulatory),
}


def _check(rule):
    if not isinstance(rule, dict):
        raise RuleError("rule is not an object: " + repr(rule)[:80])
    rid = rule.get("id", "<no id>")
    kind = rule.get("type")
    if kind not in RULE_TYPES:
        raise RuleError(f"rule {rid} has unknown type {kind!r}")
    missing = [k for k in COMMON_FIELDS + RULE_TYPES[kind][0] if k not in rule]
    if missing:
        raise RuleError(f"rule {rid} is missing: {', '.join(missing)}")


def load_rules(path=None):
    """Read and validate the rule list. Raises RuleError naming the offending rule id."""
    loaded = json.loads(Path(path or RULES_PATH).read_text(encoding="utf-8"))
    if not isinstance(loaded, list):
        raise RuleError("rules file must hold a list of rules")
    for rule in loaded:
        _check(rule)
    return loaded


def evaluate(rule, patient, on):
    """True if `rule` flags `patient` on date `on`.

    `patient` is a dict with id, birth_date, encounters, conditions, observations
    (see app.huddle.patient_record).
    """
    return RULE_TYPES[rule["type"]][1](rule, patient, on)
