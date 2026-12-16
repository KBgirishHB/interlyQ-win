"""SQLite conversation memory: keeps the last N turns (user + assistant pairs)."""
import sqlite3
import threading
import time

from .config import DB_PATH


class Memory:
    def __init__(self, path=DB_PATH, max_turns=10):
        self.max_turns = max_turns
        self._lock = threading.Lock()
        self.conn = sqlite3.connect(str(path), check_same_thread=False)
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS turns ("
            " id INTEGER PRIMARY KEY AUTOINCREMENT,"
            " role TEXT NOT NULL, content TEXT NOT NULL, ts REAL NOT NULL)"
        )
        self.conn.commit()

    def add(self, role, content):
        with self._lock:
            self.conn.execute("INSERT INTO turns(role, content, ts) VALUES (?, ?, ?)",
                              (role, content, time.time()))
            # prune: keep only the last max_turns * 2 messages
            self.conn.execute(
                "DELETE FROM turns WHERE id NOT IN "
                "(SELECT id FROM turns ORDER BY id DESC LIMIT ?)", (self.max_turns * 2,))
            self.conn.commit()

    def recent(self, turns=None, max_chars_per_msg=600):
        """Last turns as chat messages. Long messages are clipped to save tokens."""
        limit = (turns or self.max_turns) * 2
        with self._lock:
            rows = self.conn.execute(
                "SELECT role, content FROM turns ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        msgs = []
        for role, content in reversed(rows):
            if len(content) > max_chars_per_msg:
                content = content[:max_chars_per_msg] + "…"
            msgs.append({"role": role, "content": content})
        return msgs

    def transcript(self, max_chars=3000):
        """Plain-text transcript of recent turns (source for flashcards / quizzes)."""
        lines = [f"{m['role'].upper()}: {m['content']}" for m in self.recent(max_chars_per_msg=1000)]
        return "\n".join(lines)[-max_chars:]

    def count(self):
        with self._lock:
            return self.conn.execute("SELECT COUNT(*) FROM turns").fetchone()[0]

    def clear(self):
        with self._lock:
            self.conn.execute("DELETE FROM turns")
            self.conn.commit()

    def close(self):
        with self._lock:
            self.conn.close()
