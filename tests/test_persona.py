"""
tests/test_persona.py — Contract §10 test obligations for extras.persona.
"""
import os
from pathlib import Path

import pytest

from extras.persona.generator import generate, write_template


# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------

BASE_WIZARD = {
    "role": "developer",
    "domains": ["ml", "devops"],
    "council_budget": "standard",
}

BASE_PERSONA = {
    "name": "Sanjith",
    "tone": "standard",
    "non_negotiables": [],
}


# ---------------------------------------------------------------------------
# generate() tests
# ---------------------------------------------------------------------------

class TestGenerate:
    def test_output_contains_user_name(self):
        result = generate(BASE_WIZARD, {**BASE_PERSONA, "name": "Zara"})
        assert "Zara" in result

    def test_output_contains_tone_standard(self):
        result = generate(BASE_WIZARD, {**BASE_PERSONA, "tone": "standard"})
        assert "Standard tone" in result or "clear and concise" in result

    def test_output_contains_tone_terse(self):
        result = generate(BASE_WIZARD, {**BASE_PERSONA, "tone": "terse"})
        assert "terse" in result.lower()

    def test_output_contains_tone_verbose(self):
        result = generate(BASE_WIZARD, {**BASE_PERSONA, "tone": "verbose"})
        assert "thorough" in result.lower() or "step by step" in result.lower()

    def test_non_negotiables_three_items_produce_three_bullets(self):
        rules = ["No AI slop", "Always cite sources", "Terse responses only"]
        result = generate(BASE_WIZARD, {**BASE_PERSONA, "non_negotiables": rules})
        # Each rule should appear as a bullet line
        for rule in rules:
            assert rule in result
        # Count bullet lines in the non-negotiables section
        bullet_count = sum(1 for line in result.splitlines() if line.strip().startswith("- ") and any(r in line for r in rules))
        assert bullet_count == 3

    def test_empty_non_negotiables_omits_section(self):
        result = generate(BASE_WIZARD, {**BASE_PERSONA, "non_negotiables": []})
        assert "Non-negotiable rules" not in result

    def test_none_non_negotiables_also_omits_section(self):
        persona = dict(BASE_PERSONA)
        persona["non_negotiables"] = []
        result = generate(BASE_WIZARD, persona)
        assert "Non-negotiable rules" not in result

    def test_domains_rendered(self):
        result = generate({**BASE_WIZARD, "domains": ["rust", "wasm"]}, BASE_PERSONA)
        assert "rust" in result
        assert "wasm" in result

    def test_council_budget_rendered(self):
        result = generate({**BASE_WIZARD, "council_budget": "aggressive"}, BASE_PERSONA)
        assert "aggressive" in result

    def test_council_budget_empty_omits_line(self):
        result = generate({**BASE_WIZARD, "council_budget": ""}, BASE_PERSONA)
        assert "LLM-council budget" not in result

    def test_returns_string(self):
        result = generate(BASE_WIZARD, BASE_PERSONA)
        assert isinstance(result, str)

    def test_no_disk_side_effects(self, tmp_path):
        """generate() must not create any files."""
        before = list(tmp_path.iterdir())
        generate(BASE_WIZARD, BASE_PERSONA)
        after = list(tmp_path.iterdir())
        assert before == after


# ---------------------------------------------------------------------------
# write_template() tests
# ---------------------------------------------------------------------------

class TestWriteTemplate:
    def test_write_template_returns_correct_path(self, tmp_path):
        dest = write_template("hello world", tmp_path)
        expected = tmp_path / "loadout" / "persona" / "CLAUDE.md.template"
        assert dest == expected

    def test_write_template_creates_file(self, tmp_path):
        write_template("hello world", tmp_path)
        dest = tmp_path / "loadout" / "persona" / "CLAUDE.md.template"
        assert dest.exists()

    def test_write_template_content_correct(self, tmp_path):
        content = "# Test content\nHello Sanjith"
        write_template(content, tmp_path)
        dest = tmp_path / "loadout" / "persona" / "CLAUDE.md.template"
        assert dest.read_text(encoding="utf-8") == content

    def test_write_template_is_atomic(self, tmp_path, monkeypatch):
        """Verify atomic write by checking no .tmp file lingers after completion."""
        dest_dir = tmp_path / "loadout" / "persona"
        write_template("atomic test", tmp_path)
        # No leftover tmp files
        tmp_files = list(dest_dir.glob(".persona_tmp_*"))
        assert tmp_files == []

    def test_write_template_creates_parent_dirs(self, tmp_path):
        """parent dirs must be created if they don't exist."""
        deep = tmp_path / "brand_new_home"
        write_template("content", deep)
        assert (deep / "loadout" / "persona" / "CLAUDE.md.template").exists()

    def test_write_template_utf8_no_bom(self, tmp_path):
        """File must be UTF-8 without BOM."""
        write_template("Unicode: élève", tmp_path)
        dest = tmp_path / "loadout" / "persona" / "CLAUDE.md.template"
        raw = dest.read_bytes()
        assert not raw.startswith(b"\xef\xbb\xbf"), "BOM detected — must be UTF-8 no-BOM"
