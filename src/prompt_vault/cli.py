"""Command line interface."""

from __future__ import annotations

import argparse
import difflib
import json
import os
import sys
from pathlib import Path
from typing import Any

from prompt_vault.db import Vault, VaultError
from prompt_vault.provider import get_provider
from prompt_vault.runner import compare_runs, run_suite, summarize

DEFAULT_DB = "prompt_vault.db"
EXIT_REGRESSION = 3


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="prompt-vault", description=__doc__)
    p.add_argument(
        "--db",
        default=os.environ.get("PROMPT_VAULT_DB", DEFAULT_DB),
        help=f"SQLite file (env PROMPT_VAULT_DB, default {DEFAULT_DB})",
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("add", help="store a new version of a prompt")
    a.add_argument("name")
    src = a.add_mutually_exclusive_group(required=True)
    src.add_argument("--file", type=Path)
    src.add_argument("--text")
    a.add_argument("--note", default="")

    sub.add_parser("list", help="list prompts")

    s = sub.add_parser("show", help="show a version")
    s.add_argument("name")
    s.add_argument("--version", type=int)

    d = sub.add_parser("diff", help="unified diff between two versions")
    d.add_argument("name")
    d.add_argument("a", type=int)
    d.add_argument("b", type=int)

    ls = sub.add_parser("load-suite", help="load a test suite from a JSON file")
    ls.add_argument("file", type=Path)

    r = sub.add_parser("run", help="run one version over a suite")
    r.add_argument("name")
    r.add_argument("--version", type=int)
    r.add_argument("--suite", required=True)
    r.add_argument("--provider", default="simulated")

    c = sub.add_parser("compare", help="run two versions over the same suite and compare")
    c.add_argument("name")
    c.add_argument("a", type=int)
    c.add_argument("b", type=int)
    c.add_argument("--suite", required=True)
    c.add_argument("--provider", default="simulated")
    c.add_argument("--out", type=Path, help="write the comparison as JSON")
    c.add_argument(
        "--fail-on-regression",
        action="store_true",
        help=f"exit {EXIT_REGRESSION} if any case passes in A but fails in B",
    )

    e = sub.add_parser("export", help="export a run as JSON")
    e.add_argument("run_id", type=int)
    e.add_argument("--out", type=Path)

    rv = sub.add_parser("review", help="record a human score (1-5) for a result")
    rv.add_argument("result_id", type=int)
    rv.add_argument("--score", type=int, required=True)
    rv.add_argument("--note", default="")
    return p


def _dump(data: Any, out: Path | None) -> None:
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    if out is None:
        sys.stdout.write(text)
    else:
        out.write_text(text, encoding="utf-8")
        print(f"wrote {out}")


def _cmd_add(v: Vault, args: argparse.Namespace) -> int:
    text = args.file.read_text(encoding="utf-8") if args.file else args.text
    pv = v.add_version(args.name, text, args.note)
    print(f"stored {pv.name} v{pv.version}")
    return 0


def _cmd_list(v: Vault, args: argparse.Namespace) -> int:
    rows = v.list_prompts()
    if not rows:
        print("no prompts stored")
    for name, n, last in rows:
        print(f"{name}  versions={n}  last={last}")
    return 0


def _cmd_show(v: Vault, args: argparse.Namespace) -> int:
    pv = v.get_version(args.name, args.version)
    print(f"{pv.name} v{pv.version}  ({pv.created_at})")
    if pv.note:
        print(f"note: {pv.note}")
    print("---")
    print(pv.template.rstrip("\n"))
    return 0


def _cmd_diff(v: Vault, args: argparse.Namespace) -> int:
    va, vb = v.get_version(args.name, args.a), v.get_version(args.name, args.b)
    lines = difflib.unified_diff(
        va.template.splitlines(),
        vb.template.splitlines(),
        f"{va.name} v{va.version}",
        f"{vb.name} v{vb.version}",
        lineterm="",
    )
    out = "\n".join(lines)
    print(out if out else "no differences")
    return 0


def _cmd_load_suite(v: Vault, args: argparse.Namespace) -> int:
    try:
        data = json.loads(args.file.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise VaultError(f"{args.file}: invalid JSON: {exc}") from exc
    name, n = v.load_suite(data)
    print(f"loaded suite {name} ({n} cases)")
    return 0


def _print_run(run: dict[str, Any]) -> None:
    s = summarize(run)
    print(
        f"run {s['run_id']}: {s['prompt']} v{s['version']} on suite {run['suite']} "
        f"[{run['provider']}]"
    )
    for r in run["results"]:
        mark = "-" if r["passed"] is None else ("PASS" if r["passed"] else "FAIL")
        print(f"  {r['case']:<20} {mark}")
        for rule in r["rules"]:
            if rule["status"] == "fail":
                print(f"      fail {rule['type']}: {rule['detail']}")
            elif rule["status"] == "unscored":
                print(f"      unscored {rule['type']}: {rule['detail']}")
    print(
        f"  deterministic: {s['cases_passed']}/{s['cases_scored']} cases passed; "
        f"subjective rules unscored: {s['subjective_rules_unscored']}"
    )


def _cmd_run(v: Vault, args: argparse.Namespace) -> int:
    pv = v.get_version(args.name, args.version)
    run_id = run_suite(v, pv, args.suite, get_provider(args.provider))
    _print_run(v.get_run(run_id))
    return 0


def _cmd_compare(v: Vault, args: argparse.Namespace) -> int:
    provider = get_provider(args.provider)
    va, vb = v.get_version(args.name, args.a), v.get_version(args.name, args.b)
    run_a = v.get_run(run_suite(v, va, args.suite, provider))
    run_b = v.get_run(run_suite(v, vb, args.suite, provider))
    cmp = compare_runs(run_a, run_b)
    print(
        f"compare {args.name}: v{args.a} (A) vs v{args.b} (B) on suite {args.suite} "
        f"[{provider.name}]"
    )
    print(f"  {'case':<20} {'A':<6} {'B':<6} verdict")
    show = {None: "-", True: "PASS", False: "FAIL"}
    for c in cmp["cases"]:
        print(f"  {c['case']:<20} {show[c['a']]:<6} {show[c['b']]:<6} {c['verdict']}")
    for label in ("a", "b"):
        s = cmp[label]
        print(
            f"  {label.upper()}: {s['cases_passed']}/{s['cases_scored']} passed, "
            f"{s['subjective_rules_unscored']} subjective rules unscored"
        )
    print(
        f"  improved={cmp['improved']} regressed={cmp['regressed']} "
        f"winner (deterministic only)={cmp['winner_by_deterministic_rules'].upper()}"
    )
    if args.out:
        _dump({"comparison": cmp, "runs": [run_a, run_b]}, args.out)
    if args.fail_on_regression and cmp["regressed"]:
        return EXIT_REGRESSION
    return 0


def _cmd_export(v: Vault, args: argparse.Namespace) -> int:
    _dump({"run": v.get_run(args.run_id)}, args.out)
    return 0


def _cmd_review(v: Vault, args: argparse.Namespace) -> int:
    v.set_review(args.result_id, args.score, args.note)
    print(f"recorded human score {args.score} for result {args.result_id}")
    return 0


COMMANDS = {
    "add": _cmd_add,
    "list": _cmd_list,
    "show": _cmd_show,
    "diff": _cmd_diff,
    "load-suite": _cmd_load_suite,
    "run": _cmd_run,
    "compare": _cmd_compare,
    "export": _cmd_export,
    "review": _cmd_review,
}


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        vault = Vault(args.db)
        try:
            return COMMANDS[args.cmd](vault, args)
        finally:
            vault.close()
    except (VaultError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
