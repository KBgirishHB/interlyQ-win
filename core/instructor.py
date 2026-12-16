"""Instructor features: flashcards, quizzes and local answer grading."""
import difflib
import json
import random
import re
import time
from datetime import datetime

from .ai_engine import AIError, parse_json
from .config import FLASHCARDS_PATH

FLASHCARD_PROMPT = (
    'You create study flashcards. Reply with JSON only, shaped like '
    '{"topic": "short topic name", "cards": [{"q": "question", "a": "answer"}]}. '
    "Questions are short and specific; answers are 1–2 factual sentences."
)

QUIZ_PROMPT = (
    "You write short quizzes. Reply with JSON only, shaped like "
    '{"topic": "short topic name", "questions": ['
    '{"type": "mcq", "question": "...", "options": ["A", "B", "C", "D"], "answer": 0, "explanation": "..."}, '
    '{"type": "short", "question": "...", "answer": "1-4 words", "explanation": "..."}]}. '
    '"answer" for mcq is the 0-based index of the correct option. Mostly mcq; at most one short question. '
    "Explanations are one sentence."
)

MAX_SOURCE_CHARS = 3000   # token cap for the material we send


def _norm(text):
    return re.sub(r"[^a-z0-9 ]+", " ", str(text).lower()).split()


class Instructor:
    def __init__(self, engine, flashcards_path=FLASHCARDS_PATH):
        self.engine = engine
        self.path = flashcards_path

    @staticmethod
    def _material(source, is_topic):
        source = source.strip()[:MAX_SOURCE_CHARS]
        return f"the topic: {source}" if is_topic else f"this conversation:\n\"\"\"\n{source}\n\"\"\""

    # ---- flashcards --------------------------------------------------------
    def generate_flashcards(self, source, n=5, is_topic=False):
        raw = self.engine.chat(
            [{"role": "user", "content": f"Make {n} flashcards about {self._material(source, is_topic)}"}],
            FLASHCARD_PROMPT, task="flashcards", json_mode=True)
        data = parse_json(raw)
        items = data.get("cards", []) if isinstance(data, dict) else data
        cards = []
        for item in items or []:
            if isinstance(item, dict):
                q = item.get("q") or item.get("question") or item.get("front")
                a = item.get("a") or item.get("answer") or item.get("back")
                if q and a:
                    cards.append({"q": str(q).strip(), "a": str(a).strip()})
        if not cards:
            raise AIError("Could not build flashcards from the model reply. Try again.")
        topic = (data.get("topic") if isinstance(data, dict) else None) or (source[:40] if is_topic else "Conversation")
        deck = {"id": int(time.time() * 1000), "topic": str(topic).strip(),
                "created": datetime.now().isoformat(timespec="seconds"), "cards": cards[:n * 2]}
        self.save_deck(deck)
        return deck

    def load_decks(self):
        try:
            return json.loads(self.path.read_text("utf-8"))
        except (OSError, ValueError):
            return []

    def save_deck(self, deck, keep=50):
        decks = [d for d in self.load_decks() if d.get("id") != deck["id"]]
        decks.insert(0, deck)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(decks[:keep], indent=2, ensure_ascii=False), "utf-8")

    # ---- quiz --------------------------------------------------------------
    def generate_quiz(self, source, n=4, is_topic=False):
        raw = self.engine.chat(
            [{"role": "user", "content": f"Write {n} quiz questions about {self._material(source, is_topic)}"}],
            QUIZ_PROMPT, task="quiz", json_mode=True)
        data = parse_json(raw)
        items = data.get("questions", []) if isinstance(data, dict) else data
        questions = [q for q in (self._normalize_question(i) for i in items or []) if q]
        if not questions:
            raise AIError("Could not build a quiz from the model reply. Try again.")
        topic = (data.get("topic") if isinstance(data, dict) else None) or "Quiz"
        return {"topic": str(topic), "questions": questions[:5]}

    @staticmethod
    def _normalize_question(item):
        if not isinstance(item, dict) or not item.get("question"):
            return None
        q = {"question": str(item["question"]).strip(),
             "explanation": str(item.get("explanation", "")).strip()}
        options = item.get("options") or item.get("choices")
        if isinstance(options, list) and len(options) >= 2:
            options = [re.sub(r"^[A-Da-d][).:]\s+", "", str(o)).strip() for o in options][:6]
            answer = item.get("answer", 0)
            if isinstance(answer, str):
                letter = answer.strip().upper()
                if len(letter) == 1 and "A" <= letter <= "F":
                    answer = ord(letter) - 65
                elif answer.strip().isdigit():
                    answer = int(answer.strip())
                else:  # answer given as option text
                    match = difflib.get_close_matches(answer, options, n=1, cutoff=0.5)
                    answer = options.index(match[0]) if match else 0
            if not isinstance(answer, int) or not 0 <= answer < len(options):
                answer = 0
            # shuffle so the model's habit of putting answers first doesn't leak
            order = list(range(len(options)))
            random.shuffle(order)
            q.update(type="mcq", options=[options[i] for i in order], answer=order.index(answer))
            return q
        if item.get("answer"):
            q.update(type="short", answer=str(item["answer"]).strip())
            return q
        return None

    @staticmethod
    def grade_short(expected, given):
        """Local fuzzy grading for short answers — no extra model call (saves tokens)."""
        exp, got = _norm(expected), _norm(given)
        if not got:
            return False
        exp_s, got_s = " ".join(exp), " ".join(got)
        if exp_s == got_s or (exp_s and exp_s in got_s):
            return True
        if difflib.SequenceMatcher(None, exp_s, got_s).ratio() >= 0.8:
            return True
        key = {w for w in exp if len(w) > 2} or set(exp)
        return bool(key) and len(key & set(got)) / len(key) >= 0.6
