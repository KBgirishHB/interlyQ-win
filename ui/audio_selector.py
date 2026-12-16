"""Microphone button + device dropdown (🎤 ▼) with a pulsing 'listening' state."""
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QAction, QActionGroup
from PySide6.QtWidgets import (QHBoxLayout, QMenu, QProgressBar, QPushButton, QToolButton,
                               QVBoxLayout, QWidget)

from core.audio_manager import audio_available, list_input_devices


def populate_device_combo(combo, selected_name):
    """Fill a QComboBox with 'System default' + input devices; data = (index, name)."""
    combo.clear()
    combo.addItem("System default", (None, ""))
    for dev in list_input_devices():
        label = dev["name"] + ("  (default)" if dev["default"] else "")
        combo.addItem(label, (dev["index"], dev["name"]))
        if dev["name"] == selected_name:
            combo.setCurrentIndex(combo.count() - 1)


class AudioSelector(QWidget):
    mic_clicked = Signal()
    device_changed = Signal(object, str)  # index (None = default), name

    def __init__(self, device_name="", parent=None):
        super().__init__(parent)
        self.device_name = device_name
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(2)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)

        self.mic_btn = QPushButton("🎤")
        self.mic_btn.setObjectName("MicBtn")
        self.mic_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mic_btn.setProperty("listening", False)
        self.mic_btn.clicked.connect(self.mic_clicked)

        self.menu = QMenu(self)
        self.menu.aboutToShow.connect(self._rebuild_menu)
        self.device_btn = QToolButton(text="▼")
        self.device_btn.setObjectName("DeviceBtn")
        self.device_btn.setMenu(self.menu)
        self.device_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.device_btn.setCursor(Qt.CursorShape.PointingHandCursor)

        row.addWidget(self.mic_btn)
        row.addWidget(self.device_btn)
        col.addLayout(row)

        self.level_bar = QProgressBar(maximum=100, textVisible=False)
        self.level_bar.setObjectName("LevelBar")
        self.level_bar.setFixedHeight(3)
        self.level_bar.hide()
        col.addWidget(self.level_bar)

        self._pulse_on = False
        self._pulse = QTimer(self, interval=450, timeout=self._toggle_pulse)
        self._update_tooltip()
        if not audio_available():
            self.mic_btn.setToolTip("Voice input unavailable — install requirements (sounddevice, SpeechRecognition)")

    def _update_tooltip(self):
        self.mic_btn.setToolTip(f"Voice input (Ctrl+M)\nDevice: {self.device_name or 'System default'}")
        self.device_btn.setToolTip("Choose audio input device")

    def _rebuild_menu(self):
        self.menu.clear()
        group = QActionGroup(self.menu)
        entries = [(None, "", "System default")] + [
            (d["index"], d["name"], d["name"] + ("  (default)" if d["default"] else ""))
            for d in list_input_devices()]
        for index, name, label in entries:
            act = QAction(label, self.menu, checkable=True)
            act.setChecked(name == self.device_name)
            act.triggered.connect(lambda _=False, i=index, n=name: self._select(i, n))
            group.addAction(act)
            self.menu.addAction(act)
        if len(entries) == 1:
            self.menu.addAction(QAction("No input devices found", self.menu, enabled=False))
        self.menu.addSeparator()
        self.menu.addAction("↻ Refresh devices", lambda: QTimer.singleShot(0, self.device_btn.showMenu))

    def _select(self, index, name):
        self.device_name = name
        self._update_tooltip()
        self.device_changed.emit(index, name)

    def set_device_name(self, name):
        self.device_name = name or ""
        self._update_tooltip()

    # ---- listening visuals --------------------------------------------------
    def set_listening(self, on):
        self.mic_btn.setProperty("listening", bool(on))
        self.mic_btn.setText("⏹" if on else "🎤")
        self._pulse_on = False
        self.mic_btn.setProperty("pulse", False)
        self._repolish()
        self.level_bar.setVisible(bool(on))
        self.level_bar.setValue(0)
        self._pulse.start() if on else self._pulse.stop()

    def set_level(self, level):
        self.level_bar.setValue(int(level * 100))

    def _toggle_pulse(self):
        self._pulse_on = not self._pulse_on
        self.mic_btn.setProperty("pulse", self._pulse_on)
        self._repolish()

    def _repolish(self):
        self.mic_btn.style().unpolish(self.mic_btn)
        self.mic_btn.style().polish(self.mic_btn)
