"""Model API calls: Ollama (local, default), Nvidia NIM and Groq (OpenAI-compatible).

Token optimisation built in:
  * per-task output caps (config "max_tokens")
  * compact system prompts, history clipped by Memory.recent()
  * Ollama keep_alive so the model is not reloaded between questions
  * JSON mode for flashcards / quizzes (no wasted prose to parse around)
"""
import json
import re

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

    def stream_chat(self, messages, system, task="meeting", on_token=None, max_tokens=None):
        """Stream the reply piece by piece to on_token(str); returns the full text.

        If streaming fails before any text arrived, falls back to chat() (which
        also tries the fallback providers).
        """
        name = self.cfg.get("provider", "ollama")
        settings = self.cfg.provider_settings(name)
        model = settings.get("task_models", {}).get(task) or settings["model"]
        limit = max_tokens or self.cfg.get("max_tokens", {}).get(task, 200)
        msgs = [{"role": "system", "content": system}] + list(messages)
        parts = []
        try:
            pieces = (self._stream_ollama(settings, model, msgs, limit) if name == "ollama"
                      else self._stream_openai(name, settings, model, msgs, limit))
            for piece in pieces:
                parts.append(piece)
                if on_token:
                    on_token(piece)
            return "".join(parts).strip()
        except AIError:
            if parts:
                raise  # partly streamed: don't repeat text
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
                requests.post(f"{base}/api/chat", timeout=300, json={
                    "model": settings.get("task_models", {}).get("meeting") or settings["model"],
                    "stream": False, "keep_alive": keep,
                    "messages": [{"role": "system", "content": system}, {"role": "user", "content": "ready?"}],
                    "options": {"num_predict": 1, "num_ctx": self.cfg.get("num_ctx", 4096),
                                "temperature": self.cfg.get("temperature", 0.3)}})
                return
            requests.post(f"{base}/api/generate", timeout=120,
                          json={"model": settings["model"], "keep_alive": keep})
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
        base = settings["endpoint"].split("/api/")[0]
        try:
            resp = requests.get(f"{base}/api/tags", timeout=2)
            resp.raise_for_status()
        except requests.RequestException:
            return False, OLLAMA_DOWN
        installed = {m.get("name", "") for m in resp.json().get("models", [])}
        model = settings["model"]
        if model not in installed and f"{model}:latest" not in installed:
            return False, f"Ollama is running but '{model}' is not pulled. Run: ollama pull {model}"
        return True, f"Ollama · {model}"

    # ---- internals ---------------------------------------------------------
    def _call(self, name, messages, system, task, max_tokens, json_mode):
        settings = self.cfg.provider_settings(name)
        model = settings.get("task_models", {}).get(task) or settings["model"]
        limit = max_tokens or self.cfg.get("max_tokens", {}).get(task, 400)
        msgs = [{"role": "system", "content": system}] + list(messages)
        if name == "ollama":
            return self._ollama(settings, model, msgs, limit, json_mode)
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

    def _ollama_request(self, settings, model, msgs, limit, json_mode=False, stream=False):
        payload = {
            "model": model, "messages": msgs, "stream": stream,
            "keep_alive": self.cfg.get("ollama_keep_alive", "30m"),
            "options": {"num_predict": limit, "temperature": self.cfg.get("temperature", 0.3),
                        "num_ctx": self.cfg.get("num_ctx", 4096)},
        }
        if json_mode:
            payload["format"] = "json"
        resp = self._post(settings["endpoint"], "ollama", json=payload, stream=stream)
        if resp.status_code == 404:
            raise AIError(f"Model '{model}' not found. Run: ollama pull {model}")
        if not resp.ok:
            raise AIError(f"Ollama error {resp.status_code}: {_error_text(resp)}")
        return resp

    def _stream_ollama(self, settings, model, msgs, limit):
        resp = self._ollama_request(settings, model, msgs, limit, stream=True)
        with resp:
            for line in resp.iter_lines():
                if not line:
                    continue
                try:
                    data = json.loads(line)
                except ValueError:
                    continue
                if data.get("error"):
                    raise AIError(f"Ollama error: {data['error']}")
                piece = (data.get("message") or {}).get("content", "")
                if piece:
                    yield piece
                if data.get("done"):
                    break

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
