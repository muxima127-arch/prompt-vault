from pathlib import Path
from typing import Any

import pytest

from prompt_vault.db import Vault, VaultError
from prompt_vault.provider import SimulatedProvider
from prompt_vault.runner import compare_runs, render, run_suite, summarize


@pytest.fixture
def vault(tmp_path: Path) -> Vault:
    return Vault(tmp_path / "v.db")


SUITE: dict[str, Any] = {
    "suite": "s",
    "cases": [
        {
            "name": "c1",
            "vars": {"text": "a b c d e f"},
            "rules": [{"type": "contains", "value": "a b"}],
        },
        {
            "name": "c2",
            "vars": {"text": "x y z"},
            "rules": [{"type": "subjective", "rubric": "nice"}],
        },
    ],
}


def test_versions_increment_and_latest(vault: Vault) -> None:
    assert vault.add_version("p", "one {text}").version == 1
    assert vault.add_version("p", "two {text}").version == 2
    assert vault.get_version("p").template == "two {text}"
    assert vault.get_version("p", 1).template == "one {text}"
    assert vault.list_prompts()[0][:2] == ("p", 2)


def test_missing_version_and_empty_inputs(vault: Vault) -> None:
    with pytest.raises(VaultError, match="not found"):
        vault.get_version("ghost")
    vault.add_version("p", "x")
    with pytest.raises(VaultError, match="p v9"):
        vault.get_version("p", 9)
    with pytest.raises(VaultError):
        vault.add_version("p", "   ")
    with pytest.raises(VaultError):
        vault.add_version("", "x")


def test_render_leaves_json_braces_and_rejects_missing_vars() -> None:
    assert render('{"k": 1} {text}', {"text": "hi"}) == '{"k": 1} hi'
    with pytest.raises(VaultError, match="undefined variables: other"):
        render("{text} {other}", {"text": "hi"})


def test_suite_validation(vault: Vault) -> None:
    with pytest.raises(VaultError, match="cases"):
        vault.load_suite({"suite": "s", "cases": []})
    bad = {"suite": "s", "cases": [{"name": "a", "rules": [{"type": "regex", "pattern": "("}]}]}
    with pytest.raises(VaultError, match="case a"):
        vault.load_suite(bad)
    dup = {"suite": "s", "cases": [{"name": "a"}, {"name": "a"}]}
    with pytest.raises(VaultError, match="duplicate"):
        vault.load_suite(dup)
    with pytest.raises(VaultError):
        vault.get_suite("missing")


def test_run_stores_results_and_subjective_not_scored(vault: Vault) -> None:
    vault.load_suite(SUITE)
    pv = vault.add_version("p", "Summarize.\nText: {text}")
    run = vault.get_run(run_suite(vault, pv, "s", SimulatedProvider()))
    by_case = {r["case"]: r for r in run["results"]}
    assert by_case["c1"]["passed"] is True
    assert by_case["c2"]["passed"] is None  # only a subjective rule -> not scored
    s = summarize(run)
    assert (s["cases_scored"], s["cases_passed"], s["subjective_rules_unscored"]) == (1, 1, 1)


def test_compare_same_inputs_detects_improvement_and_regression(vault: Vault) -> None:
    vault.load_suite(
        {
            "suite": "s",
            "cases": [
                {
                    "name": "needs-json",
                    "vars": {"text": "alpha beta"},
                    "rules": [{"type": "json-valid"}],
                },
                {
                    "name": "late",
                    "vars": {"text": "one two three four five six"},
                    "rules": [{"type": "contains", "value": "six"}],
                },
            ],
        }
    )
    v1 = vault.add_version("p", "Summarize.\nText: {text}")
    v2 = vault.add_version("p", "At most 3 words. JSON, no preamble.\nText: {text}")
    prov = SimulatedProvider()
    a = vault.get_run(run_suite(vault, v1, "s", prov))
    b = vault.get_run(run_suite(vault, v2, "s", prov))
    cmp = compare_runs(a, b)
    verdicts = {c["case"]: c["verdict"] for c in cmp["cases"]}
    assert verdicts == {"needs-json": "improved", "late": "regressed"}
    assert cmp["winner_by_deterministic_rules"] == "tie"


def test_compare_different_suites_rejected(vault: Vault) -> None:
    vault.load_suite(SUITE)
    vault.load_suite({**SUITE, "suite": "t"})
    pv = vault.add_version("p", "x\nText: {text}")
    a = vault.get_run(run_suite(vault, pv, "s", SimulatedProvider()))
    b = vault.get_run(run_suite(vault, pv, "t", SimulatedProvider()))
    with pytest.raises(VaultError, match="different suites"):
        compare_runs(a, b)


def test_review_bounds_and_storage(vault: Vault) -> None:
    vault.load_suite(SUITE)
    pv = vault.add_version("p", "x\nText: {text}")
    run = vault.get_run(run_suite(vault, pv, "s", SimulatedProvider()))
    rid = run["results"][1]["result_id"]
    with pytest.raises(VaultError, match="between 1 and 5"):
        vault.set_review(rid, 6, "")
    with pytest.raises(VaultError, match="not found"):
        vault.set_review(9999, 3, "")
    vault.set_review(rid, 4, "good")
    again = vault.get_run(run["id"])
    assert again["results"][1]["human_score"] == 4
    assert summarize(again)["human_mean_score"] == 4.0
