"""Main voice wake-word listener loop.

Flow:
  microphone → AudioBuffer → whisper_runner → match_wake_phrase
  → if match: capture prompt audio → transcribe → spawn claude → write response
"""
from __future__ import annotations

import difflib
import logging
import os
import re
import subprocess
import time
from pathlib import Path
from typing import Optional

from .audio_capture import AudioBuffer
from .wake_config import WakeConfig, load as load_config
from .whisper_runner import transcribe

logger = logging.getLogger(__name__)

_PUNCT_RE = re.compile(r"[^\w\s]")


def _normalize(text: str) -> str:
    """Lowercase and strip punctuation."""
    return _PUNCT_RE.sub("", text.lower()).strip()


def match_wake_phrase(transcript: str, wake: str, threshold: float = 0.75) -> bool:
    """Return True if *transcript* contains the wake phrase with ratio >= threshold.

    Uses ``difflib.SequenceMatcher`` on the normalized strings.  The match is
    performed on the leading portion of the transcript (same length as wake phrase)
    so that a prefix hit ("hey claude what time is it") scores as a match.
    """
    t_norm = _normalize(transcript)
    w_norm = _normalize(wake)
    if not w_norm:
        return False

    # Try prefix of the same word-count as wake phrase
    wake_words = w_norm.split()
    t_words = t_norm.split()
    prefix = " ".join(t_words[: len(wake_words)])

    ratio = difflib.SequenceMatcher(None, prefix, w_norm).ratio()
    if ratio >= threshold:
        return True

    # Also try full-string match (handles partial matches anywhere)
    ratio_full = difflib.SequenceMatcher(None, t_norm, w_norm).ratio()
    return ratio_full >= threshold


def _spawn_claude(prompt: str, timeout: int = 120) -> str:
    """Invoke ``claude --print <prompt>`` and return stdout.

    Subprocess uses list-args (never shell=True).
    """
    cmd = ["claude", "--print", prompt]
    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    return result.stdout.strip()


def _validate_response_path(path: str | Path, claude_home: Path | None = None) -> Path:
    """Resolve *path* and verify it sits under ``claude_home/loadout/voice/``.

    Raises ValueError if the resolved path escapes the allowed root.
    Creates the parent directory if it does not yet exist.
    """
    if claude_home is None:
        claude_home = Path.home() / ".claude"
    resolved = Path(path).expanduser().resolve()
    allowed_root = (claude_home / "loadout" / "voice").resolve()
    if not resolved.is_relative_to(allowed_root):
        raise ValueError(
            f"last_response_path must be under {allowed_root}; got {resolved}"
        )
    resolved.parent.mkdir(parents=True, exist_ok=True)
    return resolved


def _write_response(response: str, path: str) -> None:
    resolved = Path(path).expanduser()
    resolved.parent.mkdir(parents=True, exist_ok=True)
    resolved.write_text(response, encoding="utf-8")


def run_one_cycle(
    config: WakeConfig,
    audio_buf: AudioBuffer,
    *,
    _transcribe=None,
    _spawn=None,
) -> Optional[str]:
    """Single detect-and-respond cycle.  Returns response text or None on no wake.

    Parameters
    ----------
    config:
        Active WakeConfig.
    audio_buf:
        Populated AudioBuffer (must have samples pushed in before calling).
    _transcribe:
        Override for ``whisper_runner.transcribe`` (used in tests).
    _spawn:
        Override for ``_spawn_claude`` (used in tests).
    """
    _tx = _transcribe or transcribe
    _sp = _spawn or _spawn_claude

    # 1. Read detection window
    detection_pcm = audio_buf.read_last_n_seconds(3)
    if detection_pcm.size == 0:
        return None

    detect_text = _tx(detection_pcm.tobytes(), language=config.language)
    logger.debug("Detection transcript: %r", detect_text)

    if not match_wake_phrase(detect_text, config.wake_phrase, config.threshold):
        return None

    logger.info("Wake phrase detected.  Capturing prompt (%ds)…", config.prompt_capture_seconds)

    # 2. Capture prompt window (sleep to gather audio, then read)
    time.sleep(config.prompt_capture_seconds)
    prompt_pcm = audio_buf.read_last_n_seconds(config.prompt_capture_seconds)
    prompt_text = _tx(prompt_pcm.tobytes(), language=config.language)
    logger.info("Prompt transcript: %r", prompt_text)

    if not prompt_text:
        logger.warning("Empty prompt transcript; skipping claude invocation.")
        return None

    # 3. Spawn claude
    response = _sp(prompt_text)
    logger.info("Claude response: %r", response)

    # 4. Write response
    _write_response(response, config.last_response_path)

    return response


def main() -> None:  # pragma: no cover
    """Entry point for ``python -m extras.voice.wake_listener``."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    config = load_config()

    logger.info(
        "Voice wake listener starting.  Phrase=%r  threshold=%.2f",
        config.wake_phrase,
        config.threshold,
    )

    buf = AudioBuffer(sample_rate=16000, duration_s=max(3.0, float(config.prompt_capture_seconds)))

    try:
        buf.start_stream()
        logger.info("Microphone stream open.  Listening…")
        while True:
            try:
                run_one_cycle(config, buf)
            except KeyboardInterrupt:
                break
            except Exception as exc:
                logger.error("Cycle error: %s", exc, exc_info=True)
            time.sleep(0.5)
    finally:
        buf.stop_stream()
        logger.info("Listener stopped.")


if __name__ == "__main__":  # pragma: no cover
    main()
