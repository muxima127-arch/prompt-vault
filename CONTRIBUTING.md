# Contributing

Thanks for looking at prompt-vault. Small, focused changes are easiest to review.

## Setup

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/pip install -e .
```

`requirements-dev.txt` pins every dev tool, so installs are reproducible. The package itself has no runtime dependencies (standard library only).

## Checks (the same ones CI runs)

```sh
.venv/bin/ruff check src tests
.venv/bin/ruff format --check src tests
.venv/bin/mypy
.venv/bin/pytest
```

## Guidelines

- Tests must not need network access, accounts or API keys. Anything that talks to an external service must be optional and mocked in tests.
- Keep deterministic rules deterministic. Subjective evaluation stays human: do not add code that scores a subjective rule automatically.
- Add a test for each behaviour you add or fix (success, failure and an edge case).
- Do not commit databases (`*.db`), `.env` files or real prompts that contain private data.
- Code, names and docs are in English.
