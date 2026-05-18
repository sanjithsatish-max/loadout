"""
tests/test_docs.py — W6 documentation tests.

Validates:
  - Code block parseability (python, bash/sh, powershell, yaml, json)
  - Relative link integrity across README + docs/
  - README contains all 11 required sections
  - 60-second-demo.md has >= 6 scene blocks with time ranges
"""

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

REPO_ROOT = Path(__file__).parent.parent
README = REPO_ROOT / "README.md"
DOCS_DIR = REPO_ROOT / "docs"

# Markdown files to scan (README + all docs/*.md)
MD_FILES = [README] + sorted(DOCS_DIR.glob("*.md"))

_FENCE_RE = re.compile(
    r"```(?P<lang>\w*)\n(?P<body>.*?)```",
    re.DOTALL,
)

_LINK_RE = re.compile(
    r"\[(?:[^\]]*)\]\((?P<href>[^)]+)\)"
)

_TIME_RANGE_RE = re.compile(
    r"\d+:\d{2}[–\-]\d+:\d{2}"
)

_HEADING_RE = re.compile(r"^#{1,6}\s+(.+)$", re.MULTILINE)


def _extract_code_blocks(md_path: Path) -> list[tuple[Path, str, str]]:
    """Return list of (file, language, body) for every fenced block."""
    text = md_path.read_text(encoding="utf-8")
    results = []
    for m in _FENCE_RE.finditer(text):
        lang = m.group("lang").lower().strip()
        body = m.group("body")
        results.append((md_path, lang, body))
    return results


def _all_code_blocks() -> list[tuple[Path, str, str]]:
    blocks = []
    for f in MD_FILES:
        if f.exists():
            blocks.extend(_extract_code_blocks(f))
    return blocks


def _extract_relative_links(md_path: Path) -> list[tuple[Path, str]]:
    """Return (source_file, href) for every relative link."""
    text = md_path.read_text(encoding="utf-8")
    results = []
    for m in _LINK_RE.finditer(text):
        href = m.group("href")
        # Skip absolute URLs, mailto, and anchors-only
        if href.startswith(("http://", "https://", "mailto:", "#")):
            continue
        # Strip trailing anchor
        href_no_anchor = href.split("#")[0]
        if href_no_anchor:
            results.append((md_path, href_no_anchor))
    return results


# ---------------------------------------------------------------------------
# Parametrize code blocks
# ---------------------------------------------------------------------------

_BLOCK_PARAMS = [
    pytest.param(f, lang, body, id=f"{f.name}::{lang}::{i}")
    for i, (f, lang, body) in enumerate(_all_code_blocks())
]


class TestCodeBlocks:
    """Every fenced code block in README + docs/*.md must be syntactically parseable."""

    @pytest.mark.parametrize("md_file,lang,body", _BLOCK_PARAMS)
    def test_code_block_parseable(self, md_file, lang, body):
        if lang == "python":
            try:
                compile(body, "<string>", "exec")
            except SyntaxError as e:
                pytest.fail(f"{md_file.name}: Python syntax error: {e}\n\nBlock:\n{body}")

        elif lang in ("bash", "sh"):
            # Only check if bash is available; skip on Windows without bash
            bash = _find_bash()
            if bash is None:
                pytest.skip("bash not available on this platform")
            result = subprocess.run(
                [bash, "-n"],
                input=body.encode(),
                capture_output=True,
            )
            if result.returncode != 0:
                pytest.fail(
                    f"{md_file.name}: bash -n parse error:\n"
                    f"{result.stderr.decode()}\n\nBlock:\n{body}"
                )

        elif lang == "powershell":
            # Heuristic check: balanced braces
            _check_balanced_braces(md_file, body)

        elif lang == "yaml":
            try:
                yaml.safe_load(body)
            except yaml.YAMLError as e:
                pytest.fail(f"{md_file.name}: YAML parse error: {e}\n\nBlock:\n{body}")

        elif lang == "json":
            try:
                json.loads(body)
            except json.JSONDecodeError as e:
                pytest.fail(f"{md_file.name}: JSON parse error: {e}\n\nBlock:\n{body}")

        # Unknown/no language — skip silently
        else:
            pass


def _find_bash() -> str | None:
    """Return path to bash, or None if not found."""
    import shutil
    return shutil.which("bash")


def _check_balanced_braces(md_file: Path, body: str) -> None:
    """Check that { } braces are balanced in a PowerShell snippet."""
    depth = 0
    for ch in body:
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        if depth < 0:
            pytest.fail(f"{md_file.name}: PowerShell block has unmatched '}}'\n\nBlock:\n{body}")
    if depth != 0:
        pytest.fail(
            f"{md_file.name}: PowerShell block has {depth} unclosed '{{'"
            f"\n\nBlock:\n{body}"
        )


# ---------------------------------------------------------------------------
# Link integrity
# ---------------------------------------------------------------------------

class TestLinkIntegrity:
    """All relative markdown links resolve to existing files in this repo."""

    def _collect_links(self) -> list[tuple[Path, str]]:
        links = []
        for f in MD_FILES:
            if f.exists():
                links.extend(_extract_relative_links(f))
        return links

    def test_relative_links_exist(self):
        broken = []
        for source_file, href in self._collect_links():
            # Resolve relative to the file's directory
            target = (source_file.parent / href).resolve()
            if not target.exists():
                broken.append(f"{source_file.name} -> {href} (resolved: {target})")
        if broken:
            pytest.fail(
                f"{len(broken)} broken relative link(s):\n" + "\n".join(broken)
            )


# ---------------------------------------------------------------------------
# README structure
# ---------------------------------------------------------------------------

REQUIRED_SECTIONS = [
    "Loadout",           # Title (section 1)
    "Demo",              # Section 2 — demo embed
    "Install",           # Section 3
    "What you get",      # Section 4
    "Who this is for",   # Section 5
    "What this is NOT",  # Section 6
    "Prerequisites",     # Section 7
    "Customization",     # Section 8
    "Update",            # Section 9 (Update / Uninstall)
    "License",           # Section 10
    "Co-author",         # Section 11
]


class TestREADMEStructure:
    """README contains all 11 required sections from CONTRACT §13."""

    def test_all_required_sections_present(self):
        assert README.exists(), "README.md not found at repo root"
        text = README.read_text(encoding="utf-8")
        headings = _HEADING_RE.findall(text)
        # Include title line too
        headings_and_title = [text.split("\n")[0]] + headings

        missing = []
        for required in REQUIRED_SECTIONS:
            found = any(required.lower() in h.lower() for h in headings_and_title)
            if not found:
                missing.append(required)

        if missing:
            pytest.fail(
                f"README missing {len(missing)} required section(s): {missing}\n"
                f"Found headings: {headings_and_title}"
            )


# ---------------------------------------------------------------------------
# Demo storyboard
# ---------------------------------------------------------------------------

class TestDemoStoryboard:
    """docs/60-second-demo.md has >= 6 scene blocks with time ranges."""

    def test_minimum_six_scenes(self):
        demo_path = DOCS_DIR / "60-second-demo.md"
        assert demo_path.exists(), "docs/60-second-demo.md not found"
        text = demo_path.read_text(encoding="utf-8")
        matches = _TIME_RANGE_RE.findall(text)
        assert len(matches) >= 6, (
            f"Expected >= 6 time ranges in 60-second-demo.md, found {len(matches)}: {matches}"
        )
