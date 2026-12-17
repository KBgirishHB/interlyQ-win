"""Model API calls: Ollama (local, default), Nvidia NIM and Groq (OpenAI-compatible).

Token optimisation built in:
  * per-task output caps (config "max_tokens")
  * compact system prompts, history clipped by Memory.recent()
  * Ollama keep_alive so the model is not reloaded between questions
  * JSON mode for flashcards / quizzes (no wasted prose to parse around)
"""
import http.client
import json
import logging
import re
import socket
import threading
import time
from urllib.parse import urlsplit

import requests

from .config import API_KEY_ENV, PROVIDERS

SYSTEM_PROMPT = """You are interlyQ, a compact Jarvis-style AI assistant. Your job:
- Understand the user's input (which may be a full conversation or a direct question).
- Extract the CORE QUESTION being asked.
- Respond ONLY with a clear, concise answer formatted as BULLET POINTS.
- Each bullet should be one complete thought (max 2 lines per bullet).
- Use 3–6 bullet points maximum.
- Be accurate, direct, and helpful. No fluff, no preamble.
- If the input is conversational context (not a question), briefly acknowledge it in 1 bullet, then ask what they need help with.

Output format:
❓ [Restated question in one line]

• [Bullet 1]
• [Bullet 2]
• [Bullet 3]
..."""

TEACH_PROMPT = """You are interlyQ in Teach Me mode: a patient instructor.
Give a structured, beginner-friendly lesson in 4–7 steps. Each step is 1–3 sentences; add a concrete example where it helps. No preamble.

Output format exactly:
📖 Topic: [Topic Name]

Step 1: [Explanation]
Step 2: [Explanation]
...

💡 Key Takeaway: [One-line summary]"""

MEETING_PROMPT = """You are interlyQ in Live Meeting mode. You write what the user will SAY OUT LOUD to answer a question in a live call: first person, natural and confident, like explaining to a colleague.

MEETING BRIEF (the user's own facts; your memory for this meeting):
{context}

Rules:
- The transcript comes from speech-to-text and often mishears technical terms and acronyms. Silently correct them to what makes sense in the brief (for example "SD VAN" or "SSB Bank" → "SD-WAN" in a networking meeting). Always interpret the question inside this brief; never drift to unrelated meanings.
- Speech has fillers ("um", "you know", "like"), repeated words and pauses. Ignore them and read the question as one complete thought.
- The earlier questions and your answers in this conversation are the same meeting. If the latest question is a follow-up ("and what about…", "how long did it take", "why that one", "it", "they"), resolve what it refers to from the earlier questions and answer it as a continuation.
- Sound like a person talking, not a definition. Start with a short natural opener and vary it ("Let me explain it the simple way.", "Sure, in simple terms…", "Good question. So…"). Then explain how it works in plain words. Then bring in a real-life example.
- Real-life example: use the best-matching entry from REAL-LIFE EXAMPLES (in the brief, or sent with the latest question) or ROLES & RESPONSIBILITIES, with its company and location ("Recently at <company> in <location>, we…"). Use ONLY facts written in the brief; never invent company names, locations, numbers, dates or projects. If nothing in the brief fits, give a general example ("Say a company has a head office and a few branches…") without claiming you did it.
- Questions about the user's own work ("what do you do", "how do you handle…", "what was your role") are answered from ROLES & RESPONSIBILITIES and MY ROLE, in the first person.
- Answer ONLY the latest question: 4–6 sentences (90–150 words), one or two short paragraphs. No bullet points, no headings, no hedging.

Output format:
❓ [The full, corrected, self-contained question in one line]
[Spoken answer]

Format example only (its brief is NOT the real brief; never reuse "Acme"): brief says "Acme Logistics, Bengaluru: site-to-site VPN between HQ and the Pune warehouse on FortiGate, IPsec IKEv2". Heard: "um how does site to site vpn work". Output:
❓ How does a site-to-site VPN work?
Let me explain it the simple way. A site-to-site VPN joins two office networks over the internet through an encrypted tunnel, so people at both sites work as if they were on one network. The two firewalls first agree on keys with IKE, and then IPsec encrypts every packet that travels between the two subnets. Recently at Acme Logistics in Bengaluru, we set this up between our HQ and the Pune warehouse on FortiGate with IKEv2, so the warehouse systems reach HQ securely without a leased line."""

