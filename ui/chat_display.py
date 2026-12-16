"""Scrollable Q&A area with typewriter answers, bookmark stars and a bookmarks page."""
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QPushButton,
                               QScrollArea, QToolButton, QVBoxLayout, QWidget)

TYPEWRITER_MS = 100  # delay between revealed lines


def _body_label(text=""):
    label = QLabel(text)
    label.setWordWrap(True)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return label


class MessageCard(QFrame):
    """One user message or assistant answer."""
    bookmark_toggled = Signal(object)  # emits self

    def __init__(self, role, text, question="", animate=False, parent=None):
        super().__init__(parent)
        self.role, self.text, self.question = role, text, question
        self.bookmark_id = None
        self.setObjectName("UserBubble" if role == "user" else "AnswerCard")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 7, 10, 7)
        lay.setSpacing(2)
        self.body = _body_label()
        lay.addWidget(self.body)

        if role == "assistant":
            row = QHBoxLayout()
            row.addStretch(1)
            self.copy_btn = self._tool("📋", "Copy answer", self._copy)
            self.star_btn = self._tool("☆", "Bookmark this answer", lambda: self.bookmark_toggled.emit(self))
            row.addWidget(self.copy_btn)
            row.addWidget(self.star_btn)
            lay.addLayout(row)

        self._lines = text.split("\n")
        self._shown = 0
        if animate and len(self._lines) > 1:
            self._timer = QTimer(self, interval=TYPEWRITER_MS, timeout=self._reveal_next)
            self._reveal_next()
            self._timer.start()
        else:
            self.body.setText(text)

    def _tool(self, icon, tip, slot):
        btn = QToolButton(self, text=icon, toolTip=tip)
        btn.setObjectName("CardBtn")
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(slot)
        return btn

    def _reveal_next(self):
        # skip blank lines instantly so each tick shows a real bullet
        while self._shown < len(self._lines):
            self._shown += 1
            if self._lines[self._shown - 1].strip():
                break
        self.body.setText("\n".join(self._lines[:self._shown]))
        if self._shown >= len(self._lines) and hasattr(self, "_timer"):
            self._timer.stop()

    def _copy(self):
        QApplication.clipboard().setText(self.text)
        self.copy_btn.setText("✓")
        QTimer.singleShot(1200, lambda: self.copy_btn.setText("📋"))

    def append_text(self, piece):
        """Live streaming: add text as the model produces it."""
        self.text += piece
        self.body.setText(self.text)

    def set_bookmarked(self, bookmark_id):
        self.bookmark_id = bookmark_id
        self.star_btn.setText("⭐" if bookmark_id else "☆")
        self.star_btn.setToolTip("Remove bookmark" if bookmark_id else "Bookmark this answer")


class ChatDisplay(QScrollArea):
    bookmark_toggled = Signal(object)  # MessageCard

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.viewport().setAutoFillBackground(False)
        container = QWidget()
        container.setObjectName("ChatContainer")
        self.vbox = QVBoxLayout(container)
        self.vbox.setContentsMargins(2, 6, 6, 6)
        self.vbox.setSpacing(8)
        self.vbox.addStretch(1)
        self.setWidget(container)

        self.thinking = QLabel()
        self.thinking.setObjectName("Thinking")
        self.thinking.hide()
        self._think_base, self._dots = "", 0
        self._think_timer = QTimer(self, interval=350, timeout=self._tick)
        # keep scrolled to the bottom as content grows (typewriter)
        self.verticalScrollBar().rangeChanged.connect(
            lambda _min, mx: self.verticalScrollBar().setValue(mx))

    def _insert(self, widget):
        self.vbox.insertWidget(self.vbox.count() - 1, widget)
        return widget

    def add_user(self, text):
        return self._insert(MessageCard("user", text))

    def add_assistant(self, text, question="", animate=True):
        card = MessageCard("assistant", text, question=question, animate=animate)
        card.bookmark_toggled.connect(self.bookmark_toggled)
        return self._insert(card)

    def add_stream(self, question):
        """Empty answer card that fills in live via MessageCard.append_text()."""
        return self.add_assistant("", question, animate=False)

    def add_system(self, text, error=False):
        label = _body_label(text)
        label.setObjectName("ErrorNote" if error else "SystemNote")
        return self._insert(label)

    # ---- "interlyQ is thinking..." / "Listening..." indicator ---------------
    def show_thinking(self, text="interlyQ is thinking"):
        self._think_base, self._dots = text, 0
        if self.vbox.indexOf(self.thinking) != -1:
            self.vbox.removeWidget(self.thinking)
        self._insert(self.thinking)
        self.thinking.show()
        self._tick()
        self._think_timer.start()

    def hide_thinking(self):
        self._think_timer.stop()
        self.thinking.hide()

    def _tick(self):
        self._dots = (self._dots % 3) + 1
        self.thinking.setText(self._think_base + "." * self._dots)

    def clear(self):
        self.hide_thinking()
        for i in reversed(range(self.vbox.count())):
            widget = self.vbox.itemAt(i).widget()
            if widget is not None and widget is not self.thinking:
                widget.deleteLater()


class BookmarksView(QWidget):
    """Lists saved bookmarks; each can be copied or removed."""
    back = Signal()
    remove_requested = Signal(int)
    export_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Page")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 4, 0, 0)
        head = QHBoxLayout()
        back = QPushButton("← Back")
        back.clicked.connect(self.back)
        self.title = QLabel("⭐ Bookmarks")
        self.title.setObjectName("Title")
        export = QPushButton("Export .md")
        export.clicked.connect(self.export_requested)
        head.addWidget(back)
        head.addWidget(self.title, 1, Qt.AlignmentFlag.AlignCenter)
        head.addWidget(export)
        lay.addLayout(head)
        self.list = ChatDisplay()
        # in this view the card's star button means "remove"
        self.list.bookmark_toggled.connect(lambda card: self.remove_requested.emit(card.bookmark_id))
        lay.addWidget(self.list, 1)

    def refresh(self, bookmarks):
        self.list.clear()
        self.title.setText(f"⭐ Bookmarks ({len(bookmarks)})")
        if not bookmarks:
            self.list.add_system("No bookmarks yet — click ☆ under any answer to save it.")
        for b in bookmarks:
            self.list.add_user(b["question"])
            card = self.list.add_assistant(b["answer"], b["question"], animate=False)
            card.bookmark_id = b["id"]
            card.star_btn.setText("🗑")
            card.star_btn.setToolTip("Remove bookmark")
