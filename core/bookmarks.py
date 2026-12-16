"""Bookmarks (⭐ answers) stored in data/bookmarks.json, exportable to Markdown."""
import json
import time
from datetime import datetime
from pathlib import Path

from .config import BOOKMARKS_PATH


class BookmarkManager:
    def __init__(self, path=BOOKMARKS_PATH):
        self.path = Path(path)
        self.items = self._load()

    def _load(self):
        try:
            data = json.loads(self.path.read_text("utf-8"))
            return data if isinstance(data, list) else []
        except (OSError, ValueError):
            return []

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.items, indent=2, ensure_ascii=False), "utf-8")

    def all(self):
        return list(self.items)

    def add(self, question, answer):
        item = {"id": int(time.time() * 1000), "question": question, "answer": answer,
                "created": datetime.now().isoformat(timespec="seconds")}
        self.items.insert(0, item)
        self._save()
        return item["id"]

    def remove(self, bookmark_id):
        self.items = [b for b in self.items if b["id"] != bookmark_id]
        self._save()

    def export_markdown(self, path):
        lines = ["# interlyQ Notes", "", f"_Exported {datetime.now():%Y-%m-%d %H:%M}_", ""]
        for i, b in enumerate(reversed(self.items), 1):
            lines += [f"## {i}. {b['question'].strip()[:120]}", "", f"_{b.get('created', '')}_", "",
                      b["answer"].strip(), "", "---", ""]
        if not self.items:
            lines.append("No bookmarks yet — click ☆ on an answer to save it.")
        Path(path).write_text("\n".join(lines), "utf-8")
        return len(self.items)
