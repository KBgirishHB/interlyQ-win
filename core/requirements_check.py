"""Startup requirement checks for Windows (shown one by one in ui.setup_check).

Every check returns (ok, detail). A check never raises and never takes more than a few seconds.
"""
import importlib.util
import sys
from dataclasses import dataclass

import requests

PACKAGES = [("PySide6", "PySide6"), ("requests", "requests"), ("speech_recognition", "SpeechRecognition"),
            ("numpy", "numpy"), ("sounddevice", "sounddevice"), ("soundcard", "soundcard")]


@dataclass
class Requirement:
    key: str
    title: str
    how: str             # what to do when the check fails
    cmd: str = ""        # command to copy into PowerShell
    url: str = ""        # page to open
    required: bool = True


def requirements(cfg):
    model = cfg.provider_settings("ollama")["model"]
    return [
        Requirement("python", "Python 3.10 or newer",
                    "Install Python 3.12, then run run.bat again.",
                    "winget install -e --id Python.Python.3.12", "https://www.python.org/downloads/windows/"),
        Requirement("packages", "Python packages",
                    "Run this in the interlyQ-win folder (run.bat also does it on first start).",
                    r"venv\Scripts\python.exe -m pip install -r requirements.txt"),
        Requirement("ollama", "Ollama is installed and running",
                    "Install Ollama, then start it from the Start menu (llama icon in the tray).",
                    "winget install -e --id Ollama.Ollama", "https://ollama.com/download/windows"),
        Requirement("model", "A model is downloaded (Auto uses the fastest one)" if model == "auto"
                    else f"Model {model} is downloaded",
                    "Download a fast model (about 2 GB, one time). Also good on a CPU: qwen3:4b, phi4-mini.",
                    "ollama pull qwen2.5:3b" if model == "auto" else f"ollama pull {model}",
                    "https://ollama.com/library/qwen2.5"),
        Requirement("speakers", "Speaker / headset audio can be captured",
                    "Set your headset or speakers as the default playback device in Sound settings. "
                    "Bluetooth: use the Stereo device, not Hands-Free.",
                    "start ms-settings:sound"),
        Requirement("whisper", "Local speech-to-text (faster-whisper) is ready",
                    "Install it (the Whisper model, ~250 MB, downloads once on the first Live Meeting). "
                    "Without it, interlyQ uses Google speech-to-text online.",
                    r"venv\Scripts\python.exe -m pip install faster-whisper",
                    "https://github.com/SYSTRAN/faster-whisper", required=False),
        Requirement("internet", "Google speech service reachable (only used without local Whisper)",
                    "Check Wi-Fi, VPN or company proxy. Not needed when local speech-to-text is ready.",
                    "", "https://www.google.com", required=False),
    ]


def run_check(key, cfg):
    try:
        return _CHECKS[key](cfg)
    except Exception as exc:  # a broken check must never stop the app
        return False, f"Check failed: {exc}"


def _python(cfg):
    v = sys.version_info
    return v >= (3, 10), f"Python {v.major}.{v.minor}.{v.micro}"


def _packages(cfg):
    missing = [pip for mod, pip in PACKAGES if importlib.util.find_spec(mod) is None]
    return (not missing, "All installed" if not missing else "Missing: " + ", ".join(missing))


def _tags(cfg):
    base = cfg.provider_settings("ollama")["endpoint"].split("/api/")[0]
    resp = requests.get(f"{base}/api/tags", timeout=3)
    resp.raise_for_status()
    return {m.get("name", "") for m in resp.json().get("models", [])}


def _ollama(cfg):
    if cfg.get("provider", "ollama") != "ollama":
        return True, f"Not needed: using {cfg.get('provider')}"
    try:
        _tags(cfg)
        return True, "Running on this PC"
    except requests.RequestException:
        return False, "Not running or not installed"


def _model(cfg):
    if cfg.get("provider", "ollama") != "ollama":
        return True, f"Not needed: using {cfg.get('provider')}"
    from core.ai_engine import AIEngine
    model = cfg.provider_settings("ollama")["model"]
    try:
        installed = _tags(cfg)
    except requests.RequestException:
        return False, "Start Ollama first (step above)"
    if model == "auto":
        used = AIEngine(cfg).resolve_model("auto") if installed else None
        return (True, f"Auto uses {used} ({len(installed)} installed)") if used else (False, "No model yet")
    if model in installed or f"{model}:latest" in installed:
        return True, "Downloaded"
    return False, "Not downloaded yet"


def _speakers(cfg):
    from core.system_audio import system_audio_supported
    if not system_audio_supported():
        return False, "The 'soundcard' package is missing (see Python packages)"
    import soundcard
    speaker = soundcard.default_speaker()
    return (True, f"Listening device: {speaker.name}") if speaker else (False, "No default playback device")


def _whisper(cfg):
    from core import stt
    if not stt.whisper_installed():
        return False, "Not installed: Live Meeting uses Google speech-to-text (online)"
    name = (cfg.get("stt") or {}).get("whisper_model", "small.en")
    try:
        from faster_whisper.utils import download_model
        download_model(name, local_files_only=True)
        return True, f"Installed, model {name} downloaded (audio stays on this PC)"
    except Exception:
        return True, f"Installed; model {name} downloads on the first Live Meeting"


def _internet(cfg):
    from core import stt
    stt.configure(cfg.get("stt"))
    if stt.engine() == "whisper":
        return True, "Not needed: local speech-to-text is used"
    try:
        requests.get("https://www.google.com/generate_204", timeout=3)
        return True, "Reachable"
    except requests.RequestException:
        return False, "Not reachable: Live Meeting can't turn speech into text"


_CHECKS = {"python": _python, "packages": _packages, "ollama": _ollama, "model": _model,
           "speakers": _speakers, "whisper": _whisper, "internet": _internet}
