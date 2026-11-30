"""SQLite storage for prompts, versions, suites, runs and results."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from prompt_vault.evaluators import RuleError, validate_rule

SCHEMA = """
CREATE TABLE IF NOT EXISTS prompts (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS prompt_versions (
    id INTEGER PRIMARY KEY,
    prompt_id INTEGER NOT NULL REFERENCES prompts(id),
    version INTEGER NOT NULL,
    template TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    UNIQUE (prompt_id, version)
);
CREATE TABLE IF NOT EXISTS cases (
    id INTEGER PRIMARY KEY,
    suite TEXT NOT NULL,
    name TEXT NOT NULL,
    vars_json TEXT NOT NULL,
    rules_json TEXT NOT NULL,
    UNIQUE (suite, name)
);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY,
    version_id INTEGER NOT NULL REFERENCES prompt_versions(id),
    suite TEXT NOT NULL,
    provider TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS results (
    id INTEGER PRIMARY KEY,
    run_id INTEGER NOT NULL REFERENCES runs(id),
    case_name TEXT NOT NULL,
    rendered_prompt TEXT NOT NULL,
    output TEXT NOT NULL,
    rules_json TEXT NOT NULL,
    passed INTEGER,
    human_score INTEGER,
    human_note TEXT
);
"""


class VaultError(Exception):
    """User-facing error (bad name, missing version, bad suite...)."""


@dataclass(frozen=True)
class PromptVersion:
    id: int
    name: str
    version: int
    template: str
    note: str
    created_at: str


@dataclass(frozen=True)
class Case:
    name: str
    vars: dict[str, str]
    rules: list[dict[str, Any]]


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class Vault:
    def __init__(self, path: str | Path) -> None:
        self.conn = sqlite3.connect(str(path))
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript(SCHEMA)

    def close(self) -> None:
        self.conn.close()

    # prompts ---------------------------------------------------------------
    def add_version(self, name: str, template: str, note: str = "") -> PromptVersion:
        if not name.strip():
            raise VaultError("prompt name must not be empty")
        if not template.strip():
            raise VaultError("prompt template must not be empty")
        with self.conn:
            self.conn.execute("INSERT OR IGNORE INTO prompts (name) VALUES (?)", (name,))
            pid = self.conn.execute("SELECT id FROM prompts WHERE name = ?", (name,)).fetchone()[0]
            last = self.conn.execute(
                "SELECT MAX(version) FROM prompt_versions WHERE prompt_id = ?", (pid,)
            ).fetchone()[0]
            version = (last or 0) + 1
            self.conn.execute(
                "INSERT INTO prompt_versions (prompt_id, version, template, note, created_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (pid, version, template, note, _now()),
            )
        return self.get_version(name, version)

    def get_version(self, name: str, version: int | None = None) -> PromptVersion:
        query = (
            "SELECT v.id, p.name, v.version, v.template, v.note, v.created_at"
            " FROM prompt_versions v JOIN prompts p ON p.id = v.prompt_id WHERE p.name = ?"
        )
        args: list[Any] = [name]
        if version is None:
            query += " ORDER BY v.version DESC LIMIT 1"
        else:
            query += " AND v.version = ?"
            args.append(version)
        row = self.conn.execute(query, args).fetchone()
        if row is None:
            what = f"{name} v{version}" if version is not None else name
            raise VaultError(f"prompt not found: {what}")
        return PromptVersion(**dict(row))

    def list_prompts(self) -> list[tuple[str, int, str]]:
        rows = self.conn.execute(
            "SELECT p.name, COUNT(v.id) AS n, MAX(v.created_at) AS last"
            " FROM prompts p JOIN prompt_versions v ON v.prompt_id = p.id"
            " GROUP BY p.id ORDER BY p.name"
        ).fetchall()
        return [(r["name"], r["n"], r["last"]) for r in rows]

    # suites ----------------------------------------------------------------
    def load_suite(self, data: Any) -> tuple[str, int]:
        """Validate and store a suite definition, replacing any suite with the same name."""
        if not isinstance(data, dict) or not isinstance(data.get("suite"), str):
            raise VaultError("suite file must be an object with a string 'suite'")
        cases = data.get("cases")
        if not isinstance(cases, list) or not cases:
            raise VaultError("suite needs a non-empty 'cases' list")
        seen: set[str] = set()
        parsed: list[Case] = []
        for raw in cases:
            if not isinstance(raw, dict) or not isinstance(raw.get("name"), str):
                raise VaultError(f"case needs a string 'name': {raw!r}")
            cname = raw["name"]
            if cname in seen:
                raise VaultError(f"duplicate case name: {cname}")
            seen.add(cname)
            cvars = raw.get("vars", {})
            if not isinstance(cvars, dict) or not all(isinstance(v, str) for v in cvars.values()):
                raise VaultError(f"case {cname}: 'vars' must map names to strings")
            rules = raw.get("rules", [])
            if not isinstance(rules, list):
                raise VaultError(f"case {cname}: 'rules' must be a list")
            for rule in rules:
                try:
                    validate_rule(rule)
                except RuleError as exc:
                    raise VaultError(f"case {cname}: {exc}") from exc
            parsed.append(Case(cname, cvars, rules))
        with self.conn:
            self.conn.execute("DELETE FROM cases WHERE suite = ?", (data["suite"],))
            self.conn.executemany(
                "INSERT INTO cases (suite, name, vars_json, rules_json) VALUES (?, ?, ?, ?)",
                [(data["suite"], c.name, json.dumps(c.vars), json.dumps(c.rules)) for c in parsed],
            )
        return data["suite"], len(parsed)

    def get_suite(self, suite: str) -> list[Case]:
        rows = self.conn.execute(
            "SELECT name, vars_json, rules_json FROM cases WHERE suite = ? ORDER BY id", (suite,)
        ).fetchall()
        if not rows:
            raise VaultError(f"suite not found or empty: {suite}")
        return [
            Case(r["name"], json.loads(r["vars_json"]), json.loads(r["rules_json"])) for r in rows
        ]

    # runs ------------------------------------------------------------------
    def save_run(
        self, version: PromptVersion, suite: str, provider: str, results: list[dict[str, Any]]
    ) -> int:
        with self.conn:
            cur = self.conn.execute(
                "INSERT INTO runs (version_id, suite, provider, created_at) VALUES (?, ?, ?, ?)",
                (version.id, suite, provider, _now()),
            )
            run_id = int(cur.lastrowid or 0)
            self.conn.executemany(
                "INSERT INTO results (run_id, case_name, rendered_prompt, output, rules_json,"
                " passed) VALUES (?, ?, ?, ?, ?, ?)",
                [
                    (
                        run_id,
                        r["case"],
                        r["rendered_prompt"],
                        r["output"],
                        json.dumps(r["rules"]),
                        None if r["passed"] is None else int(r["passed"]),
                    )
                    for r in results
                ],
            )
        return run_id

    def get_run(self, run_id: int) -> dict[str, Any]:
        run = self.conn.execute(
            "SELECT r.id, r.suite, r.provider, r.created_at, p.name AS prompt, v.version"
            " FROM runs r JOIN prompt_versions v ON v.id = r.version_id"
            " JOIN prompts p ON p.id = v.prompt_id WHERE r.id = ?",
            (run_id,),
        ).fetchone()
        if run is None:
            raise VaultError(f"run not found: {run_id}")
        rows = self.conn.execute(
            "SELECT id, case_name, rendered_prompt, output, rules_json, passed, human_score,"
            " human_note FROM results WHERE run_id = ? ORDER BY id",
            (run_id,),
        ).fetchall()
        results = [
            {
                "result_id": r["id"],
                "case": r["case_name"],
                "rendered_prompt": r["rendered_prompt"],
                "output": r["output"],
                "rules": json.loads(r["rules_json"]),
                "passed": None if r["passed"] is None else bool(r["passed"]),
                "human_score": r["human_score"],
                "human_note": r["human_note"],
            }
            for r in rows
        ]
        return {**dict(run), "results": results}

    def set_review(self, result_id: int, score: int, note: str) -> None:
        if not 1 <= score <= 5:
            raise VaultError("score must be between 1 and 5")
        with self.conn:
            cur = self.conn.execute(
                "UPDATE results SET human_score = ?, human_note = ? WHERE id = ?",
                (score, note, result_id),
            )
        if cur.rowcount == 0:
            raise VaultError(f"result not found: {result_id}")
