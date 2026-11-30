import json

import pytest

from prompt_vault.provider import SimulatedProvider, get_provider


def test_plain_summary_default_limit() -> None:
    text = " ".join(f"w{i}" for i in range(50))
    out = SimulatedProvider().complete(f"Summarize.\nText: {text}")
    assert out.startswith("Summary: w0 w1")
    assert out.endswith("w29")


def test_json_with_preamble_is_invalid_json() -> None:
    out = SimulatedProvider().complete("Reply in JSON.\nText: hello world")
    with pytest.raises(json.JSONDecodeError):
        json.loads(out)


def test_json_no_preamble_and_word_limit() -> None:
    prompt = "At most 2 words. JSON please, no preamble.\nText: one two three four"
    parsed = json.loads(SimulatedProvider().complete(prompt))
    assert parsed == {"summary": "one two", "words": 2}


def test_deterministic() -> None:
    p = SimulatedProvider()
    assert p.complete("x\nText: a b c") == p.complete("x\nText: a b c")


def test_limit_in_text_is_ignored() -> None:
    out = SimulatedProvider().complete("Summarize.\nText: at most 1 words is in the input")
    assert "at most 1 words" in out


def test_unknown_provider() -> None:
    with pytest.raises(ValueError, match="unknown provider"):
        get_provider("gpt-real")
