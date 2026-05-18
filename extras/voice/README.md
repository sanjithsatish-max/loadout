# extras/voice — Loadout v1.5 Voice Wake Module

Say **"hey claude"** to invoke the Claude CLI hands-free.  Local-only inference
via whisper.cpp.  Zero cloud, zero ongoing cost, zero mic data leaves the machine.

---

## Prerequisites

| Requirement | Install |
|---|---|
| Python 3.11+ | <https://python.org> |
| PortAudio | `brew install portaudio` / `apt install libportaudio2` / Windows: bundled in sounddevice wheel |
| sounddevice | `pip install sounddevice` (included in loadout requirements.txt) |
| numpy | `pip install numpy` (included) |
| whisper.cpp binary | See §"Install whisper.cpp" below |
| ggml-tiny.en.bin model | See §"Download the model" below |

---

## Install whisper.cpp

```bash
git clone https://github.com/ggerganov/whisper.cpp
cd whisper.cpp
make
# Place the binary on PATH or set WHISPER_BIN env var
cp main ~/.local/bin/whisper
```

Windows (MSYS2 / WSL or pre-built):
```powershell
# Download pre-built release from https://github.com/ggerganov/whisper.cpp/releases
# Then set WHISPER_BIN to its absolute path in your environment:
$env:WHISPER_BIN = "C:\tools\whisper\whisper.exe"
```

---

## Download the model

The listener defaults to `ggml-tiny.en.bin` (~75 MB).  Download it once:

```bash
mkdir -p ~/.claude/loadout/voice/models
curl -L -o ~/.claude/loadout/voice/models/ggml-tiny.en.bin \
  https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-tiny.en.bin
```

To use a larger model (more accurate, slower), change `model` in your
`wake_config.yaml` and download accordingly:

```bash
# base model (~142 MB)
curl -L -o ~/.claude/loadout/voice/models/ggml-base.en.bin \
  https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-base.en.bin
```

---

## Configuration

Edit `~/.claude/loadout/voice/wake_config.yaml` (created automatically on first run
with defaults):

```yaml
wake_phrase: "hey claude"
threshold: 0.75          # fuzzy-match ratio; lower = more lenient
model: "ggml-tiny.en.bin"
prompt_capture_seconds: 8
confirm_tone: false
language: "en"
mic_device: null         # null = system default; or a device name string
last_response_path: "~/.claude/loadout/voice/last_response.txt"
```

---

## Running manually

```bash
python -m extras.voice.wake_listener
```

---

## OS autostart (service templates)

Templates are in `extras/voice/service/`.  They use `{{LOADOUT_CLAUDE_HOME}}` which
is resolved by `bundle_install.install_settings_additions()` at install time.

### Linux (systemd --user)

```bash
cp service/voice.service.linux ~/.config/systemd/user/loadout-voice.service
systemctl --user enable loadout-voice.service
systemctl --user start loadout-voice.service
```

### macOS (launchd)

```bash
cp service/voice.plist.macos ~/Library/LaunchAgents/com.loadout.voice-wake.plist
launchctl load ~/Library/LaunchAgents/com.loadout.voice-wake.plist
```

### Windows (Task Scheduler)

```powershell
schtasks /Create /XML service\voice.xml.windows /TN "Loadout\VoiceWake"
```

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| `WhisperBinaryMissingError` | Build whisper.cpp and set `WHISPER_BIN` |
| `ModelMissingError` | Run the curl download command above |
| `RuntimeError: sounddevice is not installed` | `pip install sounddevice` |
| No wake detection | Lower `threshold` (e.g. 0.65); ensure mic is the default device |
| High CPU usage | Switch to `ggml-tiny.en.bin` (fastest model) |
| `claude` not found | Ensure `claude` CLI is on PATH |

---

## Wizard integration (v1.5 / W7.1 TODO)

The wizard's Q5 should expose:

```
[ ] Voice wake — say "hey claude" to invoke (v1.5)
```

This requires a patch to `installer/wizard.py` (owned by W1) to add `voice` to the
`extras` dict returned by `run()`.  That patch is tracked as a separate **W7.1** task
and MUST NOT be done here (W1 file boundary).

---

## Out of scope for v1.5

- Continuous wake-word retraining
- Multi-language wake phrases (English only)
- TTS response readback
- Sentinel-specific authentication
