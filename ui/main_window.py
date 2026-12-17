"""Frameless, translucent, always-on-top main window that wires everything together."""
import time
from collections import deque
from pathlib import Path

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QAction, QColor, QIcon, QKeySequence, QLinearGradient, QPainter,
                           QPainterPath, QPen, QPixmap, QShortcut)
from PySide6.QtWidgets import (QApplication, QFileDialog, QFrame, QHBoxLayout, QInputDialog, QLabel, QMenu,
                               QPlainTextEdit, QPushButton, QSizeGrip, QStackedWidget,
                               QSystemTrayIcon, QToolButton, QVBoxLayout, QWidget)

from core import stt
from core.ai_engine import (MEETING_FAST_PROMPT, MEETING_PROMPT, SYSTEM_PROMPT, TEACH_PROMPT,  # noqa: F401
                            AIEngine, meeting_brief, meeting_brief_fast, meeting_brief_stable)
from core.audio_manager import audio_available, resolve_device
from core.examples_index import ExampleIndex
from core.bookmarks import BookmarkManager
from core.config import ASSETS_DIR, PROVIDERS
from core.instructor import Instructor
from core.memory import Memory
from core.question_extractor import (autocorrect, build_user_prompt, context_aliases, context_terms,
                                     continues, extract_topic, is_followup, is_incomplete,
                                     looks_like_question, parse_teach_request, question_start)
from ui.audio_selector import AudioSelector
from ui.chat_display import BookmarksView, ChatDisplay
from ui.flashcard_view import FlashcardView
from ui.native import float_window, hide_from_capture
from ui.meeting_setup import MeetingSetupDialog
from ui.quiz_view import QuizView
from ui.settings_panel import SettingsPanel
from ui.styles import build_stylesheet
from ui.worker import MeetingWorker, StreamWorker, TaskWorker, VoiceWorker

EDGE = 6       # px band at the window border used for resizing
RADIUS = 12    # rounded corners


def fallback_icon():
    """Drawn icon used if assets/icon.png is missing."""
    pix = QPixmap(64, 64)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor(10, 10, 20))
    p.setPen(QPen(QColor("#00FFD1"), 5))
    p.drawEllipse(5, 5, 54, 54)
    p.setPen(QColor("#00FFD1"))
    font = p.font()
    font.setBold(True)
    font.setPixelSize(30)
    p.setFont(font)
    p.drawText(pix.rect(), Qt.AlignmentFlag.AlignCenter, "Q")
    p.end()
    return QIcon(pix)


class InputBox(QPlainTextEdit):
    """Multi-line input: Enter sends, Shift+Enter inserts a newline."""
    submitted = Signal()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and \
                not event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            self.submitted.emit()
            return
        super().keyPressEvent(event)


def _same_question(a, b):
    """True when two transcripts are the same question (punctuation / small mishearing aside)."""
    from difflib import SequenceMatcher

    def norm(s):
        return " ".join("".join(c.lower() if c.isalnum() else " " for c in s).split())
    a, b = norm(a), norm(b)
    return bool(a and b) and (a == b or SequenceMatcher(None, a, b).ratio() >= 0.85)


