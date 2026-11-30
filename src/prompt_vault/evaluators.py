"""Evaluation rules.

Deterministic rules (contains, not-contains, regex, length, json-valid) are scored
automatically as pass/fail. The ``subjective`` rule is never scored by this code: it
only carries a rubric for a human reviewer and always yields status ``unscored``.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from typing import Any

DETERMINISTIC_TYPES = ("contains", "not-contains", "regex", "length", "json-valid")
SUBJECTIVE_TYPE = "subjective"


class RuleError(ValueError):
    """Raised when a rule definition is malformed."""


@dataclass(frozen=True)
class RuleResult:
    type: str
    kind: str  # "deterministic" or "subjective"
    status: str  # "pass", "fail" or "unscored"
    detail: str

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


def validate_rule(rule: Any) -> None:
    """Raise RuleError if the rule definition cannot be evaluated."""
    if not isinstance(rule, dict) or "type" not in rule:
        raise RuleError(f"rule must be an object with a 'type': {rule!r}")
    rtype = rule["type"]
    if rtype in ("contains", "not-contains"):
        if not isinstance(rule.get("value"), str) or not rule["value"]:
            raise RuleError(f"{rtype} needs a non-empty string 'value'")
    elif rtype == "regex":
        pattern = rule.get("pattern")
        if not isinstance(pattern, str) or not pattern:
            raise RuleError("regex needs a non-empty string 'pattern'")
        try:
            re.compile(pattern)
        except re.error as exc:
            raise RuleError(f"invalid regex {pattern!r}: {exc}") from exc
    elif rtype == "length":
        lo, hi = rule.get("min"), rule.get("max")
        if lo is None and hi is None:
            raise RuleError("length needs 'min' and/or 'max'")
        for bound in (lo, hi):
            if bound is not None and (not isinstance(bound, int) or bound < 0):
                raise RuleError("length bounds must be non-negative integers")
        if lo is not None and hi is not None and lo > hi:
            raise RuleError("length 'min' is greater than 'max'")
    elif rtype == "json-valid":
        keys = rule.get("keys", [])
        if not isinstance(keys, list) or not all(isinstance(k, str) for k in keys):
            raise RuleError("json-valid 'keys' must be a list of strings")
    elif rtype == SUBJECTIVE_TYPE:
        if not isinstance(rule.get("rubric"), str) or not rule["rubric"]:
            raise RuleError("subjective needs a non-empty string 'rubric'")
    else:
        raise RuleError(f"unknown rule type: {rtype!r}")


def evaluate(rule: dict[str, Any], output: str) -> RuleResult:
    """Apply one rule to a model output."""
    validate_rule(rule)
    rtype = rule["type"]
    if rtype == SUBJECTIVE_TYPE:
        return RuleResult(rtype, "subjective", "unscored", f"needs human review: {rule['rubric']}")
    if rtype in ("contains", "not-contains"):
        value = rule["value"]
        if rule.get("case_sensitive", False):
            found = value in output
        else:
            found = value.lower() in output.lower()
        ok = found if rtype == "contains" else not found
        verb = "found" if found else "not found"
        return RuleResult(rtype, "deterministic", "pass" if ok else "fail", f"{value!r} {verb}")
    if rtype == "regex":
        match = re.search(rule["pattern"], output)
        detail = f"matched {match.group(0)!r}" if match else f"no match for {rule['pattern']!r}"
        return RuleResult(rtype, "deterministic", "pass" if match else "fail", detail)
    if rtype == "length":
        n = len(output)
        lo, hi = rule.get("min"), rule.get("max")
        ok = (lo is None or n >= lo) and (hi is None or n <= hi)
        return RuleResult(
            rtype, "deterministic", "pass" if ok else "fail", f"length {n}, allowed {lo}..{hi}"
        )
    # json-valid
    try:
        parsed = json.loads(output)
    except json.JSONDecodeError as exc:
        return RuleResult(rtype, "deterministic", "fail", f"not valid JSON: {exc.msg}")
    missing = [k for k in rule.get("keys", []) if not isinstance(parsed, dict) or k not in parsed]
    if missing:
        return RuleResult(rtype, "deterministic", "fail", f"missing keys: {missing}")
    return RuleResult(rtype, "deterministic", "pass", "valid JSON")
