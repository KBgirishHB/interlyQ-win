"""Load / save user preferences (config.json) and shared paths."""
import copy
import json
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
ASSETS_DIR = BASE_DIR / "assets"
DATA_DIR = BASE_DIR / "data"
CONFIG_PATH = BASE_DIR / "config.json"
DB_PATH = BASE_DIR / "interlyq_memory.db"
BOOKMARKS_PATH = DATA_DIR / "bookmarks.json"
FLASHCARDS_PATH = DATA_DIR / "flashcards.json"

PROVIDERS = {"ollama": "Ollama (local)", "nim": "Nvidia NIM", "groq": "Groq"}
API_KEY_ENV = {"nim": "NVIDIA_API_KEY", "groq": "GROQ_API_KEY"}

DEFAULTS = {
    # Appearance
    "opacity": 75,
    "text_color": "#00FFD1",
    "accent_color": "#00A8FF",
    "font_size": 12,
    "always_on_top": True,
    # off by default: tell people you use an AI assistant. On = screen shares/recordings don't show it
    "hide_from_screen_share": False,
    "minimize_to_tray": False,
    "window": {"x": None, "y": None, "w": 380, "h": 520},
    # Audio
    "audio_device": None,          # sounddevice index (None = system default)
    "audio_device_name": "",       # saved name, used to re-find the device if indexes shift
    "silence_seconds": 2.0,
    "speech_language": "en-US",
    # Speech-to-text: local faster-whisper (audio stays on the PC) + Silero VAD; "google" = online
    "stt": {"engine": "auto", "whisper_model": "small.en", "compute_type": "int8", "beam_size": 1,
            "vad": "silero"},
    # AI
    "provider": "ollama",
    "auto_fallback": True,         # try other providers that have an API key if the primary fails
    "providers": {
        # 127.0.0.1, not localhost: Windows tries IPv6 ::1 first, which adds a delay per request
        "ollama": {"endpoint": "http://127.0.0.1:11434/api/chat", "model": "auto",  # auto = fastest model in `ollama list`
                   "api_key": "", "task_models": {}},
        "nim": {"endpoint": "https://integrate.api.nvidia.com/v1/chat/completions",
                "model": "meta/llama-3.1-8b-instruct", "api_key": "", "task_models": {}},
        "groq": {"endpoint": "https://api.groq.com/openai/v1/chat/completions",
                 "model": "llama-3.1-8b-instant", "api_key": "", "task_models": {}},
    },
    # Token budget per task (max output tokens). Small caps = fast + cheap.
    "max_tokens": {"answer": 400, "teach": 900, "flashcards": 700, "quiz": 900, "meeting": 230, "meeting_fast": 110},
    # Live Meeting mode: continuous listening + streamed answers
    # silence_seconds: end of speech (Silero VAD makes a short value safe); a sentence that stops
    # mid-thought waits pause_seconds for the rest, a finished one only settle_seconds
    "meeting": {"silence_seconds": 0.5, "max_utterance_seconds": 20,
                "settle_seconds": 0.5, "pause_seconds": 1.6, "merge_seconds": 8,
                "examples_per_question": 2,
                "fast_mode": True,       # CPU fast mode: short prompt + 2-3 sentence answers (local model)
                "context_chars": 600, "auto_answer": True,
                "context": "",           # (older single-box context; kept for upgrades)
                # Live Meeting setup template, shown when Live Meeting starts = the model's memory
                "profile": {"topic": "", "terms": "", "examples": "", "roles": "", "role": ""},
                "auto_start": True,    # start listening as soon as the app opens
                "source": "speakers"}, # "speakers" = what the PC plays (not your mic) | "mic"
    "temperature": 0.3,
    "ollama_gpu": "auto",          # auto = skip an NVIDIA GPU under 4 GB (GT 710…) | "cpu" | "gpu"
    "num_ctx": 4096,               # Ollama context window
    "ollama_keep_alive": "30m",    # keep model in RAM, avoids slow reloads
    "request_timeout": 120,
    "history_turns": 10,
    # Learning
    "teach_mode": False,
    "stats": {"questions": 0, "topics": [], "quiz_correct": 0, "quiz_total": 0},
}


