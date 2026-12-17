"""Pick the real-life examples that match the question (SQLite FTS5, BM25 ranking).

Only the top 2 go into the prompt instead of every line: a shorter prompt answers faster,
and the example fits the question.
"""
import re
import sqlite3

_WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9\-]+")
_STOP = {"the", "and", "for", "with", "what", "how", "why", "does", "did", "you", "your", "are",
         "was", "can", "from", "that", "this", "about", "have", "has", "into", "will", "would",
         "could", "should", "when", "where", "which", "who", "tell", "explain", "work", "works"}


def _words(text):
    return [w.lower() for w in _WORD.findall(text or "") if w.lower() not in _STOP and len(w) > 1]


class ExampleIndex:
    def __init__(self, text):
        self.items = [line.strip(" -•\t") for line in (text or "").splitlines() if line.strip(" -•\t")]
        self._db = None
        if not self.items:
            return
        try:
            db = sqlite3.connect(":memory:", check_same_thread=False)
            db.execute("CREATE VIRTUAL TABLE ex USING fts5(body, tokenize='porter unicode61')")
            db.executemany("INSERT INTO ex(rowid, body) VALUES (?, ?)", list(enumerate(self.items)))
            self._db = db
        except sqlite3.Error:  # SQLite without FTS5: keyword overlap below
            self._db = None

    def search(self, question, k=2):
        if not self.items:
            return []
        if len(self.items) <= k:
            return list(self.items)
        words = sorted(set(_words(question)))
        if not words:
            return self.items[:k]
        if self._db is not None:
            query = " OR ".join('"' + w.replace('"', "") + '"' for w in words)
            try:
                rows = self._db.execute("SELECT rowid FROM ex WHERE ex MATCH ? ORDER BY bm25(ex) LIMIT ?",
                                        (query, k)).fetchall()
                if rows:
                    return [self.items[r[0]] for r in rows]
            except sqlite3.Error:
                pass
        scored = sorted(((len(set(_words(item)) & set(words)), -i, item) for i, item in enumerate(self.items)),
                        reverse=True)
        best = [item for score, _i, item in scored[:k] if score > 0]
        return best or self.items[:k]
