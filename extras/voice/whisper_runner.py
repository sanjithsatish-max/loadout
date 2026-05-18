"""Subprocess wrapper around the whisper.cpp binary.

Never imports pywhispercpp — we shell out to the native binary for speed.

Privacy note (CONTRACT §15 — approach B):
    Transcription requires a transient temp WAV file because the whisper.cpp
    binary's ``-f`` flag expects a file path.  No persistent audio is
    retained: the temp file is created with strict permissions (0o600 on
    Unix), its contents are zero-wiped, and it is unlinked unconditionally
    in a ``finally`` block.  Both the .wav and any .json sidecar are
    cleaned up.  Audio bytes exist in process memory only for the duration
    of the call; they are never written anywhere except this short-lived
    temp file.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Optional


class ModelMissingError(RuntimeError):
    """Raised when the ggml model file cannot be found."""


class WhisperBinaryMissingError(RuntimeError):
    """Raised when the whisper.cpp binary cannot be located."""


_DEFAULT_MODEL_PATH = Path("~/.claude/loadout/voice/models/ggml-tiny.en.bin")
_DEFAULT_BINARY_CANDIDATES = [
    Path("~/.local/bin/whisper"),
]
_MODEL_DOWNLOAD_URL = (
    "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-tiny.en.bin"
)


def _find_binary() -> Path:
    """Locate the whisper.cpp binary.

    Search order:
    1. ``WHISPER_BIN`` environment variable.
    2. ``~/.local/bin/whisper``.
    3. Anywhere on ``PATH``.
    """
    env_bin = os.environ.get("WHISPER_BIN")
    if env_bin:
        p = Path(env_bin).expanduser()
        if p.is_file():
            return p
        raise WhisperBinaryMissingError(
            f"WHISPER_BIN is set to '{env_bin}' but the file does not exist."
        )

    for candidate in _DEFAULT_BINARY_CANDIDATES:
        resolved = candidate.expanduser()
        if resolved.is_file():
            return resolved

    which = shutil.which("whisper")
    if which:
        return Path(which)

    raise WhisperBinaryMissingError(
        "whisper.cpp binary not found.  Install it and ensure it is on PATH, "
        "or set the WHISPER_BIN environment variable to its absolute path.  "
        "Build instructions: https://github.com/ggerganov/whisper.cpp"
    )


def _find_model(model_name: str = "ggml-tiny.en.bin") -> Path:
    """Return the path to the requested ggml model file."""
    model_dir = _DEFAULT_MODEL_PATH.parent.expanduser()
    candidate = model_dir / model_name
    if candidate.is_file():
        return candidate
    # Also check via WHISPER_MODEL_PATH env
    env_model = os.environ.get("WHISPER_MODEL_PATH")
    if env_model:
        p = Path(env_model).expanduser()
        if p.is_file():
            return p
    raise ModelMissingError(
        f"Model file '{model_name}' not found at '{candidate}'.  "
        f"Download it with:\n"
        f"  mkdir -p {model_dir}\n"
        f"  curl -L -o {candidate} {_MODEL_DOWNLOAD_URL}"
    )


def _parse_whisper_output(raw: str) -> str:
    """Parse whisper.cpp JSON output and return the transcript text.

    whisper.cpp ``--output-json`` emits something like::

        {"transcription":[{"text":" hello there"}]}

    Fall back to treating the entire output as plain text if JSON parsing fails.
    """
    raw = raw.strip()
    if not raw:
        return ""
    try:
        data = json.loads(raw)
        segments = data.get("transcription") or data.get("segments") or []
        parts = []
        for seg in segments:
            text = seg.get("text") or seg.get("transcript") or ""
            parts.append(text.strip())
        return " ".join(parts).strip()
    except (json.JSONDecodeError, TypeError, AttributeError):
        # Whisper may emit plain-text lines; return as-is stripped of timestamps.
        lines = []
        for line in raw.splitlines():
            line = line.strip()
            if line and not line.startswith("["):
                lines.append(line)
        return " ".join(lines).strip()


def transcribe(
    pcm_int16: bytes,
    language: str = "en",
    model_name: str = "ggml-tiny.en.bin",
) -> str:
    """Transcribe raw int16 PCM bytes using the whisper.cpp binary.

    Parameters
    ----------
    pcm_int16:
        Raw little-endian signed 16-bit PCM audio bytes (16 kHz mono).
    language:
        BCP-47 language code (default ``"en"``).
    model_name:
        Filename of the ggml model to use.

    Returns
    -------
    str
        The transcribed text, stripped of leading/trailing whitespace.

    Raises
    ------
    WhisperBinaryMissingError
        If the whisper.cpp binary cannot be found.
    ModelMissingError
        If the model file cannot be found.
    """
    binary = _find_binary()
    model = _find_model(model_name)

    # Approach B: write a transient WAV file because whisper.cpp requires a
    # file path via the -f flag.  The file is zero-wiped and unlinked in the
    # finally block regardless of success or failure (CONTRACT §15).
    fd = tempfile.mkstemp(suffix=".wav", dir=tempfile.gettempdir(), prefix="loadout_whisper_")
    tmp_path = fd[1]
    try:
        os.close(fd[0])
    except OSError:
        pass
    # Restrict permissions to owner-only on Unix.
    try:
        os.chmod(tmp_path, 0o600)
    except (OSError, AttributeError):
        pass  # Windows does not support chmod — acceptable

    try:
        with open(tmp_path, "wb") as fh:
            _write_wav(fh, pcm_int16, sample_rate=16000, channels=1)

        cmd = [
            str(binary),
            "-m", str(model),
            "-f", tmp_path,
            "-l", language,
            "--output-json",
            "--no-prints",
        ]
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=30,
        )
        # whisper.cpp may write JSON to stdout or to a sidecar file
        output = result.stdout or ""
        # If JSON sidecar was written:
        sidecar = Path(tmp_path + ".json")
        if not output.strip() and sidecar.exists():
            output = sidecar.read_text(encoding="utf-8")
            # Zero-wipe and unlink sidecar
            try:
                sidecar.write_bytes(b"\x00" * sidecar.stat().st_size)
            except OSError:
                pass
            sidecar.unlink(missing_ok=True)
        return _parse_whisper_output(output)
    finally:
        # Zero-wipe the WAV contents before unlinking (privacy).
        wav_path = Path(tmp_path)
        try:
            size = wav_path.stat().st_size
            with open(tmp_path, "wb") as fh:
                fh.write(b"\x00" * size)
        except OSError:
            pass
        wav_path.unlink(missing_ok=True)


def _write_wav(fh: object, pcm_int16: bytes, sample_rate: int, channels: int) -> None:
    """Write a minimal RIFF WAV header followed by PCM data."""
    import struct

    data_size = len(pcm_int16)
    bits_per_sample = 16
    byte_rate = sample_rate * channels * bits_per_sample // 8
    block_align = channels * bits_per_sample // 8

    header = struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF",
        36 + data_size,
        b"WAVE",
        b"fmt ",
        16,            # chunk size
        1,             # PCM format
        channels,
        sample_rate,
        byte_rate,
        block_align,
        bits_per_sample,
        b"data",
        data_size,
    )
    fh.write(header)  # type: ignore[attr-defined]
    fh.write(pcm_int16)
