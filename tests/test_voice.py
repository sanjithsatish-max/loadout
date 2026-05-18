"""Tests for extras/voice — all microphone, whisper.cpp, and claude CLI are mocked."""
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

# ---------------------------------------------------------------------------
# Availability guard for sounddevice-dependent tests
# ---------------------------------------------------------------------------

try:
    import sounddevice  # noqa: F401

    _SD_AVAILABLE = True
except Exception:
    _SD_AVAILABLE = False


# ---------------------------------------------------------------------------
# Imports under test
# ---------------------------------------------------------------------------

from extras.voice.wake_listener import match_wake_phrase, run_one_cycle
from extras.voice.audio_capture import AudioBuffer
from extras.voice.whisper_runner import (
    ModelMissingError,
    WhisperBinaryMissingError,
    _parse_whisper_output,
    transcribe,
)
from extras.voice.wake_config import WakeConfig, load as load_config, save as save_config


# ===========================================================================
# 1–3. match_wake_phrase
# ===========================================================================


def test_match_wake_exact():
    """Exact phrase matches."""
    assert match_wake_phrase("hey claude", "hey claude", 0.75) is True


def test_match_wake_fuzzy_prefix():
    """'hey clawd what time is it' should match 'hey claude' at >= 0.75."""
    assert match_wake_phrase("hey clawd what time is it", "hey claude", 0.75) is True


def test_match_wake_no_match():
    """'hello there' should not match 'hey claude'."""
    assert match_wake_phrase("hello there", "hey claude", 0.75) is False


def test_match_wake_empty_transcript():
    assert match_wake_phrase("", "hey claude", 0.75) is False


def test_match_wake_empty_phrase():
    assert match_wake_phrase("hey claude", "", 0.75) is False


# ===========================================================================
# 4. AudioBuffer.read_last_n_seconds
# ===========================================================================


def test_audio_buffer_read_last_n_seconds():
    """Buffer returns the correct tail slice as int16."""
    buf = AudioBuffer(sample_rate=16000, duration_s=3.0)

    # Push 2 seconds of 0.5 amplitude float32 samples
    two_sec = np.full(32000, 0.5, dtype=np.float32)
    buf.push_samples(two_sec)

    pcm = buf.read_last_n_seconds(1.0)

    # Should be 16000 int16 samples
    assert pcm.dtype == np.int16
    assert len(pcm) == 16000
    # 0.5 * 32767 ≈ 16383
    assert abs(int(pcm[0]) - 16383) <= 2


def test_audio_buffer_empty_returns_empty():
    buf = AudioBuffer(sample_rate=16000, duration_s=3.0)
    pcm = buf.read_last_n_seconds(1.0)
    assert pcm.dtype == np.int16
    assert len(pcm) == 0


def test_audio_buffer_ring_evicts_old_samples():
    """Ring buffer should not grow beyond capacity."""
    buf = AudioBuffer(sample_rate=16000, duration_s=1.0)  # 1s = 16000 samples max
    # Push 2s worth
    chunk = np.zeros(32000, dtype=np.float32)
    buf.push_samples(chunk)
    assert buf._total_samples <= 16000


@pytest.mark.skipif(not _SD_AVAILABLE, reason="sounddevice not installed")
def test_audio_buffer_start_stream_opens(monkeypatch):
    """start_stream opens an InputStream (mocked)."""
    mock_stream = MagicMock()
    mock_sd = MagicMock()
    mock_sd.InputStream.return_value = mock_stream

    with patch("extras.voice.audio_capture.sd", mock_sd), \
         patch("extras.voice.audio_capture._SD_AVAILABLE", True):
        buf = AudioBuffer()
        buf.start_stream()
        mock_sd.InputStream.assert_called_once()
        mock_stream.start.assert_called_once()
        buf.stop_stream()
        mock_stream.stop.assert_called_once()
        mock_stream.close.assert_called_once()


# ===========================================================================
# 5. whisper_runner.transcribe (mocked subprocess)
# ===========================================================================


def test_parse_whisper_output_json():
    """_parse_whisper_output handles whisper.cpp JSON format."""
    raw = json.dumps({"transcription": [{"text": " hello there"}, {"text": " how are you"}]})
    result = _parse_whisper_output(raw)
    assert result == "hello there how are you"


def test_parse_whisper_output_empty():
    assert _parse_whisper_output("") == ""
    assert _parse_whisper_output("   ") == ""


def test_parse_whisper_output_plain_text():
    """Falls back gracefully when output is not JSON."""
    result = _parse_whisper_output("hey claude")
    assert "hey claude" in result


