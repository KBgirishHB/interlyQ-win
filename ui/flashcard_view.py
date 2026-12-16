"""Flip-card viewer for generated flashcard decks (click the card to flip)."""
import random

from PySide6.QtCore import QPropertyAnimation, Qt, Signal
from PySide6.QtWidgets import (QComboBox, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QPushButton,
                               QSizePolicy, QVBoxLayout, QWidget)


class ClickableLabel(QLabel):
    clicked = Signal()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        event.accept()


class FlashcardView(QWidget):
    back = Signal()

    def __init__(self, instructor, parent=None):
        super().__init__(parent)
        self.instructor = instructor
        self.deck, self.index, self.showing_answer = None, 0, False
        self.setObjectName("Page")

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 4, 0, 0)
        head = QHBoxLayout()
        back = QPushButton("← Back")
        back.clicked.connect(self.back)
        self.decks = QComboBox()
        self.decks.setToolTip("Saved decks")
        self.decks.activated.connect(self._load_selected_deck)
        head.addWidget(back)
        head.addWidget(self.decks, 1)
        lay.addLayout(head)

        self.side = QLabel("QUESTION")
        self.side.setObjectName("SectionLabel")
        self.side.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.side)

        self.card = ClickableLabel()
        self.card.setObjectName("Flashcard")
        self.card.setWordWrap(True)
        self.card.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.card.setCursor(Qt.CursorShape.PointingHandCursor)
        self.card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.card.setToolTip("Click to flip")
        self.card.clicked.connect(self.flip)
        self._fx = QGraphicsOpacityEffect(self.card)
        self.card.setGraphicsEffect(self._fx)
        self._fade = QPropertyAnimation(self._fx, b"opacity", self)
        self._fade.setDuration(220)
        lay.addWidget(self.card, 1)

        nav = QHBoxLayout()
        self.prev_btn = QPushButton("◀")
        self.next_btn = QPushButton("▶")
        shuffle = QPushButton("🔀")
        shuffle.setToolTip("Shuffle")
        self.counter = QLabel()
        self.counter.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.prev_btn.clicked.connect(lambda: self._go(-1))
        self.next_btn.clicked.connect(lambda: self._go(1))
        shuffle.clicked.connect(self._shuffle)
        nav.addWidget(self.prev_btn)
        nav.addWidget(self.counter, 1)
        nav.addWidget(shuffle)
        nav.addWidget(self.next_btn)
        lay.addLayout(nav)

    # ---- decks ----------------------------------------------------------------
    def refresh_decks(self, select_id=None):
        self.decks.clear()
        for deck in self.instructor.load_decks():
            self.decks.addItem(f"{deck['topic']} · {len(deck['cards'])} cards", deck)
            if deck.get("id") == select_id:
                self.decks.setCurrentIndex(self.decks.count() - 1)

    def _load_selected_deck(self, *_):
        deck = self.decks.currentData()
        if deck:
            self.set_deck(deck, refresh=False)

    def set_deck(self, deck, refresh=True):
        self.deck = {**deck, "cards": list(deck["cards"])}
        self.index, self.showing_answer = 0, False
        if refresh:
            self.refresh_decks(deck.get("id"))
        self._render(animate=False)

    def show_saved(self):
        """Open the viewer on the most recent saved deck (if any)."""
        self.refresh_decks()
        if self.decks.count():
            self.decks.setCurrentIndex(0)
            self._load_selected_deck()
        else:
            self.deck = None
            self._render(animate=False)

    # ---- card interaction ---------------------------------------------------------
    def flip(self):
        if self.deck:
            self.showing_answer = not self.showing_answer
            self._render()

    def _go(self, step):
        if self.deck:
            self.index = (self.index + step) % len(self.deck["cards"])
            self.showing_answer = False
            self._render()

    def _shuffle(self):
        if self.deck:
            random.shuffle(self.deck["cards"])
            self.index, self.showing_answer = 0, False
            self._render()

    def _render(self, animate=True):
        if not self.deck or not self.deck["cards"]:
            self.side.setText("NO DECK")
            self.card.setText("No flashcards yet.\nType a topic and choose 🎓 → Generate Flashcards.")
            self.counter.setText("0 / 0")
            return
        card = self.deck["cards"][self.index]
        self.side.setText("ANSWER" if self.showing_answer else "QUESTION")
        self.card.setText(card["a"] if self.showing_answer else card["q"])
        self.card.setProperty("side", "answer" if self.showing_answer else "question")
        self.card.style().unpolish(self.card)
        self.card.style().polish(self.card)
        self.counter.setText(f"{self.index + 1} / {len(self.deck['cards'])}")
        if animate:
            self._fade.stop()
            self._fade.setStartValue(0.15)
            self._fade.setEndValue(1.0)
            self._fade.start()
