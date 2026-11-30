"""Providers turn a rendered prompt into an output string.

Only a SIMULATED provider ships with prompt-vault. It is a small deterministic
rule-based function, not a language model: its output says nothing about how a real
model would behave. It exists so the whole pipeline (versioning, runs, rules,
comparison, export) can be exercised offline and reproducibly.
"""

from __future__ import annotations

import json
import re
from typing import Protocol

DEFAULT_WORD_LIMIT = 30


class Provider(Protocol):
    name: str

    def complete(self, prompt: str) -> str: ...


class SimulatedProvider:
    """Deterministic fake summariser driven by instructions found in the prompt.

    Behaviour (everything before the last ``Text:`` marker is treated as instructions):
    - ``at most N words`` sets the summary length (default 30 words).
    - If the instructions mention ``json`` the output is a JSON object. Unless they
      also say ``no preamble`` it is prefixed by a chatty sentence, which makes it
      invalid JSON (a common real-world failure that rules can catch).
    - Otherwise the output is ``Summary: <first N words of the text>``.
    """

    name = "simulated"

    def complete(self, prompt: str) -> str:
        instructions, text = _split(prompt)
        low = instructions.lower()
        limit = DEFAULT_WORD_LIMIT
        match = re.search(r"at most (\d+) words", low)
        if match:
            limit = int(match.group(1))
        words = text.split()[:limit]
        summary = " ".join(words)
        if "json" in low:
            body = json.dumps({"summary": summary, "words": len(words)})
            return body if "no preamble" in low else f"Sure! Here is the JSON:\n{body}"
        return f"Summary: {summary}"


def _split(prompt: str) -> tuple[str, str]:
    idx = prompt.rfind("Text:")
    if idx == -1:
        return prompt, prompt
    return prompt[:idx], prompt[idx + len("Text:") :].strip()


PROVIDERS: dict[str, type[SimulatedProvider]] = {"simulated": SimulatedProvider}


def get_provider(name: str) -> Provider:
    try:
        return PROVIDERS[name]()
    except KeyError:
        raise ValueError(f"unknown provider {name!r}; available: {sorted(PROVIDERS)}") from None