def _merge(base, override):
    """Deep-merge override into a copy of base (new default keys survive upgrades)."""
    out = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


class Config:
    def __init__(self, path=CONFIG_PATH):
        self.path = Path(path)
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        self.data = self._load()

    CONFIG_VERSION = 6

    def _load(self):
        if self.path.exists():
            try:
                raw = json.loads(self.path.read_text("utf-8"))
                return self._migrate(raw, _merge(DEFAULTS, raw))
            except (OSError, ValueError):
                pass  # corrupt file -> fall back to defaults
        data = copy.deepcopy(DEFAULTS)
        data["config_version"] = self.CONFIG_VERSION
        return data

    def _migrate(self, raw, data):
        """Upgrade values saved by older versions (saved values otherwise win over new defaults)."""
        if raw.get("config_version", 1) < 2:
            # v2: paragraph answers in Live Meeting need more tokens; slightly faster trigger
            if data["max_tokens"].get("meeting", 0) < 280:
                data["max_tokens"]["meeting"] = 280
            data["meeting"]["silence_seconds"] = min(data["meeting"].get("silence_seconds", 0.7), 0.7)
        if raw.get("config_version", 1) < 3:
            # v3: conversational answers with a real-life example need more room;
            # the old single context box becomes the Topic tab
            if data["max_tokens"].get("meeting", 0) < 350:
                data["max_tokens"]["meeting"] = 350
            profile = data["meeting"].setdefault("profile", {})
            if not profile.get("topic") and data["meeting"].get("context"):
                profile["topic"] = data["meeting"]["context"]
        if raw.get("config_version", 1) < 4:
            # v4: local Whisper + Silero VAD -> shorter end-of-speech pause; IPv4 Ollama endpoint
            data["meeting"]["silence_seconds"] = min(data["meeting"].get("silence_seconds", 0.5), 0.5)
            ollama = data["providers"]["ollama"]
            ollama["endpoint"] = ollama.get("endpoint", "").replace("//localhost:", "//127.0.0.1:")
        if raw.get("config_version", 1) < 5:
            # v5: the old default qwen2.5:7b is too slow on a CPU -> Auto picks the fastest installed
            ollama = data["providers"]["ollama"]
            if ollama.get("model") in ("", "qwen2.5:7b"):
                ollama["model"] = "auto"
        if raw.get("config_version", 1) < 6:
            # v6: a CPU writes ~5-10 words/s, so keep live answers short (150 words ~ 200 tokens)
            # and send less transcript: the first word appears much sooner
            data["max_tokens"]["meeting"] = min(data["max_tokens"].get("meeting", 230), 230)
            data["meeting"]["context_chars"] = min(data["meeting"].get("context_chars", 600), 600)
        data["config_version"] = self.CONFIG_VERSION
        return data

    def save(self):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=2), "utf-8")
        os.replace(tmp, self.path)  # atomic write

    def get(self, key, default=None):
        return self.data.get(key, default)

    def set(self, key, value, save=True):
        self.data[key] = value
        if save:
            self.save()

    def provider_settings(self, name=None):
        """Settings for a provider; API key falls back to an environment variable."""
        name = name or self.data["provider"]
        settings = dict(self.data["providers"].get(name, {}))
        if not settings.get("api_key") and name in API_KEY_ENV:
            settings["api_key"] = os.environ.get(API_KEY_ENV[name], "")
        return settings

    # ---- learning stats -------------------------------------------------
    def record_question(self, topic=None):
        stats = self.data["stats"]
        stats["questions"] = stats.get("questions", 0) + 1
        if topic:
            topic = topic.strip().lower()
            if topic and topic not in stats["topics"]:
                stats["topics"] = (stats["topics"] + [topic])[-500:]
        self.save()

    def record_quiz(self, correct, total):
        stats = self.data["stats"]
        stats["quiz_correct"] = stats.get("quiz_correct", 0) + correct
        stats["quiz_total"] = stats.get("quiz_total", 0) + total
        self.save()

    def stats_text(self):
        s = self.data["stats"]
        text = f"Asked so far: {s.get('questions', 0)} questions · {len(s.get('topics', []))} topics"
        if s.get("quiz_total"):
            text += f" | Quiz: {s['quiz_correct']}/{s['quiz_total']}"
        return text
