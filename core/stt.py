"""Local speech-to-text (faster-whisper) and speech detection (Silero VAD, bundled with it).

- Audio never leaves the PC; no internet needed after the one-time model download.
- The meeting's Key terms are passed as `initial_prompt` / `hotwords`, so terms like SD-WAN
  are heard correctly far more often. Whisper also adds punctuation ("?"), a strong question signal.
- Silero VAD tells speech from music, keyboard clicks and notification sounds.

Google speech-to-text stays available: config.json → "stt": {"engine": "google"}.
"""
import logging
import os
import threading

try:
    import numpy as np
except Exception:  # pragma: no cover
    np = None

log = logging.getLogger("interlyq.stt")

SETTINGS = {
    "engine": "auto",            # auto = whisper when faster-whisper is installed, else google
    "whisper_model": "small.en",  # Ryzen 5 3600 class CPU: small.en / distil-small.en; slower PC: base.en
    "compute_type": "int8",
    "beam_size": 1,              # 1 = fastest; 5 = a little more accurate
    "vad": "silero",             # silero | energy
    "cpu_threads": 0,            # 0 = auto (a quarter of the cores, 2-4), the rest stay with Ollama
}

_model, _model_name, _lock = None, None, threading.Lock()


def configure(settings):
    SETTINGS.update({k: v for k, v in (settings or {}).items() if k in SETTINGS})


def whisper_installed():
    try:
        import faster_whisper  # noqa: F401
        return True
    except Exception:
        return False


def engine():
    name = SETTINGS.get("engine", "auto")
    if name == "auto":
        return "whisper" if whisper_installed() else "google"
    if name == "whisper" and not whisper_installed():
        log.warning("faster-whisper not installed: using Google speech-to-text")
        return "google"
    return name


def load_model():
    """Load (and on first use download, ~250 MB) the Whisper model once per run."""
    global _model, _model_name
    name = SETTINGS["whisper_model"]
    with _lock:
        if _model is None or _model_name != name:
            from faster_whisper import WhisperModel
            log.info("loading whisper model %s", name)
            # leave most CPU cores to Ollama: both on the CPU at full speed slows the answer a lot
            threads = SETTINGS.get("cpu_threads") or max(2, min(4, (os.cpu_count() or 4) // 4))
            _model = WhisperModel(name, device="cpu", compute_type=SETTINGS["compute_type"],
                                  cpu_threads=int(threads))
            _model_name = name
    return _model


def to_float16k(pcm, rate):
    """int16 bytes at any rate -> float32 mono 16 kHz (what Whisper and Silero expect)."""
    audio = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
    if rate != 16000 and len(audio):
        n = int(len(audio) * 16000 / rate)
        audio = np.interp(np.linspace(0, len(audio) - 1, n), np.arange(len(audio)), audio).astype(np.float32)
    return audio


def whisper_transcribe(pcm, rate, language="en-US", hints=None):
    model = load_model()
    audio = to_float16k(pcm, rate)
    lang = (language or "en").split("-")[0]
    if SETTINGS["whisper_model"].endswith(".en"):
        lang = "en"
    kwargs = dict(language=lang, beam_size=int(SETTINGS["beam_size"]), vad_filter=False,
                  condition_on_previous_text=False, without_timestamps=True)
    terms = ", ".join(hints[:40]) if hints else ""
    if terms:
        kwargs["initial_prompt"] = f"Meeting terms: {terms}."
        kwargs["hotwords"] = terms
    try:
        segments, _info = model.transcribe(audio, **kwargs)
    except TypeError:  # older faster-whisper without `hotwords`
        kwargs.pop("hotwords", None)
        segments, _info = model.transcribe(audio, **kwargs)
    return " ".join(s.text.strip() for s in segments).strip()


class SpeechGate:
    """Silero VAD on the last ~0.3 s of audio: True while someone is speaking.

    Falls back to None (caller uses the energy threshold) when Silero is unavailable.
    """

    WINDOW = 0.32

    def __init__(self):
        self.ok = False
        if SETTINGS.get("vad") != "silero" or np is None:
            return
        try:
            from faster_whisper.vad import VadOptions, get_speech_timestamps
            self._ts, self._opts = get_speech_timestamps, VadOptions(
                threshold=0.5, min_speech_duration_ms=90, min_silence_duration_ms=60, speech_pad_ms=0)
            self._ts(np.zeros(16000 // 2, dtype=np.float32), self._opts)  # load the model now
            self.ok = True
        except Exception as exc:
            log.info("Silero VAD not available (%s): using energy threshold", exc)

    def is_speech(self, recent_pcm, rate):
        if not self.ok:
            return None
        audio = to_float16k(recent_pcm, rate)
        try:
            return bool(self._ts(audio, self._opts))
        except Exception as exc:
            log.warning("VAD failed (%s): using energy threshold", exc)
            self.ok = False
            return None
