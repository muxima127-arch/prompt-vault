"""Rendering, running a version over a suite, and comparing two versions."""

from __future__ import annotations

import re
from typing import Any

from prompt_vault.db import Case, PromptVersion, Vault, VaultError
from prompt_vault.evaluators import evaluate
from prompt_vault.provider import Provider

_VAR = re.compile(r"\{(\w+)\}")


def render(template: str, variables: dict[str, str]) -> str:
    """Replace ``{name}`` placeholders. Other braces (e.g. JSON examples) are left alone."""
    missing = sorted({m for m in _VAR.findall(template) if m not in variables})
    if missing:
        raise VaultError(f"template uses undefined variables: {', '.join(missing)}")
    return _VAR.sub(lambda m: variables[m.group(1)], template)


def run_case(template: str, case: Case, provider: Provider) -> dict[str, Any]:
    prompt = render(template, case.vars)
    output = provider.complete(prompt)
    rules = [evaluate(rule, output).to_dict() for rule in case.rules]
    det = [r for r in rules if r["kind"] == "deterministic"]
    passed = all(r["status"] == "pass" for r in det) if det else None
    return {
        "case": case.name,
        "rendered_prompt": prompt,
        "output": output,
        "rules": rules,
        "passed": passed,
    }


def run_suite(vault: Vault, version: PromptVersion, suite: str, provider: Provider) -> int:
    cases = vault.get_suite(suite)
    results = [run_case(version.template, c, provider) for c in cases]
    return vault.save_run(version, suite, provider.name, results)


def summarize(run: dict[str, Any]) -> dict[str, Any]:
    scored = [r for r in run["results"] if r["passed"] is not None]
    passed = sum(1 for r in scored if r["passed"])
    unscored = sum(1 for r in run["results"] for rule in r["rules"] if rule["status"] == "unscored")
    human = [r["human_score"] for r in run["results"] if r["human_score"] is not None]
    return {
        "run_id": run["id"],
        "prompt": run["prompt"],
        "version": run["version"],
        "cases_scored": len(scored),
        "cases_passed": passed,
        "pass_rate": round(passed / len(scored), 4) if scored else None,
        "subjective_rules_unscored": unscored,
        "human_reviews": len(human),
        "human_mean_score": round(sum(human) / len(human), 2) if human else None,
    }


def compare_runs(run_a: dict[str, Any], run_b: dict[str, Any]) -> dict[str, Any]:
    """Compare two runs of the same suite, case by case, on deterministic rules only."""
    if run_a["suite"] != run_b["suite"]:
        raise VaultError("cannot compare runs of different suites")
    by_b = {r["case"]: r for r in run_b["results"]}
    cases = []
    for ra in run_a["results"]:
        rb = by_b[ra["case"]]
        pa, pb = ra["passed"], rb["passed"]
        if pa is None or pb is None:
            verdict = "not-scored"
        elif pa == pb:
            verdict = "same"
        else:
            verdict = "improved" if pb else "regressed"
        cases.append({"case": ra["case"], "a": pa, "b": pb, "verdict": verdict})
    sa, sb = summarize(run_a), summarize(run_b)
    ra_rate, rb_rate = sa["pass_rate"] or 0.0, sb["pass_rate"] or 0.0
    winner = "tie" if ra_rate == rb_rate else ("a" if ra_rate > rb_rate else "b")
    return {
        "suite": run_a["suite"],
        "a": sa,
        "b": sb,
        "cases": cases,
        "improved": sum(c["verdict"] == "improved" for c in cases),
        "regressed": sum(c["verdict"] == "regressed" for c in cases),
        "winner_by_deterministic_rules": winner,
        "note": "Winner uses deterministic rules only. Subjective rules are not automated "
        "and are excluded; review them by hand with the 'review' command.",
    }
