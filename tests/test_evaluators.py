import pytest

from prompt_vault.evaluators import RuleError, evaluate, validate_rule


def test_contains_pass_and_fail() -> None:
    assert evaluate({"type": "contains", "value": "refund"}, "I want a REFUND").status == "pass"
    assert evaluate({"type": "contains", "value": "refund"}, "hello").status == "fail"


def test_contains_case_sensitive() -> None:
    rule = {"type": "contains", "value": "Refund", "case_sensitive": True}
    assert evaluate(rule, "refund").status == "fail"


def test_not_contains() -> None:
    assert evaluate({"type": "not-contains", "value": "Sure!"}, "Sure! ok").status == "fail"
    assert evaluate({"type": "not-contains", "value": "Sure!"}, "ok").status == "pass"


def test_regex() -> None:
    rule = {"type": "regex", "pattern": r"#\d{4}"}
    assert evaluate(rule, "order #4821").status == "pass"
    assert evaluate(rule, "order 4821").status == "fail"


def test_length_bounds_edges() -> None:
    rule = {"type": "length", "min": 3, "max": 5}
    assert evaluate(rule, "abc").status == "pass"  # exactly min
    assert evaluate(rule, "abcde").status == "pass"  # exactly max
    assert evaluate(rule, "ab").status == "fail"
    assert evaluate(rule, "abcdef").status == "fail"


def test_json_valid_and_keys() -> None:
    rule = {"type": "json-valid", "keys": ["summary"]}
    assert evaluate(rule, '{"summary": "x"}').status == "pass"
    assert evaluate(rule, '{"other": 1}').status == "fail"
    assert evaluate(rule, "Sure! {}").status == "fail"
    assert evaluate(rule, "[1, 2]").status == "fail"  # keys required but not an object
    assert evaluate({"type": "json-valid"}, "[1, 2]").status == "pass"


def test_subjective_is_never_scored() -> None:
    result = evaluate({"type": "subjective", "rubric": "Tone is kind"}, "anything")
    assert result.status == "unscored"
    assert result.kind == "subjective"
    assert "Tone is kind" in result.detail


@pytest.mark.parametrize(
    "rule",
    [
        {"type": "nope"},
        {"type": "contains"},
        {"type": "regex", "pattern": "("},
        {"type": "length"},
        {"type": "length", "min": 5, "max": 1},
        {"type": "length", "max": -1},
        {"type": "json-valid", "keys": "summary"},
        {"type": "subjective"},
        "contains",
    ],
)
def test_invalid_rules_rejected(rule: object) -> None:
    with pytest.raises(RuleError):
        validate_rule(rule)