class MainWindow(QWidget):
    hotkey_toggle = Signal()  # from the optional global hotkey thread

    def __init__(self, config, icon=None):
        super().__init__(None)
        self.cfg = config
        self.memory = Memory(max_turns=int(config.get("history_turns", 10)))
        self.engine = AIEngine(config)
        self.instructor = Instructor(self.engine)
        self.bookmarks = BookmarkManager()
        self.icon = icon if icon and not icon.isNull() else fallback_icon()
        self._workers = set()
        self._voice = None
        self._meeting = None          # Live Meeting listener
        self._live_stream = None      # (StreamWorker, card) of the answer streaming now
        self._heard = deque(maxlen=40)  # rolling meeting transcript
        self._qa = deque(maxlen=4)      # earlier meeting (question, answer) pairs, for follow-ups
        self._pending = []              # fragments of a question still being spoken
        self._last_q = None             # (question, card, time) of the latest live question
        self._terms, self._aliases = [], {}
        self._examples = ExampleIndex("")
        self._settle = QTimer(self)
        self._settle.setSingleShot(True)
        self._settle.timeout.connect(self._flush_question)
        self._busy = False
        self._drag_offset = None
        self._tray_hint_shown = False
        self._theme = {}

        flags = Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint
        if config.get("always_on_top", True):
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowTitle("interlyQ")
        self.setWindowIcon(self.icon)
        self.setMouseTracking(True)
        self.setMinimumSize(300, 400)
        self.setMaximumSize(600, 800)

        self._build_ui()
        self._build_tray()
        self._build_shortcuts()
        self._start_global_hotkey()
        self.apply_theme()
        self._restore_geometry()
        self.chat.add_system("Hi, I'm interlyQ. Paste a conversation or ask a question — "
                             "Enter to send, Shift+Enter for a new line.")
        self.check_backend()
        # Live Meeting mode starts by itself (turn off: config.json → meeting.auto_start)
        if self.cfg.get("meeting", {}).get("auto_start", True) and audio_available():
            QTimer.singleShot(800, self._auto_start_meeting)

    def _auto_start_meeting(self):
        if not (self._meeting and self._meeting.is_running()):
            self.toggle_meeting()

    # =====================================================================
    # UI construction
    # =====================================================================
    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(EDGE + 6, EDGE + 2, EDGE + 6, EDGE + 6)
        root.setSpacing(6)

        # --- top bar (drag handle) ---
        bar = QFrame()
        bar.setObjectName("TopBar")
        top = QHBoxLayout(bar)
        top.setContentsMargins(4, 0, 0, 4)
        title = QLabel("interlyQ")
        title.setObjectName("Title")
        self.mode_badge = QLabel()
        self.mode_badge.setObjectName("ModeBadge")
        top.addWidget(title)
        top.addWidget(self.mode_badge)
        top.addStretch(1)

        self.learn_btn = QToolButton(text="🎓", toolTip="Learning tools")
        self.learn_btn.setObjectName("IconBtn")
        self.learn_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(self)
        self.teach_action = QAction("📖 Teach Me mode", self, checkable=True)
        self.teach_action.toggled.connect(self.set_teach_mode)
        menu.addAction(self.teach_action)
        menu.addAction("🎙 Live Meeting mode (Ctrl+L)", self.toggle_meeting)
        menu.addAction("🧭 Meeting setup…", self.edit_meeting_context)
        menu.addAction("✅ Setup check…", self.open_setup_check)
        self.speakers_action = QAction("🔊 Meeting hears speakers, not my mic", self, checkable=True)
        self.speakers_action.setChecked(self.cfg.get("meeting", {}).get("source", "speakers") == "speakers")
        self.speakers_action.toggled.connect(self.set_meeting_source)
        menu.addAction(self.speakers_action)
        self.fast_action = QAction("⚡ CPU fast mode (2-3 sentence answers)", self, checkable=True)
        self.fast_action.setChecked(bool(self.cfg.get("meeting", {}).get("fast_mode", True)))
        self.fast_action.toggled.connect(self.set_fast_mode)
        menu.addAction(self.fast_action)
        self.share_action = QAction("🙈 Hide from screen share (Ctrl+Shift+S)", self, checkable=True)
        self.share_action.setChecked(self.cfg.get("hide_from_screen_share", True))
        self.share_action.toggled.connect(self.toggle_share_hide)
        menu.addAction(self.share_action)
        menu.addSeparator()
        menu.addAction("🃏 Generate Flashcards", self.generate_flashcards)
        menu.addAction("🗂 Saved Flashcards", self.show_saved_flashcards)
        menu.addAction("❓ Quiz Me", self.quiz_me)
        menu.addSeparator()
        menu.addAction("⭐ View Bookmarks", self.view_bookmarks)
        menu.addAction("📝 Export Notes", self.export_notes)
        menu.addAction("🧹 Clear Memory", self.clear_memory)
        self.learn_btn.setMenu(menu)

        self.live_btn = self._icon_btn("🎙", "Live Meeting mode (Ctrl+L): listen continuously and "
                                       "stream answers to questions as they are asked", self.toggle_meeting)
        top.addWidget(self.live_btn)
        self.settings_btn = self._icon_btn("⚙", "Settings", self.toggle_settings)
        self.status_dot = self._icon_btn("●", "Checking model…", self.toggle_on_top)
        self.status_dot.setObjectName("StatusDot")
        close_btn = self._icon_btn("✕", "Close (Ctrl+Q quits)", self.close_clicked)
        for w in (self.learn_btn, self.settings_btn, self.status_dot, close_btn):
            top.addWidget(w)
        root.addWidget(bar)

        # --- pages ---
        self.stack = QStackedWidget()
        self.chat = ChatDisplay()
        self.chat.bookmark_toggled.connect(self.toggle_bookmark)
        self.flash_view = FlashcardView(self.instructor)
        self.flash_view.back.connect(self.show_chat)
        self.quiz_view = QuizView()
        self.quiz_view.back.connect(self.show_chat)
        self.quiz_view.finished.connect(self._quiz_finished)
        self.bookmarks_view = BookmarksView()
        self.bookmarks_view.back.connect(self.show_chat)
        self.bookmarks_view.remove_requested.connect(self.remove_bookmark)
        self.bookmarks_view.export_requested.connect(self.export_notes)
        for page in (self.chat, self.flash_view, self.quiz_view, self.bookmarks_view):
            self.stack.addWidget(page)
        root.addWidget(self.stack, 1)

        # --- input area ---
        row = QHBoxLayout()
        row.setSpacing(6)
        self.audio = AudioSelector(self.cfg.get("audio_device_name", ""))
        self.audio.mic_clicked.connect(self.toggle_voice)
        self.audio.device_changed.connect(self._device_changed)
        self.input = InputBox()
        self.input.setObjectName("InputBox")
        self.input.setPlaceholderText("Type question…")
        self.input.setFixedHeight(56)
        self.input.submitted.connect(self.send_message)
        self.send_btn = QPushButton("Send ➤")
        self.send_btn.setObjectName("SendBtn")
        self.send_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.send_btn.clicked.connect(self.send_message)
        row.addWidget(self.audio, 0, Qt.AlignmentFlag.AlignTop)
        row.addWidget(self.input, 1)
        row.addWidget(self.send_btn, 0, Qt.AlignmentFlag.AlignBottom)
        root.addLayout(row)

        # --- overlays ---
        self.grip = QSizeGrip(self)
        self.grip.resize(14, 14)
        self.settings = SettingsPanel(self.cfg, self)
        self.settings.preview.connect(self.apply_theme)
        self.settings.saved.connect(self._settings_saved)
        self.settings.closed.connect(lambda: self.apply_theme())
        self.settings.action.connect(self._settings_action)

    def _icon_btn(self, text, tip, slot):
        btn = QPushButton(text)
        btn.setObjectName("IconBtn")
        btn.setToolTip(tip)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(slot)
        return btn

    def _build_tray(self):
        self.tray = QSystemTrayIcon(self.icon, self)
        self.tray.setToolTip("interlyQ")
        menu = QMenu()
        menu.addAction("Show", self.bring_to_front)
        menu.addAction("Hide", self.hide)
        menu.addAction("Toggle always-on-top", self.toggle_on_top)
        menu.addSeparator()
        menu.addAction("Quit", self.quit_app)
        self._tray_menu = menu
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._tray_activated)
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.show()

    def _build_shortcuts(self):
        def bind(seq, slot):
            sc = QShortcut(QKeySequence(seq), self)
            sc.setContext(Qt.ShortcutContext.ApplicationShortcut)
            sc.activated.connect(slot)
        bind("Ctrl+Shift+P", self.toggle_on_top)
        bind("Ctrl+Shift+H", self.toggle_visibility)
        bind("Ctrl+Shift+S", lambda: self.toggle_share_hide(None))
        bind("Ctrl+W", self.quit_app)
        bind("Ctrl+Q", self.quit_app)
        bind("Ctrl+M", self.toggle_voice)
        bind("Ctrl+L", self.toggle_meeting)
        bind("Escape", self._escape)

    def _start_global_hotkey(self):
        """Optional system-wide Ctrl+Shift+H (works while hidden) if `pynput` is installed."""
        self.hotkey_toggle.connect(self.toggle_visibility)
        try:
            from pynput import keyboard
            combo = "<ctrl>+<shift>+h"
            self._hotkeys = keyboard.GlobalHotKeys({combo: self.hotkey_toggle.emit})
            self._hotkeys.daemon = True
            self._hotkeys.start()
        except Exception:
            self._hotkeys = None  # pynput not installed / no permission: in-app shortcut still works

    # =====================================================================
    # Painting, theme, geometry
    # =====================================================================
    def apply_theme(self, preview=None):
        c = self.cfg
        theme = {k: c.get(k) for k in ("opacity", "text_color", "accent_color", "font_size")}
        theme.update(preview or {})
        if theme != self._theme:
            self._theme = theme
            self.setStyleSheet(build_stylesheet(theme["text_color"], theme["accent_color"], theme["font_size"]))
            self.update()
        self.teach_action.blockSignals(True)
        self.teach_action.setChecked(bool(c.get("teach_mode")))
        self.teach_action.blockSignals(False)
        self._update_badge()

    def _update_badge(self):
        live = self._meeting is not None and self._meeting.is_running()
        badges = (["🔴 LIVE"] if live else []) + (["📖 Teach"] if self.cfg.get("teach_mode") else [])
        self.mode_badge.setText("  ".join(badges))

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        alpha = int(255 * max(10, min(100, self._theme.get("opacity", 75))) / 100)
        grad = QLinearGradient(0, 0, 0, self.height())
        grad.setColorAt(0, QColor(20, 20, 40, alpha))
        grad.setColorAt(1, QColor(10, 10, 20, alpha))
        path = QPainterPath()
        path.addRoundedRect(rect, RADIUS, RADIUS)
        p.fillPath(path, grad)
        # frosted highlight along the top edge
        sheen = QLinearGradient(0, 0, 0, 60)
        sheen.setColorAt(0, QColor(255, 255, 255, int(alpha * 0.12)))
        sheen.setColorAt(1, QColor(255, 255, 255, 0))
        p.fillPath(path, sheen)
        border = QColor(self._theme.get("accent_color", "#00A8FF"))
        border.setAlpha(150)
        p.setPen(QPen(border, 1.2))
        p.drawPath(path)

    def showEvent(self, event):
        super().showEvent(event)
        # keep above full-screen Teams/Zoom
        float_window(self, self.cfg.get("always_on_top", True))
        hide_from_capture(self, self.cfg.get("hide_from_screen_share", True))

    def resizeEvent(self, event):
        self.grip.move(self.width() - self.grip.width() - 3, self.height() - self.grip.height() - 3)
        self.grip.raise_()
        self.settings.reposition()
        super().resizeEvent(event)

    def _restore_geometry(self):
        geo = self.cfg.get("window", {})
        self.resize(int(geo.get("w") or 380), int(geo.get("h") or 520))
        x, y = geo.get("x"), geo.get("y")
        screens = [s.availableGeometry() for s in QApplication.screens()]
        if x is not None and y is not None and any(s.contains(int(x) + 40, int(y) + 20) for s in screens):
            self.move(int(x), int(y))
        else:
            avail = QApplication.primaryScreen().availableGeometry()
            self.move(avail.right() - self.width() - 24, avail.top() + 60)

    def _save_geometry(self):
        self.cfg.data["window"] = {"x": self.x(), "y": self.y(), "w": self.width(), "h": self.height()}
        self.cfg.save()

    def show_with_fade(self):
        self.setWindowOpacity(0.0)
        self.show()
        self._fade = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade.setDuration(350)
        self._fade.setStartValue(0.0)
        self._fade.setEndValue(1.0)
        self._fade.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._fade.start()

    # =====================================================================
    # Frameless drag + edge resize
    # =====================================================================
    def _edges_at(self, pos):
        edges = []
        if pos.x() <= EDGE:
            edges.append(Qt.Edge.LeftEdge)
        if pos.x() >= self.width() - EDGE:
            edges.append(Qt.Edge.RightEdge)
        if pos.y() <= EDGE:
            edges.append(Qt.Edge.TopEdge)
        if pos.y() >= self.height() - EDGE:
            edges.append(Qt.Edge.BottomEdge)
        return edges

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return super().mousePressEvent(event)
        edges = self._edges_at(event.position().toPoint())
        handle = self.windowHandle()
        if edges and handle:
            flag = edges[0]
            for e in edges[1:]:
                flag |= e
            handle.startSystemResize(flag)
        elif not (handle and handle.startSystemMove()):
            # manual fallback for platforms without system move
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        event.accept()

    def mouseMoveEvent(self, event):
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            return
        edges = set(self._edges_at(event.position().toPoint()))
        L, R, T, B = Qt.Edge.LeftEdge, Qt.Edge.RightEdge, Qt.Edge.TopEdge, Qt.Edge.BottomEdge
        if edges in ({L, T}, {R, B}):
            self.setCursor(Qt.CursorShape.SizeFDiagCursor)
        elif edges in ({R, T}, {L, B}):
            self.setCursor(Qt.CursorShape.SizeBDiagCursor)
        elif edges & {L, R}:
            self.setCursor(Qt.CursorShape.SizeHorCursor)
        elif edges & {T, B}:
            self.setCursor(Qt.CursorShape.SizeVerCursor)
        else:
            self.unsetCursor()

    def mouseReleaseEvent(self, event):
        self._drag_offset = None
        super().mouseReleaseEvent(event)

    def leaveEvent(self, event):
        self.unsetCursor()
        super().leaveEvent(event)

    # =====================================================================
    # Asking questions
    # =====================================================================
    def _run(self, fn, *args, on_done, on_fail=None, **kwargs):
        worker = TaskWorker(fn, *args, **kwargs)
        self._workers.add(worker)

        def finish(handler, value):
            self._workers.discard(worker)
            handler(value)
        worker.done.connect(lambda v: finish(on_done, v))
        worker.failed.connect(lambda e: finish(on_fail or self._on_error, e))
        worker.start()

    def _set_busy(self, busy, label="interlyQ is thinking"):
        self._busy = busy
        self.send_btn.setEnabled(not busy)
        if busy:
            self.show_chat()
            self.chat.show_thinking(label)
        else:
            self.chat.hide_thinking()

    def send_message(self, text=None):
        if not isinstance(text, str):
            text = self.input.toPlainText()
        text = text.strip()
        if not text or self._busy:
            return
        self.input.clear()
        self.show_chat()
        self.chat.add_user(text)

        teach_topic = parse_teach_request(text)
        if self.cfg.get("teach_mode") or teach_topic:
            system, task = TEACH_PROMPT, "teach"
            messages = self.memory.recent(turns=2) + [
                {"role": "user", "content": f"Teach me about: {teach_topic or text}"}]
        else:
            prompt, _mode, _questions = build_user_prompt(text)
            system, task = SYSTEM_PROMPT, "answer"
            messages = self.memory.recent() + [{"role": "user", "content": prompt}]

        self.cfg.record_question(teach_topic or extract_topic(text))
        self._set_busy(True)
        self._run(self.engine.chat, messages, system, task=task,
                  on_done=lambda answer: self._on_answer(text, answer))

    def _on_answer(self, question, answer):
        self._set_busy(False)
        answer = answer or "• (The model returned an empty answer — try rephrasing.)"
        self.memory.add("user", question)
        self.memory.add("assistant", answer)
        self.chat.add_assistant(answer, question)

    def _on_error(self, message):
        self._set_busy(False)
        self.chat.add_system("⚠ " + message, error=True)

    def check_backend(self):
        def done(result):
            ok, msg = result
            color = "#28C878" if ok else "#FF4D6A"
            self.status_dot.setStyleSheet(f"color: {color};")
            self._backend_msg = msg
            self._update_dot_tooltip()
            if not ok:
                self.chat.add_system("⚠ " + msg, error=True)
        self._run(self.engine.ping, on_done=done, on_fail=lambda e: done((False, e)))

    # =====================================================================
    # Voice
    # =====================================================================
    def toggle_voice(self):
        if self._meeting and self._meeting.is_running():  # mic button stops Live Meeting
            self.toggle_meeting()
            return
        if self._voice and self._voice.is_running():
            self._voice.stop()
            return
        if self._busy:
            return
        device = resolve_device(self.cfg.get("audio_device"), self.cfg.get("audio_device_name"))
        self._voice = VoiceWorker(device, float(self.cfg.get("silence_seconds", 2.0)),
                                  self.cfg.get("speech_language", "en-US"))
        self._voice.level.connect(self.audio.set_level)
        self._voice.status.connect(lambda s: self.chat.show_thinking("🎤 " + s))
        self._voice.text.connect(self._voice_text)
        self._voice.error.connect(lambda e: self.chat.add_system("🎤 " + e, error=True))
        self._voice.cancelled.connect(lambda: self.chat.add_system("🎤 Listening cancelled."))
        self._voice.finished.connect(self._voice_finished)
        self.show_chat()
        self.audio.set_listening(True)
        self._voice.start()

    def _voice_finished(self):
        self.audio.set_listening(False)
        if not self._busy:
            self.chat.hide_thinking()

    def _voice_text(self, text):
        self.audio.set_listening(False)
        self.chat.hide_thinking()
        self.send_message(text)

    def _device_changed(self, index, name):
        self.cfg.data["audio_device"], self.cfg.data["audio_device_name"] = index, name
        self.cfg.save()
        self.chat.add_system(f"🎤 Input device: {name or 'System default'}")

    # =====================================================================
    # Live Meeting mode
    # =====================================================================
    def toggle_meeting(self):
        if self._meeting and self._meeting.is_running():
            self._meeting.stop()
            self.chat.add_system("🎙 Stopping Live Meeting mode…")
            return
        if self._voice and self._voice.is_running():
            self._voice.stop()
        if not self.edit_meeting_context(starting=True):
            return  # user cancelled the context box
        m = self.cfg.get("meeting", {})
        # load the model and pre-process the meeting's fixed system prompt now, so the first
        # answer only has to read the new question (Ollama reuses the cached prefix)
        self._run(self.engine.warm_up, self._meeting_system(), on_done=lambda _: None, on_fail=lambda _: None)
        stt.configure(self.cfg.get("stt"))
        self.chat.add_system("📝 Speech-to-text: " + ("local Whisper (" + stt.SETTINGS["whisper_model"] +
                             ", audio stays on this PC)" if stt.engine() == "whisper" else "Google (online)"))
        name = self.cfg.get("audio_device_name") or "System default"
        device = resolve_device(self.cfg.get("audio_device"), self.cfg.get("audio_device_name"))
        source = m.get("source", "speakers")
        if source == "speakers":
            name = "PC speakers / headset audio — your mic is ignored"
        self._meeting = MeetingWorker(device, float(m.get("silence_seconds", 0.8)),
                                      int(m.get("max_utterance_seconds", 20)),
                                      self.cfg.get("speech_language", "en-US"), source)
        self._meeting.listener.hints = self._terms  # prefer transcripts that contain these terms
        self._meeting.heard.connect(self._meeting_heard)
        self._meeting.level.connect(self.audio.set_level)
        self._meeting.error.connect(lambda e: self.chat.add_system("🎙 " + e, error=True))
        self._meeting.device.connect(lambda d: self.chat.add_system("🔊 Now listening: " + d))
        self._meeting.finished.connect(self._meeting_finished)
        self._heard.clear()
        self._qa.clear()
        self._pending, self._last_q = [], None
        self.show_chat()
        self.audio.set_listening(True)
        self._meeting.start()
        self._update_badge()
        self.chat.add_system(f"🎙 Live Meeting mode ON · listening to: {name}. "
                             "Questions are answered live as they are asked.")

    def set_meeting_source(self, speakers):
        self.cfg.data.setdefault("meeting", {})["source"] = "speakers" if speakers else "mic"
        self.cfg.save()
        restart = bool(self._meeting and self._meeting.is_running())
        self.chat.add_system("🔊 Live Meeting will hear " +
                             ("the PC's speakers / headphones only (not your mic)." if speakers
                              else "the microphone selected in 🎤 ▼.") +
                             (" Restart Live Meeting (Ctrl+L twice) to apply." if restart else ""))

    def set_fast_mode(self, on):
        self.cfg.data.setdefault("meeting", {})["fast_mode"] = bool(on)
        self.cfg.save()
        self.show_chat()
        self.chat.add_system("⚡ CPU fast mode ON: short prompt and 2-3 sentence answers, so the first word "
                             "comes in seconds on a PC without a GPU." if on else
                             "⚡ CPU fast mode OFF: full prompt and longer answers (best with a GPU or Groq).")
        if self._meeting and self._meeting.is_running():  # prepare the new prompt now
            self._run(self.engine.warm_up, self._meeting_system(), on_done=lambda _: None,
                      on_fail=lambda _: None)

    def open_setup_check(self):
        from ui.setup_check import run_setup_check
        run_setup_check(self.cfg, self, force=True)
        self.check_backend()

    def edit_meeting_context(self, starting=False):
        """Live Meeting setup template (topic, key terms, real-life examples, roles, my role).
        It is the model's memory for the meeting and powers auto-correction."""
        meeting = self.cfg.data.setdefault("meeting", {})
        dialog = MeetingSetupDialog(self, meeting.get("profile", {}), starting=starting)
        if self.cfg.get("hide_from_screen_share", True):  # keep this window out of screen shares too
            QTimer.singleShot(0, lambda: hide_from_capture(dialog, True))
        ok = dialog.exec() == MeetingSetupDialog.DialogCode.Accepted
        profile = dialog.values()
        dialog.deleteLater()
        if not ok:
            return False
        meeting["profile"] = profile
        meeting["context"] = profile.get("topic", "")  # older versions read this key
        self.cfg.save()
        self._load_terms()
        if not starting:
            self.chat.add_system("🧭 Meeting setup updated.")
        return True

    def _meeting_text(self):
        """Raw text of all setup tabs (or the old single context) for term detection."""
        meeting = self.cfg.get("meeting", {})
        text = "\n".join(v for v in (meeting.get("profile") or {}).values() if v)
        return text or meeting.get("context", "")

    def _load_terms(self):
        context = self._meeting_text()
        self._terms, self._aliases = context_terms(context), context_aliases(context)
        self._examples = ExampleIndex((self.cfg.get("meeting", {}).get("profile") or {}).get("examples", ""))
        if self._meeting:
            self._meeting.listener.hints = self._terms

    def _meeting_system(self):
        """System prompt that stays the same for the whole meeting (Ollama caches it)."""
        m = self.cfg.get("meeting", {})
        if self.engine.fast_mode():
            return MEETING_FAST_PROMPT.replace("{context}", meeting_brief_fast(m.get("profile"), m.get("context", "")))
        return MEETING_PROMPT.replace("{context}", meeting_brief_stable(m.get("profile"), m.get("context", "")))

    # How a spoken question becomes one answer:
    #  1. fragments split by a pause are collected until the speaker stops (settle timer);
    #     a fragment ending mid-sentence ("…into the") waits longer for the rest
    #  2. a fragment that carries on the last question ("into the network") right after it
    #     restarts that answer with the full question instead of being lost
    #  3. follow-ups ("and what about MPLS") are answered with the earlier Q&A as history
    def _meeting_heard(self, text):
        if not self._terms and not self._aliases:
            self._load_terms()
        text = autocorrect(text, self._terms, self._aliases)  # "SD VAN" / "SSB Bank" -> "SD-WAN"
        self._heard.append(text)
        self.chat.add_system("🗣 " + text)
        m = self.cfg.get("meeting", {})
        if not m.get("auto_answer", True):
            return
        if self._pending:
            self._pending.append(text)
        elif (self._last_q and time.monotonic() - self._last_q[2] <= float(m.get("merge_seconds", 8))
              and (is_incomplete(self._last_q[0]) or (continues(text) and not is_followup(text)))
              and not looks_like_question(text)):
            question = self._last_q[0]
            self._cancel_live("  ↪ (question continued)", self._last_q[1])
            if self._qa and self._qa[-1][0] == question:
                self._qa.pop()
            self._pending = [question, text]
        elif question_start(text):
            self._pending = [text]
        else:
            return
        joined = " ".join(self._pending)
        if len(self._pending) >= 5 or len(joined.split()) > 70:
            self._settle.stop()
            self._flush_question()
            return
        wait = m.get("pause_seconds", 1.6) if is_incomplete(joined) else m.get("settle_seconds", 0.5)
        self._settle.start(int(float(wait) * 1000))

    def _flush_question(self):
        question, self._pending = " ".join(self._pending).strip(), []
        recent = self._last_q and time.monotonic() - self._last_q[2] <= 120
        if question and (looks_like_question(question) or (recent and is_followup(question))):
            self._answer_live(question)

    def _cancel_live(self, note, card=None):
        if self._live_stream is not None:
            old, old_card = self._live_stream
            old.cancel()
            old_card.append_text(note)
            self._live_stream = None
        elif card is not None:
            card.append_text(note)

    def _answer_live(self, question):
        # The same question heard again (speaker repeats it, or a second transcript) must not
        # restart the answer that is already being prepared: that is what left boxes empty.
        if self._live_stream is not None and self._last_q and _same_question(question, self._last_q[0]):
            return
        # A new question wins: stop the answer still streaming and start this one at once.
        self._cancel_live("  ⏭ (new question)")
        m = self.cfg.get("meeting", {})
        fast = self.engine.fast_mode()
        # CPU fast mode sends ~4x fewer tokens: short transcript, 1 earlier Q&A, 1 example
        context = " ".join(self._heard)[-(200 if fast else int(m.get("context_chars", 600))):]
        messages = []
        history = list(self._qa)[-1:] if fast else self._qa
        for q, a in history:  # earlier questions of this meeting, so follow-ups make sense
            messages += [{"role": "user", "content": q},
                         {"role": "assistant", "content": a[:200 if fast else 400]}]
        # stable system prompt first (cached by Ollama) -> earlier Q&A -> the new part:
        # top matching real-life examples + transcript + latest question
        examples = self._examples.search(question, 1 if fast else int(m.get("examples_per_question", 2)))
        picked = ("REAL-LIFE EXAMPLES (best matches for this question):\n" + "\n".join(examples) + "\n\n"
                  if examples else "")
        messages.append({"role": "user",
                         "content": f"{picked}Transcript so far:\n{context}\n\nLatest question: {question}"})
        card = self.chat.add_stream(question)
        self._last_q = (question, card, time.monotonic())
        system = self._meeting_system()
        worker = StreamWorker(self.engine, messages, system, task="meeting_fast" if fast else "meeting")

        def on_token(piece):  # ignore tokens already queued from a cancelled stream
            if not worker.is_cancelled():
                self._stop_wait()
                card.append_text(piece)
        worker.token.connect(on_token)
        worker.done.connect(lambda text: self._live_done(worker, question, text))
        worker.failed.connect(lambda err: self._live_done(worker, question, None, card, err))
        self._live_stream = (worker, card)
        self.cfg.record_question(extract_topic(question))
        self._start_wait()
        worker.start()

    # "⏳ qwen2.5:3b is preparing the answer… 12 s" until the first word arrives
    def _start_wait(self):
        provider = self.cfg.get("provider", "ollama")
        model = (self.engine.resolve_model(self.cfg.provider_settings("ollama")["model"])
                 if provider == "ollama" else PROVIDERS.get(provider, provider))
        self._wait_started, self._wait_model = time.monotonic(), model
        if not hasattr(self, "_wait_timer"):
            self._wait_timer = QTimer(self, interval=1000, timeout=self._tick_wait)
        self._wait_timer.start()
        self._tick_wait()

    def _tick_wait(self):
        secs = int(time.monotonic() - self._wait_started)
        hint = "  (slow: pick a smaller model in ⚙)" if secs >= 20 else ""
        self.chat.show_thinking(f"⏳ {self._wait_model} is preparing the answer · {secs} s{hint}")

    def _stop_wait(self):
        if hasattr(self, "_wait_timer") and self._wait_timer.isActive():
            self._wait_timer.stop()
            self.chat.hide_thinking()

    def _live_done(self, worker, question, text, card=None, error=None):
        if worker.is_cancelled():
            return
        if self._live_stream and self._live_stream[0] is worker:
            self._live_stream = None
        self._stop_wait()
        if error:
            card.append_text("⚠ " + error)
        elif text:
            self._qa.append((question, text))
            self.memory.add("user", question)
            self.memory.add("assistant", text)

    def _meeting_finished(self):
        self._stop_wait()
        self._meeting = None
        self.audio.set_listening(False)
        self._update_badge()
        self.chat.add_system("🎙 Live Meeting mode OFF.")

    # =====================================================================
    # Instructor features
    # =====================================================================
    def set_teach_mode(self, on):
        self.cfg.set("teach_mode", bool(on))
        self.apply_theme()
        self.show_chat()
        self.chat.add_system("📖 Teach Me mode ON — ask \"Teach me about …\" for a step-by-step lesson."
                             if on else "Teach Me mode OFF — back to quick bullet answers.")

    def _learning_source(self, action):
        """Topic typed in the box wins; otherwise use the recent conversation."""
        topic = self.input.toPlainText().strip()
        if topic:
            self.input.clear()
            return topic, True
        transcript = self.memory.transcript()
        if transcript:
            return transcript, False
        self.show_chat()
        self.chat.add_system(f"Type a topic in the box (or chat first), then choose {action} again.")
        return None, False

    def generate_flashcards(self):
        if self._busy:
            return
        source, is_topic = self._learning_source("Generate Flashcards")
        if source is None:
            return
        self._set_busy(True, "Creating flashcards")

        def done(deck):
            self._set_busy(False)
            self.flash_view.set_deck(deck)
            self.stack.setCurrentWidget(self.flash_view)
        self._run(self.instructor.generate_flashcards, source, 5, is_topic, on_done=done)

    def show_saved_flashcards(self):
        self.flash_view.show_saved()
        self.stack.setCurrentWidget(self.flash_view)

    def quiz_me(self):
        if self._busy:
            return
        source, is_topic = self._learning_source("Quiz Me")
        if source is None:
            return
        self._set_busy(True, "Writing your quiz")

        def done(quiz):
            self._set_busy(False)
            self.quiz_view.set_quiz(quiz)
            self.stack.setCurrentWidget(self.quiz_view)
        self._run(self.instructor.generate_quiz, source, 4, is_topic, on_done=done)

    def _quiz_finished(self, correct, total):
        self.cfg.record_quiz(correct, total)

    # ---- bookmarks -----------------------------------------------------------
    def toggle_bookmark(self, card):
        if card.bookmark_id:
            self.bookmarks.remove(card.bookmark_id)
            card.set_bookmarked(None)
        else:
            card.set_bookmarked(self.bookmarks.add(card.question, card.text))

    def view_bookmarks(self):
        self.bookmarks_view.refresh(self.bookmarks.all())
        self.stack.setCurrentWidget(self.bookmarks_view)

    def remove_bookmark(self, bookmark_id):
        self.bookmarks.remove(bookmark_id)
        self.view_bookmarks()

    def export_notes(self):
        default = str(Path.home() / "interlyQ_notes.md")
        path, _ = QFileDialog.getSaveFileName(self, "Export notes", default, "Markdown (*.md)")
        if not path:
            return
        try:
            count = self.bookmarks.export_markdown(path)
        except OSError as exc:
            self.chat.add_system(f"⚠ Export failed: {exc}", error=True)
            return
        self.show_chat()
        self.chat.add_system(f"📝 Exported {count} bookmark(s) to {path}")

    def clear_memory(self):
        self.memory.clear()
        self.chat.clear()
        self.show_chat()
        self.chat.add_system("🧹 Memory cleared. Fresh start!")

    # =====================================================================
    # Settings, window state, tray
    # =====================================================================
    def toggle_settings(self):
        if self.settings.is_open():
            self.settings.close_panel()
        else:
            self.settings.open_panel()

    def _settings_saved(self):
        self.memory.max_turns = int(self.cfg.get("history_turns", 10))
        self.audio.set_device_name(self.cfg.get("audio_device_name", ""))
        self.apply_theme()
        self._save_geometry()
        self.check_backend()
        self.chat.add_system(f"✔ Settings saved · {PROVIDERS[self.cfg.get('provider')]}")

    def _settings_action(self, key):
        {"clear_memory": self.clear_memory, "export_notes": self.export_notes,
         "bookmarks": self.view_bookmarks, "flashcards": self.generate_flashcards,
         "quiz": self.quiz_me}[key]()

    def _escape(self):
        if self.settings.is_open():
            self.settings.close_panel()
        elif self.stack.currentWidget() is not self.chat:
            self.show_chat()

    def show_chat(self):
        self.stack.setCurrentWidget(self.chat)

    def toggle_on_top(self):
        on = not self.cfg.get("always_on_top", True)
        self.cfg.set("always_on_top", on)
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, on)
        self.show()  # flag changes require re-showing the window
        self.chat.add_system(f"📌 Always on top: {'ON' if on else 'OFF'}")
        self._update_dot_tooltip()

    def toggle_share_hide(self, hidden=None):
        if not isinstance(hidden, bool):  # shortcut: flip the current setting
            hidden = not self.cfg.get("hide_from_screen_share", True)
        self.cfg.set("hide_from_screen_share", hidden)
        hide_from_capture(self, hidden)
        if self.share_action.isChecked() != hidden:
            self.share_action.blockSignals(True)
            self.share_action.setChecked(hidden)
            self.share_action.blockSignals(False)
        self.chat.add_system("🙈 Hidden from screen share and recordings (you still see it)." if hidden
                             else "👁 Visible in screen share and recordings.")
        self._update_dot_tooltip()

    def _update_dot_tooltip(self):
        pin = "ON" if self.cfg.get("always_on_top", True) else "OFF"
        share = "hidden" if self.cfg.get("hide_from_screen_share", True) else "visible"
        msg = getattr(self, "_backend_msg", "Checking model…")
        self.status_dot.setToolTip(f"{msg}\nAlways-on-top: {pin} (click or Ctrl+Shift+P)\n"
                                   f"Screen share: {share} (Ctrl+Shift+S)")

    def toggle_visibility(self):
        if self.isVisible() and not self.isMinimized():
            self.hide()
        else:
            self.bring_to_front()

    def bring_to_front(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _tray_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.bring_to_front()

    def close_clicked(self):
        if self.cfg.get("minimize_to_tray") and self.tray.isVisible():
            self.hide()
            if not self._tray_hint_shown:
                self.tray.showMessage("interlyQ", "Still running in the tray. Double-click the icon to show.",
                                      self.icon, 2500)
                self._tray_hint_shown = True
        else:
            self.quit_app()

    def closeEvent(self, event):
        event.ignore()
        self.close_clicked()

    def quit_app(self):
        for worker in (self._voice, self._meeting):
            if worker:
                worker.stop()
        if self._hotkeys:
            self._hotkeys.stop()
        self._save_geometry()
        self.memory.close()
        self.tray.hide()
        QApplication.quit()
