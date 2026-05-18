"""Microphone capture via sounddevice with an in-memory ring buffer.

No audio is ever written to disk.  The ring buffer holds the last
`duration_s` seconds of 16 kHz mono float32 PCM.
"""
from __future__ import annotations

import threading
from collections import deque
from typing import Callable, Optional

import numpy as np

try:
    import sounddevice as sd  # type: ignore

    _SD_AVAILABLE = True
except Exception:  # pragma: no cover
    _SD_AVAILABLE = False
    sd = None  # type: ignore

SAMPLE_RATE = 16_000
_CHANNELS = 1
_DTYPE = "float32"


class AudioBuffer:
    """In-memory ring buffer of recent PCM audio."""

    def __init__(self, sample_rate: int = SAMPLE_RATE, duration_s: float = 3.0) -> None:
        self.sample_rate = sample_rate
        self.duration_s = duration_s
        self._maxlen = int(sample_rate * duration_s)
        self._buf: deque[np.ndarray] = deque()
        self._total_samples: int = 0
        self._lock = threading.Lock()
        self._stream: Optional[object] = None

    # ------------------------------------------------------------------
    # Internal helpers

    def _push(self, chunk: np.ndarray) -> None:
        """Append a chunk; evict oldest samples when capacity exceeded."""
        with self._lock:
            self._buf.append(chunk.copy())
            self._total_samples += len(chunk)
            # Trim from the front
            while self._total_samples > self._maxlen and self._buf:
                oldest = self._buf.popleft()
                self._total_samples -= len(oldest)

    # ------------------------------------------------------------------
    # Public API

    def start_stream(self, callback: Optional[Callable[[np.ndarray], None]] = None) -> None:
        """Open a sounddevice InputStream; push each chunk into the ring buffer.

        An optional *callback* is called with each float32 chunk for downstream
        processing (e.g. passing to the whisper runner).
        """
        if not _SD_AVAILABLE:
            raise RuntimeError("sounddevice is not installed.  Run: pip install sounddevice")

        def _sd_callback(indata: np.ndarray, frames: int, time: object, status: object) -> None:
            mono = indata[:, 0] if indata.ndim > 1 else indata.flatten()
            self._push(mono)
            if callback is not None:
                callback(mono.copy())

        self._stream = sd.InputStream(
            samplerate=self.sample_rate,
            channels=_CHANNELS,
            dtype=_DTYPE,
            callback=_sd_callback,
        )
        self._stream.start()  # type: ignore[union-attr]

    def stop_stream(self) -> None:
        """Stop and close the sounddevice stream."""
        if self._stream is not None:
            self._stream.stop()  # type: ignore[union-attr]
            self._stream.close()  # type: ignore[union-attr]
            self._stream = None

    def read_last_n_seconds(self, n: float) -> np.ndarray:
        """Return the last *n* seconds of audio as int16 PCM.

        Returns a 1-D int16 numpy array.  If fewer samples exist than
        requested, returns whatever is in the buffer (no zero-padding).
        """
        want = int(self.sample_rate * n)
        with self._lock:
            if not self._buf:
                return np.zeros(0, dtype=np.int16)
            combined = np.concatenate(list(self._buf))

        # Take only the last `want` samples
        sliced = combined[-want:] if len(combined) >= want else combined
        # Convert float32 [-1, 1] → int16
        clamped = np.clip(sliced, -1.0, 1.0)
        return (clamped * 32767).astype(np.int16)

    def push_samples(self, chunk: np.ndarray) -> None:
        """Inject synthetic samples (used in tests without a real microphone)."""
        self._push(chunk)
