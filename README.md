# prompt-vault

A small Python + SQLite command line tool to store prompt versions, run them over a fixed set of test cases with a **simulated** provider, compare two versions on the same inputs, and export the results as JSON.

## The problem

You tweak a prompt and it "feels" better, but you have no record of what changed, and no way to tell whether the new wording broke a case the old one handled. prompt-vault keeps every version, runs each one over the same inputs, and shows case by case what improved and what regressed.

## Two kinds of evaluation

| Kind | Rules | Scored by the tool? |
|---|---|---|
| Deterministic | `contains`, `not-contains`, `regex`, `length`, `json-valid` | Yes, pass or fail |
| Subjective | `subjective` (a rubric, for example "tone is empathetic") | **No.** Reported as `unscored`, never counted in pass rates or in the winner. A human can record a 1-5 score with `review`. |

A case passes when all of its deterministic rules pass. A case that only has subjective rules is not scored at all. The "winner" printed by `compare` is based on deterministic rules only.

## Install

Requires Python 3.10 or newer. The package has no runtime dependencies.

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt   # pinned dev tools (pytest, ruff, mypy, setuptools)
.venv/bin/pip install -e .
```

## Run the demo

The repo bundles a sample prompt (two versions) and a 5-case suite in `examples/`.

```sh
export PROMPT_VAULT_DB=demo.db     # or pass --db demo.db; default is ./prompt_vault.db
prompt-vault add ticket-summary --file examples/ticket-summary-v1.txt --note baseline
prompt-vault add ticket-summary --file examples/ticket-summary-v2.txt --note "json, 12 words"
prompt-vault load-suite examples/ticket-suite.json
prompt-vault diff ticket-summary 1 2
prompt-vault run ticket-summary --version 1 --suite ticket-summaries
prompt-vault compare ticket-summary 1 2 --suite ticket-summaries --out comparison.json
```

Real output of the commands above (from a run on 2026-11-30):

```text
stored ticket-summary v1
stored ticket-summary v2
loaded suite ticket-summaries (5 cases)
--- ticket-summary v1
+++ ticket-summary v2
@@ -1,2 +1,3 @@
-Summarize this support ticket.
+Summarize this support ticket in at most 12 words.
+Respond in JSON with the key "summary" and the key "words". Return only the JSON, no preamble.
 Text: {text}
run 1: ticket-summary v1 on suite ticket-summaries [simulated]
  refund-late          PASS
      unscored subjective: needs human review: Tone is neutral and professional
  login-loop           FAIL
      fail json-valid: not valid JSON: Expecting value
      unscored subjective: needs human review: Captures the user's frustration without exaggerating
  long-rambling        FAIL
      fail length: length 170, allowed None..120
  tiny-input           FAIL
      fail json-valid: not valid JSON: Expecting value
  late-keyword         PASS
  deterministic: 2/5 cases passed; subjective rules unscored: 2
compare ticket-summary: v1 (A) vs v2 (B) on suite ticket-summaries [simulated]
  case                 A      B      verdict
  refund-late          PASS   PASS   same
  login-loop           FAIL   PASS   improved
  long-rambling        FAIL   PASS   improved
  tiny-input           FAIL   PASS   improved
  late-keyword         PASS   FAIL   regressed
  A: 2/5 passed, 2 subjective rules unscored
  B: 4/5 passed, 2 subjective rules unscored
  improved=3 regressed=1 winner (deterministic only)=B
wrote comparison.json
```

Version 2 wins on pass rate (4/5 against 2/5), but it regresses on `late-keyword`: the 12-word limit cuts off "double charge". A pass-rate number alone would hide that, which is why the per-case table matters.

`comparison.json` has two top-level keys: `comparison` (suite, summaries `a` and `b`, per-case verdicts, `improved`, `regressed`, `winner_by_deterministic_rules`, `note`) and `runs` (both full runs with rendered prompts, outputs and per-rule results).

## Commands

| Command | What it does |
|---|---|
| `add NAME (--file F \| --text T) [--note N]` | Store a new version (numbered 1, 2, 3...) |
| `list` | List prompts and version counts |
| `show NAME [--version N]` | Print a version (latest by default) |
| `diff NAME A B` | Unified diff between two versions |
| `load-suite FILE` | Validate and load a suite (replaces a suite with the same name) |
| `run NAME --suite S [--version N]` | Run one version over a suite |
| `compare NAME A B --suite S [--out F] [--fail-on-regression]` | Run both versions over the same cases and compare. With the flag, exit code 3 if any case passes in A and fails in B |
| `export RUN_ID [--out F]` | Export a stored run as JSON |
| `review RESULT_ID --score 1-5 [--note N]` | Record a human score for a result (the only way subjective evaluation enters the data) |

Exit codes: 0 ok, 1 error (message on stderr), 2 bad arguments, 3 regression with `--fail-on-regression`.

### Suite format

```json
{
  "suite": "ticket-summaries",
  "cases": [
    {
      "name": "refund-late",
      "vars": {"text": "Order #4821 arrived three weeks late and I want a refund."},
      "rules": [
        {"type": "contains", "value": "refund", "case_sensitive": false},
        {"type": "regex", "pattern": "#\\d{4}"},
        {"type": "length", "min": 5, "max": 200},
        {"type": "json-valid", "keys": ["summary"]},
        {"type": "subjective", "rubric": "Tone is neutral and professional"}
      ]
    }
  ]
}
```

Prompt templates use `{name}` placeholders filled from `vars`. Other braces (such as JSON examples) are left alone. A placeholder with no matching variable is an error.

## Run the tests

```sh
.venv/bin/ruff check src tests
.venv/bin/ruff format --check src tests
.venv/bin/mypy
.venv/bin/pytest
```

The tests need no network, accounts or keys. Result of the last local run: 35 passed.

## What was tested, and with what

- All tests run against the built-in **simulated provider** and a temporary SQLite file.
- No real LLM provider is implemented, so no integration with an external service exists or was tested. A provider is any object with a `name` and a `complete(prompt) -> str` method (see `src/prompt_vault/provider.py`); a real one would be optional and should be mocked in tests.
- The CI workflow in `.github/workflows/ci.yml` has not been executed on GitHub yet (nothing was pushed). It runs the same commands as above on Python 3.11 to 3.13.

## Limitations

- The simulated provider is a few lines of deterministic string logic (word truncation, optional JSON wrapper). Its results say nothing about how a real model would behave. The demo shows the pipeline, not prompt quality.
- Five cases are a demo, not statistics. There is no significance testing, repetition or variance handling.
- Rules look at the output string only: no semantic similarity, no tool calls, no multi-turn conversations.
- Subjective rules are only a rubric plus an optional manual 1-5 score. Human scores are stored and averaged per run but do not affect the winner.
- Each `compare` creates two new runs; old runs are kept and not deduplicated.
- Single-user local SQLite, no migrations beyond `CREATE TABLE IF NOT EXISTS`.

## License

MIT, see `LICENSE`.
