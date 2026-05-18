"""
extras/persona/prompts.py — 3-question dialog definitions for the persona generator.
"""
from typing import TypedDict


class PersonaAnswers(TypedDict):
    name: str
    tone: str               # "terse" | "standard" | "verbose"
    non_negotiables: list   # list[str]


QUESTIONS = [
    {
        "key": "name",
        "prompt": "What name should Claude call you? ",
        "default": None,    # resolved at runtime via $USER / $USERNAME
    },
    {
        "key": "tone",
        "prompt": "Preferred tone (terse/standard/verbose) [standard]: ",
        "default": "standard",
    },
    {
        "key": "non_negotiables",
        "prompt": "Any non-negotiable rules (comma-separated, empty to skip): ",
        "default": "",
    },
]