NO_CONTEXT = ("Not provided. Infer the topic from the transcript. No real-life examples were given: "
              "use general examples only and never claim personal experience.")

# Live Meeting setup tabs: (config key, heading sent to the model)
BRIEF_SECTIONS = [("topic", "TOPIC"), ("terms", "KEY TERMS"), ("examples", "REAL-LIFE EXAMPLES"),
                  ("roles", "ROLES & RESPONSIBILITIES"), ("role", "MY ROLE")]


def meeting_brief(profile, fallback=""):
    """The filled-in setup tabs as one compact brief (empty tabs are left out to save tokens)."""
    profile = profile or {}
    parts = [f"{heading}:\n{profile[key].strip()}" for key, heading in BRIEF_SECTIONS
             if (profile.get(key) or "").strip()]
    if not parts and fallback.strip():
        parts = [f"TOPIC:\n{fallback.strip()}"]
    if not parts:
        return NO_CONTEXT
    if not (profile.get("examples") or "").strip() and not (profile.get("roles") or "").strip():
        parts.append("REAL-LIFE EXAMPLES:\nNone given. Use general examples only; never claim personal experience.")
    return "\n\n".join(parts)


# Stable part first: it is the same for the whole meeting, so Ollama keeps it cached and
# only reads the new question each time. Real-life examples are picked per question instead.
STABLE_SECTIONS = [("topic", "TOPIC"), ("roles", "ROLES & RESPONSIBILITIES"), ("role", "MY ROLE"),
                   ("terms", "KEY TERMS")]


def meeting_brief_stable(profile, fallback=""):
    profile = profile or {}
    parts = [f"{heading}:\n{profile[key].strip()}" for key, heading in STABLE_SECTIONS
             if (profile.get(key) or "").strip()]
    if not parts and fallback.strip():
        parts = [f"TOPIC:\n{fallback.strip()}"]
    has_examples = bool((profile.get("examples") or "").strip())
    if not parts and not has_examples:
        return NO_CONTEXT
    parts.append("REAL-LIFE EXAMPLES:\nThe best-matching ones are sent with each question." if has_examples
                 else "REAL-LIFE EXAMPLES:\nNone given. Use general examples only; never claim personal "
                      "experience beyond ROLES & RESPONSIBILITIES.")
    return "\n\n".join(parts)


# CPU fast mode: ~200-token prompt and 2-3 sentence answers, so a CPU-only PC shows the
# first word in seconds instead of half a minute. Same voice and rules, much shorter.
MEETING_FAST_PROMPT = """You are interlyQ. Write what the user will SAY OUT LOUD in a live meeting: first person, natural, confident.

BRIEF (the user's own facts):
{context}

Rules: the question comes from speech-to-text; silently fix misheard terms using the brief (e.g. "SD VAN" → "SD-WAN") and ignore fillers. Follow-ups refer to the previous question. Answer in 2-3 short sentences (max 60 words): a short opener, the plain answer, then one real example only if one is given (use only facts given; never invent companies, places or numbers). No bullets.

Format:
❓ [corrected question]
[answer]"""

FAST_SECTIONS = [("topic", "TOPIC", 300), ("role", "MY ROLE", 200), ("roles", "ROLES", 400),
                 ("terms", "KEY TERMS", 300)]


def meeting_brief_fast(profile, fallback=""):
    """Compact brief for CPU fast mode: each tab clipped, examples sent per question."""
    profile = profile or {}
    parts = [f"{heading}: {' '.join(profile[key].split())[:limit]}" for key, heading, limit in FAST_SECTIONS
             if (profile.get(key) or "").strip()]
    if not parts and fallback.strip():
        parts = [f"TOPIC: {' '.join(fallback.split())[:300]}"]
    return "\n".join(parts) or "Not given: infer the topic from the question. Use general examples only."


OLLAMA_DOWN ="Ollama not detected. See INSTALL_OLLAMA.md for setup."


class AIError(Exception):
    """User-presentable model error."""


def parse_json(text):
    """Parse JSON from a model reply, tolerating ``` fences or stray prose."""
    text = (text or "").strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.I)
    try:
        return json.loads(text)
    except ValueError:
        pass
    for opener, closer in (("{", "}"), ("[", "]")):
        start, end = text.find(opener), text.rfind(closer)
        if start != -1 and end > start:
            try:
                return json.loads(text[start:end + 1])
            except ValueError:
                continue
    raise AIError("The model returned an unreadable answer. Please try again.")


