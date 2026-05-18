"""Wake configuration dataclass and YAML load/save helpers."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

try:
    import yaml
except ImportError:  # pragma: no cover
    yaml = None  # type: ignore


_DEFAULT_CONFIG_PATH = Path("~/.claude/loadout/voice/wake_config.yaml")


@dataclass
class WakeConfig:
    """Configuration for the voice wake listener."""

    wake_phrase: str = "hey claude"
    threshold: float = 0.75
    model: str = "ggml-tiny.en.bin"
    prompt_capture_seconds: int = 8
    confirm_tone: bool = False
    language: str = "en"
    mic_device: Optional[str] = None
    last_response_path: str = "~/.claude/loadout/voice/last_response.txt"


def _config_path(path: Optional[Path] = None) -> Path:
    if path is not None:
        return Path(path)
    env = os.environ.get("VOICE_CONFIG_PATH")
    if env:
        return Path(env)
    return _DEFAULT_CONFIG_PATH.expanduser()


def load(path: Optional[Path] = None) -> WakeConfig:
    """Load WakeConfig from YAML.  Returns defaults when file is missing."""
    resolved = _config_path(path)
    if not resolved.exists():
        return WakeConfig()
    if yaml is None:
        raise ImportError("pyyaml is required to load wake_config.yaml")
    with resolved.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
    # Filter to known fields only (forward-compat)
    known = {f.name for f in WakeConfig.__dataclass_fields__.values()}  # type: ignore[attr-defined]
    filtered = {k: v for k, v in data.items() if k in known}
    return WakeConfig(**filtered)


def save(config: WakeConfig, path: Optional[Path] = None) -> None:
    """Persist WakeConfig to YAML using atomic write."""
    if yaml is None:
        raise ImportError("pyyaml is required to save wake_config.yaml")
    resolved = _config_path(path)
    resolved.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "wake_phrase": config.wake_phrase,
        "threshold": config.threshold,
        "model": config.model,
        "prompt_capture_seconds": config.prompt_capture_seconds,
        "confirm_tone": config.confirm_tone,
        "language": config.language,
        "mic_device": config.mic_device,
        "last_response_path": config.last_response_path,
    }
    tmp = resolved.with_suffix(".yaml.tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        yaml.safe_dump(data, fh, default_flow_style=False, allow_unicode=True)
    os.replace(tmp, resolved)
