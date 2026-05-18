"""
extras/persona/generator.py — generates a personalised CLAUDE.md template.

Public API:
    generate(wizard_answers, persona_answers) -> str
    write_template(content, claude_home) -> Path
    run_dialog() -> dict
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from .prompts import QUESTIONS


# ---------------------------------------------------------------------------
# Template rendering
# ---------------------------------------------------------------------------

def _jinja_env() -> Environment:
    templates_dir = Path(__file__).parent / "templates"
    return Environment(
        loader=FileSystemLoader(str(templates_dir)),
        autoescape=select_autoescape(["j2", "html", "xml"]),
        keep_trailing_newline=True,
    )


def generate(wizard_answers: dict, persona_answers: dict) -> str:
    """Render templates/CLAUDE.md.j2 with the combined context.

    Args:
        wizard_answers: dict from installer wizard (role, domains, council_budget, …).
        persona_answers: dict from run_dialog (name, tone, non_negotiables).

    Returns:
        Rendered CLAUDE.md content as a string. No file I/O.
    """
    env = _jinja_env()
    template = env.get_template("CLAUDE.md.j2")
    context = {
        "name": persona_answers.get("name", "friend"),
        "tone": persona_answers.get("tone", "standard"),
        "non_negotiables": persona_answers.get("non_negotiables", []),
        "role": wizard_answers.get("role", "developer"),
        "domains": wizard_answers.get("domains", []),
        "council_budget": wizard_answers.get("council_budget", ""),
    }
    return template.render(**context)


# ---------------------------------------------------------------------------
# File I/O
# ---------------------------------------------------------------------------

def write_template(content: str, claude_home: Path) -> Path:
    """Atomically write content to claude_home/loadout/persona/CLAUDE.md.template.

    Args:
        content: Rendered template string.
        claude_home: Resolved path to ~/.claude.

    Returns:
        The path written to.
    """
    dest = claude_home / "loadout" / "persona" / "CLAUDE.md.template"
    dest.parent.mkdir(parents=True, exist_ok=True)

    dir_ = dest.parent
    fd, tmp = tempfile.mkstemp(dir=dir_, prefix=".persona_tmp_", suffix=".md")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(content)
        os.replace(tmp, dest)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise

    return dest


# ---------------------------------------------------------------------------
# Interactive dialog
# ---------------------------------------------------------------------------

def run_dialog() -> dict:
    """Interactively prompt the user with the 3 persona questions.

    Returns:
        PersonaAnswers dict: {name, tone, non_negotiables (list[str])}.
    """
    answers: dict = {}
    default_name = (
        os.environ.get("USER") or os.environ.get("USERNAME") or "friend"
    )

    for q in QUESTIONS:
        key = q["key"]
        prompt_text = q["prompt"]
        default = q["default"]

        if key == "name":
            display_default = default_name
            raw = input(f"{prompt_text}[{display_default}]: ").strip()
            answers[key] = raw if raw else display_default
        elif key == "non_negotiables":
            raw = input(prompt_text).strip()
            if raw:
                answers[key] = [
                    part.strip() for part in raw.split(",") if part.strip()
                ]
            else:
                answers[key] = []
        else:
            raw = input(prompt_text).strip()
            answers[key] = raw if raw else (default or "")

    return answers
