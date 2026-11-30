import json
from pathlib import Path

import pytest

from prompt_vault.cli import main

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


@pytest.fixture
def db(tmp_path: Path) -> list[str]:
    return ["--db", str(tmp_path / "cli.db")]


def _setup(db: list[str]) -> None:
    for i in (1, 2):
        assert (
            main([*db, "add", "ticket", "--file", str(EXAMPLES / f"ticket-summary-v{i}.txt")]) == 0
        )
    assert main([*db, "load-suite", str(EXAMPLES / "ticket-suite.json")]) == 0


def test_end_to_end_compare_and_export(
    db: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _setup(db)
    out = tmp_path / "cmp.json"
    assert (
        main([*db, "compare", "ticket", "1", "2", "--suite", "ticket-summaries", "--out", str(out)])
        == 0
    )
    text = capsys.readouterr().out
    assert "improved=3 regressed=1" in text
    data = json.loads(out.read_text())
    assert data["comparison"]["winner_by_deterministic_rules"] == "b"
    assert len(data["runs"]) == 2
    assert main([*db, "export", "1"]) == 0
    exported = json.loads(capsys.readouterr().out)
    assert exported["run"]["prompt"] == "ticket"


def test_fail_on_regression_exit_code(db: list[str]) -> None:
    _setup(db)
    args = [*db, "compare", "ticket", "1", "2", "--suite", "ticket-summaries"]
    assert main([*args, "--fail-on-regression"]) == 3
    assert main(args) == 0


def test_errors_return_1_with_message(db: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    assert main([*db, "show", "ghost"]) == 1
    assert "prompt not found" in capsys.readouterr().err
    assert main([*db, "run", "ghost", "--suite", "x"]) == 1
    assert main([*db, "load-suite", "does-not-exist.json"]) == 1



def test_invalid_suite_json_file(
    db: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text("{not json")
    assert main([*db, "load-suite", str(bad)]) == 1
    assert "invalid JSON" in capsys.readouterr().err


def test_diff_show_list_review(db: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    _setup(db)
    capsys.readouterr()
    assert main([*db, "diff", "ticket", "1", "2"]) == 0
    assert "+Summarize this support ticket in at most 12 words." in capsys.readouterr().out
    assert main([*db, "diff", "ticket", "1", "1"]) == 0
    assert "no differences" in capsys.readouterr().out
    assert main([*db, "list"]) == 0
    assert "versions=2" in capsys.readouterr().out
    assert main([*db, "run", "ticket", "--suite", "ticket-summaries"]) == 0
    assert "unscored subjective" in capsys.readouterr().out
    assert main([*db, "review", "1", "--score", "4", "--note", "ok"]) == 0
    assert main([*db, "review", "1", "--score", "9"]) == 1