def test_transcribe_mocked_subprocess(tmp_path):
    """transcribe() runs subprocess and returns parsed text."""
    fake_json = json.dumps({"transcription": [{"text": " hey claude"}]})

    fake_result = MagicMock()
    fake_result.stdout = fake_json
    fake_result.returncode = 0

    pcm_bytes = (np.zeros(16000, dtype=np.int16)).tobytes()

    with patch("extras.voice.whisper_runner._find_binary", return_value=Path("/usr/bin/whisper")), \
         patch("extras.voice.whisper_runner._find_model", return_value=tmp_path / "ggml-tiny.en.bin"), \
         patch("subprocess.run", return_value=fake_result):
        result = transcribe(pcm_bytes, language="en")

    assert result == "hey claude"


def test_transcribe_model_missing():
    """ModelMissingError raised when model file absent."""
    pcm_bytes = bytes(100)
    with patch("extras.voice.whisper_runner._find_binary", return_value=Path("/usr/bin/whisper")), \
         patch("extras.voice.whisper_runner._find_model", side_effect=ModelMissingError("missing")):
        with pytest.raises(ModelMissingError):
            transcribe(pcm_bytes)


def test_transcribe_binary_missing():
    """WhisperBinaryMissingError raised when binary absent."""
    pcm_bytes = bytes(100)
    with patch("extras.voice.whisper_runner._find_binary",
               side_effect=WhisperBinaryMissingError("no binary")):
        with pytest.raises(WhisperBinaryMissingError):
            transcribe(pcm_bytes)


# ===========================================================================
# 6. run_one_cycle — full mocked flow
# ===========================================================================


def test_run_one_cycle_wake_hit_invokes_claude(tmp_path):
    """When wake phrase detected, claude is invoked with the prompt text and
    last_response_path is written."""
    last_response = tmp_path / "last_response.txt"
    config = WakeConfig(
        wake_phrase="hey claude",
        threshold=0.75,
        prompt_capture_seconds=2,
        last_response_path=str(last_response),
    )

    buf = AudioBuffer(sample_rate=16000, duration_s=3.0)
    # Push some fake audio so buffer is non-empty
    buf.push_samples(np.zeros(32000, dtype=np.float32))

    transcripts = iter(["hey claude", "open the README file"])

    def fake_transcribe(pcm_bytes, language="en", model_name="ggml-tiny.en.bin"):
        return next(transcripts)

    spawned_prompts: list[str] = []

    def fake_spawn(prompt: str, timeout: int = 120) -> str:
        spawned_prompts.append(prompt)
        return "Here is your README."

    with patch("extras.voice.wake_listener.time") as mock_time:
        mock_time.sleep = lambda _: None  # Skip the capture sleep
        result = run_one_cycle(
            config,
            buf,
            _transcribe=fake_transcribe,
            _spawn=fake_spawn,
        )

    assert result == "Here is your README."
    assert spawned_prompts == ["open the README file"]
    assert last_response.exists()
    assert last_response.read_text(encoding="utf-8") == "Here is your README."


def test_run_one_cycle_no_wake(tmp_path):
    """When wake phrase not detected, claude is NOT invoked."""
    last_response = tmp_path / "last_response.txt"
    config = WakeConfig(
        wake_phrase="hey claude",
        threshold=0.75,
        prompt_capture_seconds=2,
        last_response_path=str(last_response),
    )
    buf = AudioBuffer(sample_rate=16000, duration_s=3.0)
    buf.push_samples(np.zeros(16000, dtype=np.float32))

    def fake_transcribe(pcm_bytes, language="en", model_name="ggml-tiny.en.bin"):
        return "hello world"

    spawned: list[str] = []

    def fake_spawn(prompt: str, timeout: int = 120) -> str:
        spawned.append(prompt)
        return ""

    result = run_one_cycle(config, buf, _transcribe=fake_transcribe, _spawn=fake_spawn)

    assert result is None
    assert spawned == []
    assert not last_response.exists()


def test_run_one_cycle_empty_buffer_returns_none(tmp_path):
    """Empty audio buffer returns None without any transcription."""
    config = WakeConfig(last_response_path=str(tmp_path / "resp.txt"))
    buf = AudioBuffer()

    calls: list = []

    def fake_transcribe(pcm_bytes, **kw):
        calls.append(pcm_bytes)
        return "hey claude"

    result = run_one_cycle(config, buf, _transcribe=fake_transcribe)
    assert result is None
    assert calls == []  # transcribe not called on empty buffer


# ===========================================================================
# 7. wake_config.load — defaults when file missing
# ===========================================================================


