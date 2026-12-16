"""Quiz interface: multiple choice + short answer, instant feedback, score tracking."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QLineEdit, QProgressBar, QPushButton,
                               QVBoxLayout, QWidget)

from core.instructor import Instructor


def _clear_layout(layout):
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().deleteLater()


class QuizView(QWidget):
    back = Signal()
    finished = Signal(int, int)  # correct, total

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Page")
        self.quiz, self.index, self.score, self.answered = None, 0, 0, False

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 4, 0, 0)
        head = QHBoxLayout()
        back = QPushButton("← Back")
        back.clicked.connect(self.back)
        self.title = QLabel("❓ Quiz")
        self.title.setObjectName("Title")
        self.score_lbl = QLabel()
        head.addWidget(back)
        head.addWidget(self.title, 1, Qt.AlignmentFlag.AlignCenter)
        head.addWidget(self.score_lbl)
        lay.addLayout(head)

        self.progress = QProgressBar(textVisible=False)
        lay.addWidget(self.progress)

        self.question = QLabel()
        self.question.setWordWrap(True)
        self.question.setObjectName("Title")
        lay.addWidget(self.question)

        self.options = QVBoxLayout()
        self.options.setSpacing(6)
        lay.addLayout(self.options)

        self.feedback = QLabel()
        self.feedback.setWordWrap(True)
        lay.addWidget(self.feedback)
        lay.addStretch(1)

        self.next_btn = QPushButton("Next ▶")
        self.next_btn.setObjectName("PrimaryBtn")
        self.next_btn.clicked.connect(self._next)
        lay.addWidget(self.next_btn)

    def set_quiz(self, quiz):
        self.quiz, self.index, self.score = quiz, 0, 0
        self.title.setText(f"❓ {quiz.get('topic', 'Quiz')[:28]}")
        self.progress.setRange(0, len(quiz["questions"]))
        self._show_question()

    def _show_question(self):
        q = self.quiz["questions"][self.index]
        self.answered = False
        self.progress.setValue(self.index)
        self.score_lbl.setText(f"{self.score}/{len(self.quiz['questions'])}")
        self.question.setText(f"Q{self.index + 1}. {q['question']}")
        self.feedback.clear()
        self.next_btn.hide()
        _clear_layout(self.options)
        if q["type"] == "mcq":
            for i, text in enumerate(q["options"]):
                btn = QPushButton(f"{chr(65 + i)}.  {text}")
                btn.setObjectName("OptionBtn")
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.clicked.connect(lambda _=False, choice=i: self._answer_mcq(choice))
                self.options.addWidget(btn)
        else:
            self.short = QLineEdit(placeholderText="Type your answer and press Enter")
            submit = QPushButton("Submit")
            self.short.returnPressed.connect(self._answer_short)
            submit.clicked.connect(self._answer_short)
            self.options.addWidget(self.short)
            self.options.addWidget(submit)
            self.short.setFocus()

    def _option_buttons(self):
        return [self.options.itemAt(i).widget() for i in range(self.options.count())]

    def _answer_mcq(self, choice):
        if self.answered:
            return
        q = self.quiz["questions"][self.index]
        correct = choice == q["answer"]
        for i, btn in enumerate(self._option_buttons()):
            btn.setEnabled(False)
            if i == q["answer"]:
                btn.setProperty("state", "correct")
            elif i == choice:
                btn.setProperty("state", "wrong")
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        self._finish_answer(correct, q["options"][q["answer"]], q)

    def _answer_short(self):
        if self.answered:
            return
        q = self.quiz["questions"][self.index]
        given = self.short.text().strip()
        if not given:
            return
        for w in self._option_buttons():
            w.setEnabled(False)
        self._finish_answer(Instructor.grade_short(q["answer"], given), q["answer"], q)

    def _finish_answer(self, correct, right_answer, q):
        self.answered = True
        self.score += int(correct)
        self.score_lbl.setText(f"{self.score}/{len(self.quiz['questions'])}")
        verdict = "✅ Correct!" if correct else f"❌ Answer: {right_answer}"
        self.feedback.setText(verdict + (f"\n💡 {q['explanation']}" if q.get("explanation") else ""))
        last = self.index == len(self.quiz["questions"]) - 1
        self.next_btn.setText("See results 🏁" if last else "Next ▶")
        self.next_btn.show()

    def _next(self):
        if self.index < len(self.quiz["questions"]) - 1:
            self.index += 1
            self._show_question()
        elif self.answered:
            self._show_results()
        else:  # "Retry" pressed on results screen
            self.set_quiz(self.quiz)

    def _show_results(self):
        total = len(self.quiz["questions"])
        self.progress.setValue(total)
        pct = round(100 * self.score / total)
        badge = "🏆 Excellent!" if pct >= 80 else "👍 Good effort!" if pct >= 50 else "📚 Keep practicing!"
        self.question.setText(f"Score: {self.score}/{total} ({pct}%)")
        self.feedback.setText(f"{badge}\nYour quiz stats are saved in Settings.")
        _clear_layout(self.options)
        self.answered = False
        self.next_btn.setText("🔁 Retry quiz")
        self.finished.emit(self.score, total)