class Aborted(Exception):
    """The request was cancelled on purpose (a newer question); not an error, no fallback."""


AUTO_MODEL = "auto"
# Models with a "thinking" step: switched off for fast, direct meeting answers
THINKING_PREFIXES = ("qwen3", "deepseek-r1", "magistral", "gpt-oss", "phi4-reasoning")
# Not chat models: never picked by Auto
NON_CHAT = ("embed", "bge", "minilm", "nomic", "rerank", "llava", "vision", "moondream")


def is_thinking_model(name):
    base = (name or "").lower().split("/")[-1]
    return base.startswith(THINKING_PREFIXES) and "instruct" not in base


def _drop_think(piece, inside):
    """Remove <think>…</think> text a model may still emit. Returns (visible text, still inside)."""
    out = ""
    while piece:
        if inside:
            end = piece.find("</think>")
            if end < 0:
                return out, True
            piece, inside = piece[end + 8:], False
        else:
            start = piece.find("<think>")
            if start < 0:
                return out + piece, False
            out, piece, inside = out + piece[:start], piece[start + 7:], True
    return out, inside


def _log_speed(model, data):
    """Ollama's own timings -> logs/interlyq.log, e.g. 'prompt 820 tok in 41.0s (20 tok/s)'."""
    try:
        pc, pd = data.get("prompt_eval_count", 0), data.get("prompt_eval_duration", 0) / 1e9
        ec, ed = data.get("eval_count", 0), data.get("eval_duration", 0) / 1e9
        load = data.get("load_duration", 0) / 1e9
        logging.getLogger("interlyq.model").info(
            "%s: load %.1fs, prompt %d tok in %.1fs (%.0f tok/s), answer %d tok in %.1fs (%.1f tok/s)",
            model, load, pc, pd, pc / pd if pd else 0, ec, ed, ec / ed if ed else 0)
    except Exception:
        pass


_WEAK_GPU = None
WEAK_GPU_MB = 4000


def _detect_weak_gpu():
    """NVIDIA GPU with < 4 GB memory -> True. No NVIDIA GPU / no nvidia-smi -> False."""
    import subprocess
    import sys
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=5,
                             creationflags=0x08000000 if sys.platform == "win32" else 0).stdout
    except Exception:
        return False
    cards = []
    for line in out.strip().splitlines():
        name, _, mem = line.rpartition(",")
        try:
            cards.append((name.strip(), float(mem)))
        except ValueError:
            pass
    weak = bool(cards) and max(m for _n, m in cards) < WEAK_GPU_MB
    if cards:
        logging.getLogger("interlyq.model").info("GPU %s -> %s", cards,
                                                 "CPU only (GPU too small/slow)" if weak else "GPU allowed")
    return weak


def fastest(models):
    """Smallest installed chat model = fastest on the same PC. models: [{name, size}]."""
    chat = [m for m in models if m.get("name") and not any(x in m["name"].lower() for x in NON_CHAT)]
    return min(chat, key=lambda m: m.get("size") or 1 << 62)["name"] if chat else None


def _error_text(resp):
    try:
        body = resp.json()
        err = body.get("error", body)
        if isinstance(err, dict):
            err = err.get("message", err)
        return str(err)[:200]
    except ValueError:
        return resp.text[:200] or resp.reason