def test_wake_config_load_defaults_when_missing(tmp_path, monkeypatch):
    """load() returns WakeConfig defaults when the YAML file does not exist."""
    missing = tmp_path / "nonexistent" / "wake_config.yaml"
    cfg = load_config(path=missing)
    assert isinstance(cfg, WakeConfig)
    assert cfg.wake_phrase == "hey claude"
    assert cfg.threshold == 0.75
    assert cfg.model == "ggml-tiny.en.bin"
    assert cfg.prompt_capture_seconds == 8
    assert cfg.confirm_tone is False
    assert cfg.language == "en"
    assert cfg.mic_device is None


# ===========================================================================
# 8. wake_config.load ↔ save round-trip
# ===========================================================================


def test_wake_config_round_trip(tmp_path):
    """save() then load() returns an identical WakeConfig."""
    config_path = tmp_path / "wake_config.yaml"
    original = WakeConfig(
        wake_phrase="ok google",
        threshold=0.8,
        model="ggml-base.en.bin",
        prompt_capture_seconds=10,
        confirm_tone=True,
        language="fr",
        mic_device="Built-in Microphone",
        last_response_path=str(tmp_path / "resp.txt"),
    )
    save_config(original, path=config_path)
    loaded = load_config(path=config_path)

    assert loaded.wake_phrase == original.wake_phrase
    assert loaded.threshold == original.threshold
    assert loaded.model == original.model
    assert loaded.prompt_capture_seconds == original.prompt_capture_seconds
    assert loaded.confirm_tone == original.confirm_tone
    assert loaded.language == original.language
    assert loaded.mic_device == original.mic_device
    assert loaded.last_response_path == original.last_response_path


def test_wake_config_save_is_atomic(tmp_path):
    """save() uses atomic write (no .tmp file left behind)."""
    config_path = tmp_path / "wake_config.yaml"
    cfg = WakeConfig()
    save_config(cfg, path=config_path)

    tmp_file = config_path.with_suffix(".yaml.tmp")
    assert not tmp_file.exists(), ".tmp file should have been replaced"
    assert config_path.exists()


# ===========================================================================
# 9. Privacy: transcribe() leaves no .wav or .json files in tempdir
# ===========================================================================


def test_transcribe_no_persistent_audio(tmp_path):
    """After transcribe() completes, no .wav or .json temp files must remain.

    This verifies CONTRACT §15 Approach B — the temp file is zero-wiped and
    unlinked unconditionally.  We snapshot the temp dir before and after and
    assert no new loadout_whisper_*.wav or *.json files are present.
    """
    import glob
    import tempfile

    fake_json = json.dumps({"transcription": [{"text": " hello world"}]})
    fake_result = MagicMock()
    fake_result.stdout = fake_json
    fake_result.returncode = 0

    pcm_bytes = (np.zeros(16000, dtype=np.int16)).tobytes()

    # Snapshot existing loadout_whisper_* files before the call.
    tmpdir = tempfile.gettempdir()
    before = set(glob.glob(str(Path(tmpdir) / "loadout_whisper_*")))

    with patch("extras.voice.whisper_runner._find_binary", return_value=Path("/usr/bin/whisper")), \
         patch("extras.voice.whisper_runner._find_model", return_value=tmp_path / "ggml-tiny.en.bin"), \
         patch("subprocess.run", return_value=fake_result):
        result = transcribe(pcm_bytes, language="en")

    assert result == "hello world"

    after = set(glob.glob(str(Path(tmpdir) / "loadout_whisper_*")))
    new_files = after - before
    assert not new_files, f"Temp audio files not cleaned up: {new_files}"


# ===========================================================================
# 10. _validate_response_path boundary check
# ===========================================================================


def test_validate_response_path_rejects_escape(tmp_path):
    """Paths outside claude_home/loadout/voice/ must raise ValueError."""
    from extras.voice.wake_listener import _validate_response_path

    claude_home = tmp_path / ".claude"
    with pytest.raises(ValueError, match="must be under"):
        _validate_response_path("/etc/passwd", claude_home=claude_home)


def test_validate_response_path_accepts_valid(tmp_path):
    """A path under claude_home/loadout/voice/ must be accepted and dir created."""
    from extras.voice.wake_listener import _validate_response_path

    claude_home = tmp_path / ".claude"
    valid_path = claude_home / "loadout" / "voice" / "last_response.txt"
    resolved = _validate_response_path(str(valid_path), claude_home=claude_home)
    assert resolved == valid_path.resolve()
    assert valid_path.parent.exists()