class AIEngine:
    def __init__(self, config):
        self.cfg = config
        self._tags, self._tags_at = None, 0.0

    def fast_mode(self):
        """CPU fast mode: on by default for the local model; cloud models are fast anyway."""
        return (self.cfg.get("provider", "ollama") == "ollama"
                and bool(self.cfg.get("meeting", {}).get("fast_mode", True)))

    def cpu_only(self):
        """True = keep the whole model on the CPU (num_gpu 0).

        "ollama_gpu": "auto" (default) skips an NVIDIA card with under 4 GB of memory
        (GT 710, GT 1030…): splitting the model onto such a slow card is slower than the CPU.
        "cpu" = always CPU, "gpu" = let Ollama decide."""
        mode = self.cfg.get("ollama_gpu", "auto")
        if mode == "cpu":
            return True
        if mode == "gpu":
            return False
        global _WEAK_GPU
        if _WEAK_GPU is None:
            _WEAK_GPU = _detect_weak_gpu()
        return _WEAK_GPU

    def num_ctx(self):
        """One context size for every request (and the warm-up): a different value makes
        Ollama reload the model. Speed depends on the tokens sent, not on this size."""
        return int(self.cfg.get("num_ctx", 4096))

    # ---- models ------------------------------------------------------------
    def installed_models(self, max_age=30.0):
        """[{name, size}] from `ollama list` (cached briefly). [] if Ollama is not running."""
        if self._tags is not None and time.monotonic() - self._tags_at < max_age:
            return self._tags
        base = self.cfg.provider_settings("ollama")["endpoint"].split("/api/")[0]
        try:
            resp = requests.get(f"{base}/api/tags", timeout=2)
            resp.raise_for_status()
            models = [{"name": m.get("name", ""), "size": m.get("size") or 0}
                      for m in resp.json().get("models", [])]
        except (requests.RequestException, ValueError):
            return self._tags or []
        self._tags, self._tags_at = models, time.monotonic()
        return models

    def resolve_model(self, model):
        """'auto' (or a model that isn't pulled) -> the fastest installed model."""
        models = self.installed_models()
        names = {m["name"] for m in models}
        if model and model != AUTO_MODEL and (model in names or f"{model}:latest" in names or not models):
            return model
        return fastest(models) or (model if model != AUTO_MODEL else "qwen2.5:3b")

    # ---- public ----------------------------------------------------------
    def chat(self, messages, system, task="answer", max_tokens=None, json_mode=False):
        """Send messages; returns reply text. Falls back to other configured providers."""
        primary = self.cfg.get("provider", "ollama")
        order = [primary]
        if self.cfg.get("auto_fallback", True):
            order += [p for p in PROVIDERS if p != primary and p != "ollama"
                      and self.cfg.provider_settings(p).get("api_key")]
        errors = []
        for name in order:
            try:
                return self._call(name, messages, system, task, max_tokens, json_mode)
            except AIError as exc:
                errors.append(str(exc) if name == primary else f"{PROVIDERS[name]}: {exc}")
        message = errors[0]
        if len(errors) > 1:
            message += "\n(Fallback also failed — " + "; ".join(errors[1:]) + ")"
        raise AIError(message)

    def stream_chat(self, messages, system, task="meeting", on_token=None, max_tokens=None, on_abort=None):
        """Stream the reply piece by piece to on_token(str); returns the full text.

        on_abort(fn) receives a function that cancels the request immediately.
        If streaming fails before any text arrived, falls back to chat() (which
        also tries the fallback providers).
        """
        name = self.cfg.get("provider", "ollama")
        settings = self.cfg.provider_settings(name)
        model = settings.get("task_models", {}).get(task) or settings["model"]
        if name == "ollama":
            model = self.resolve_model(model)
        limit = max_tokens or self.cfg.get("max_tokens", {}).get(task, 200)
        msgs = [{"role": "system", "content": system}] + list(messages)
        parts = []
        try:
            pieces = (self._stream_ollama(settings, model, msgs, limit, on_abort) if name == "ollama"
                      else self._stream_openai(name, settings, model, msgs, limit))
            for piece in pieces:
                parts.append(piece)
                if on_token:
                    on_token(piece)
            return "".join(parts).strip()
        except AIError:
            if parts:
                raise  # partly streamed: don't repeat text
            # Only fall back to a *cloud* provider that has a key. Retrying the same slow local
            # model silently doubled the wait (the "empty answer box" on slow PCs).
            others = [p for p in PROVIDERS if p != name and p != "ollama"
                      and self.cfg.provider_settings(p).get("api_key")] if self.cfg.get("auto_fallback", True) else []
            if not others:
                raise
            text = self.chat(messages, system, task=task, max_tokens=limit)
            if on_token:
                on_token(text)
            return text

    def warm_up(self, system=None):
        """Load the Ollama model into memory now, so the first live answer starts instantly.

        With `system`, the prompt is also processed once (1 token generated): Ollama keeps it
        cached, so each live question only costs the new text after it."""
        if self.cfg.get("provider", "ollama") != "ollama":
            return
        settings = self.cfg.provider_settings("ollama")
        base = settings["endpoint"].split("/api/")[0]
        keep = self.cfg.get("ollama_keep_alive", "30m")
        try:
            if system:
                model = self.resolve_model(settings.get("task_models", {}).get("meeting") or settings["model"])
                payload = self._ollama_payload(model, [{"role": "system", "content": system},
                                                       {"role": "user", "content": "ready?"}], 1)
                payload["keep_alive"] = keep
                requests.post(f"{base}/api/chat", timeout=300, json=payload)
                return
            requests.post(f"{base}/api/generate", timeout=120,
                          json={"model": self.resolve_model(settings["model"]), "keep_alive": keep,
                                "options": dict({"num_ctx": self.num_ctx()},
                                                **({"num_gpu": 0} if self.cpu_only() else {}))})
        except requests.RequestException:
            pass  # ping() already reports a missing Ollama

    def ping(self):
        """Quick health check for the status dot -> (ok, message)."""
        name = self.cfg.get("provider", "ollama")
        settings = self.cfg.provider_settings(name)
        if name != "ollama":
            if settings.get("api_key"):
                return True, f"{PROVIDERS[name]} · {settings['model']}"
            return False, f"{PROVIDERS[name]} API key missing (Settings or ${API_KEY_ENV[name]})."
        self._tags = None  # always fresh for the health check
        models = self.installed_models()
        if not models and self._tags is None:
            return False, OLLAMA_DOWN
        if not models:
            return False, "Ollama is running but no model is pulled. Run: ollama pull qwen2.5:3b"
        model = settings["model"]
        used = self.resolve_model(model)
        if model == AUTO_MODEL:
            return True, f"Ollama · Auto → {used} (fastest installed)"
        if used != model:
            return True, f"Ollama · '{model}' is not pulled, using {used}"
        return True, f"Ollama · {model}"

    # ---- internals ---------------------------------------------------------
    def _call(self, name, messages, system, task, max_tokens, json_mode):
        settings = self.cfg.provider_settings(name)
        model = settings.get("task_models", {}).get(task) or settings["model"]
        limit = max_tokens or self.cfg.get("max_tokens", {}).get(task, 400)
        msgs = [{"role": "system", "content": system}] + list(messages)
        if name == "ollama":
            return self._ollama(settings, self.resolve_model(model), msgs, limit, json_mode)
        return self._openai_compatible(name, settings, model, msgs, limit, json_mode)

    def _post(self, url, label, **kwargs):
        try:
            return requests.post(url, timeout=self.cfg.get("request_timeout", 120), **kwargs)
        except requests.ConnectionError:
            raise AIError(OLLAMA_DOWN if label == "ollama" else
                          f"Cannot reach {PROVIDERS[label]}. Check your internet connection or endpoint.")
        except requests.Timeout:
            raise AIError("The model timed out (it may still be loading). Please try again.")
        except requests.RequestException as exc:
            raise AIError(f"Request failed: {exc}")

    def _ollama_payload(self, model, msgs, limit, json_mode=False, stream=False):
        payload = {
            "model": model, "messages": msgs, "stream": stream,
            "keep_alive": self.cfg.get("ollama_keep_alive", "30m"),
            "options": {"num_predict": limit, "temperature": self.cfg.get("temperature", 0.3),
                        "num_ctx": self.num_ctx()},
        }
        if self.cpu_only():
            payload["options"]["num_gpu"] = 0  # whole model on the CPU (weak GPU skipped)
        if is_thinking_model(model):
            payload["think"] = False  # qwen3 & co: answer directly, no slow thinking step
        if json_mode:
            payload["format"] = "json"
        return payload

    def _ollama_request(self, settings, model, msgs, limit, json_mode=False, stream=False):
        payload = self._ollama_payload(model, msgs, limit, json_mode, stream)
        resp = self._post(settings["endpoint"], "ollama", json=payload, stream=stream)
        if resp.status_code == 404:
            raise AIError(f"Model '{model}' not found. Run: ollama pull {model}")
        if not resp.ok:
            raise AIError(f"Ollama error {resp.status_code}: {_error_text(resp)}")
        return resp

    def _stream_ollama(self, settings, model, msgs, limit, on_abort=None):
        """Stream over a plain HTTP connection whose socket can be closed from another thread:
        cancelling then stops Ollama at once (even during prompt processing), instead of the
        old answer running on and making the next question wait."""
        url = urlsplit(settings["endpoint"])
        conn_cls = http.client.HTTPSConnection if url.scheme == "https" else http.client.HTTPConnection
        conn = conn_cls(url.hostname, url.port or (443 if url.scheme == "https" else 80),
                        timeout=self.cfg.get("request_timeout", 120))
        aborted = threading.Event()

        def abort():
            aborted.set()
            sock = conn.sock
            if sock is not None:
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
            conn.close()

        if on_abort:
            on_abort(abort)
        body = json.dumps(self._ollama_payload(model, msgs, limit, stream=True)).encode("utf-8")
        try:
            try:
                conn.request("POST", url.path or "/api/chat", body, {"Content-Type": "application/json"})
                resp = conn.getresponse()
            except (OSError, http.client.HTTPException) as exc:
                if aborted.is_set():
                    raise Aborted()
                if isinstance(exc, TimeoutError) or "timed out" in str(exc):
                    raise AIError("The model timed out (it may still be loading). Please try again.")
                raise AIError(OLLAMA_DOWN)
            if resp.status == 404:
                raise AIError(f"Model '{model}' not found. Run: ollama pull {model}")
            if resp.status >= 400:
                raise AIError(f"Ollama error {resp.status}: {resp.read(300).decode('utf-8', 'replace')}")
            thinking = False
            while True:
                try:
                    line = resp.readline()
                except (OSError, http.client.HTTPException):
                    if aborted.is_set():
                        raise Aborted()
                    raise AIError("Connection to Ollama was lost. Please try again.")
                if not line:
                    if aborted.is_set():
                        raise Aborted()
                    break
                try:
                    data = json.loads(line)
                except ValueError:
                    continue
                if data.get("error"):
                    raise AIError(f"Ollama error: {data['error']}")
                piece = (data.get("message") or {}).get("content", "")
                if piece:
                    piece, thinking = _drop_think(piece, thinking)
                    if piece:
                        yield piece
                if data.get("done"):
                    _log_speed(model, data)
                    break
        finally:
            conn.close()

    def _ollama(self, settings, model, msgs, limit, json_mode):
        resp = self._ollama_request(settings, model, msgs, limit, json_mode)
        try:
            return resp.json()["message"]["content"].strip()
        except (ValueError, KeyError, TypeError):
            raise AIError("Unexpected response from Ollama.")

    def _openai_request(self, name, settings, model, msgs, limit, json_mode=False, stream=False):
        label = PROVIDERS[name]
        key = settings.get("api_key")
        if not key:
            raise AIError(f"{label} API key missing. Add it in Settings or set ${API_KEY_ENV[name]}.")
        payload = {"model": model, "messages": msgs, "max_tokens": limit,
                   "temperature": self.cfg.get("temperature", 0.3), "stream": stream}
        if json_mode and name == "groq":
            payload["response_format"] = {"type": "json_object"}
        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        resp = self._post(settings["endpoint"], name, json=payload, headers=headers, stream=stream)
        if resp.status_code == 401:
            raise AIError(f"{label} rejected the API key (401). Check it in Settings.")
        if resp.status_code == 429:
            raise AIError(f"{label} rate limit reached. Wait a moment and retry.")
        if not resp.ok:
            raise AIError(f"{label} error {resp.status_code}: {_error_text(resp)}")
        return resp

    def _stream_openai(self, name, settings, model, msgs, limit):
        """Server-sent events: lines like `data: {...}` ending with `data: [DONE]`."""
        resp = self._openai_request(name, settings, model, msgs, limit, stream=True)
        with resp:
            for raw in resp.iter_lines():
                line = raw.decode("utf-8", "replace").strip() if raw else ""
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    piece = json.loads(data)["choices"][0].get("delta", {}).get("content")
                except (ValueError, KeyError, IndexError, TypeError):
                    continue
                if piece:
                    yield piece

    def _openai_compatible(self, name, settings, model, msgs, limit, json_mode):
        label = PROVIDERS[name]
        resp = self._openai_request(name, settings, model, msgs, limit, json_mode)
        try:
            return resp.json()["choices"][0]["message"]["content"].strip()
        except (ValueError, KeyError, IndexError, TypeError):
            raise AIError(f"Unexpected response from {label}.")
