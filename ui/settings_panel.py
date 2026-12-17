"""Slide-out settings drawer (from the top-right). Changes preview live; Save persists."""
import copy

from PySide6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QFormLayout, QFrame, QGridLayout,
                               QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QSlider,
                               QVBoxLayout, QWidget)

from core.config import PROVIDERS
from ui.audio_selector import populate_device_combo


def _section(text):
    label = QLabel(text)
    label.setObjectName("SectionLabel")
    return label


class SettingsPanel(QFrame):
    preview = Signal(dict)     # live theme preview {opacity, text_color, accent_color, font_size}
    saved = Signal()
    closed = Signal()
    action = Signal(str)       # clear_memory | export_notes | bookmarks | flashcards | quiz

    TOP = 44  # below the top bar

    def __init__(self, config, parent):
        super().__init__(parent)
        self.cfg = config
        self.setObjectName("SettingsPanel")
        self.hide()
        self._anim = QPropertyAnimation(self, b"pos", self)
        self._anim.setDuration(220)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.finished.connect(self._after_anim)
        self._closing = False
        self._providers = {}
        self._current_provider = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 8, 6, 10)
        head = QHBoxLayout()
        title = QLabel("⚙ Settings")
        title.setObjectName("Title")
        close = QPushButton("✕")
        close.setObjectName("IconBtn")
        close.clicked.connect(self.close_panel)
        head.addWidget(title)
        head.addStretch(1)
        head.addWidget(close)
        outer.addLayout(head)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        body.setObjectName("Page")
        form = QFormLayout(body)
        form.setContentsMargins(0, 0, 6, 0)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)

        # --- appearance ---
        form.addRow(_section("APPEARANCE"))
        self.opacity = self._slider(10, 100)
        self.opacity_lbl = QLabel()
        form.addRow("Opacity", self._with_value(self.opacity, self.opacity_lbl))
        self.font_size = self._slider(10, 20)
        self.font_lbl = QLabel()
        form.addRow("Font size", self._with_value(self.font_size, self.font_lbl))
        self.text_btn = self._swatch(lambda: self._pick("text"))
        self.accent_btn = self._swatch(lambda: self._pick("accent"))
        form.addRow("Text color", self.text_btn)
        form.addRow("Accent color", self.accent_btn)
        self.tray = QCheckBox("Minimize to tray on ✕")
        form.addRow(self.tray)

        # --- audio ---
        form.addRow(_section("AUDIO INPUT"))
        self.device = QComboBox()
        self.device.setMinimumContentsLength(14)
        self.device.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        refresh = QPushButton("↻")
        refresh.setToolTip("Refresh devices")
        refresh.setFixedWidth(30)
        refresh.clicked.connect(lambda: populate_device_combo(self.device, self._selected_device()[1]))
        dev_row = QHBoxLayout()
        dev_row.addWidget(self.device, 1)
        dev_row.addWidget(refresh)
        form.addRow("Device", dev_row)

        # --- model ---
        form.addRow(_section("AI MODEL"))
        self.provider = QComboBox()
        for key, label in PROVIDERS.items():
            self.provider.addItem(label, key)
        self.provider.currentIndexChanged.connect(self._provider_changed)
        form.addRow("Provider", self.provider)
        self.endpoint = QLineEdit()
        # Ollama: the models in `ollama list` (smallest = fastest first) + Auto; others: type a name
        self.model = QComboBox(editable=True)
        self.model.setToolTip("⚡ Auto uses the fastest model you have pulled (the smallest one).\n"
                              "Pull more with: ollama pull qwen2.5:3b / qwen3:4b / phi4-mini")
        models_refresh = QPushButton("↻")
        models_refresh.setFixedWidth(30)
        models_refresh.setToolTip("Reload the list from Ollama")
        models_refresh.clicked.connect(lambda: self._fill_models(self._model_value()))
        self.api_key = QLineEdit(echoMode=QLineEdit.EchoMode.Password, placeholderText="or use env var")
        form.addRow("Endpoint", self.endpoint)
        model_row = QHBoxLayout()
        model_row.addWidget(self.model, 1)
        model_row.addWidget(models_refresh)
        form.addRow("Model", model_row)
        form.addRow("API key", self.api_key)
        self.fallback = QCheckBox("Auto-fallback to NIM / Groq")
        form.addRow(self.fallback)

        # --- learning ---
        form.addRow(_section("LEARNING"))
        self.teach = QCheckBox("📖 Teach Me mode")
        form.addRow(self.teach)
        grid = QGridLayout()
        for i, (text, key) in enumerate([("🃏 Flashcards", "flashcards"), ("❓ Quiz Me", "quiz"),
                                         ("⭐ Bookmarks", "bookmarks"), ("📝 Export Notes", "export_notes"),
                                         ("🧹 Clear Memory", "clear_memory")]):
            btn = QPushButton(text)
            btn.clicked.connect(lambda _=False, k=key: self._do_action(k))
            grid.addWidget(btn, i // 2, i % 2)
        form.addRow(grid)
        self.stats = QLabel()
        self.stats.setObjectName("Stats")
        self.stats.setWordWrap(True)
        form.addRow(self.stats)

        save = QPushButton("Save && Close")
        save.setObjectName("PrimaryBtn")
        save.clicked.connect(self.save_and_close)
        outer.addWidget(save)

        self.opacity.valueChanged.connect(self._emit_preview)
        self.font_size.valueChanged.connect(self._emit_preview)

    # ---- small builders ------------------------------------------------------
    @staticmethod
    def _slider(lo, hi):
        s = QSlider(Qt.Orientation.Horizontal)
        s.setRange(lo, hi)
        return s

    @staticmethod
    def _with_value(slider, label):
        w = QWidget()
        row = QHBoxLayout(w)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(slider, 1)
        label.setFixedWidth(38)
        row.addWidget(label)
        return w

    @staticmethod
    def _swatch(slot):
        btn = QPushButton()
        btn.setObjectName("ColorSwatch")
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(slot)
        return btn

    def _set_swatch(self, btn, color):
        btn.setProperty("color", color)
        btn.setText(color.upper())
        btn.setStyleSheet(f"background: {color}; color: {'#000' if QColor(color).lightness() > 128 else '#fff'};")

    # ---- load / preview / save ------------------------------------------------
    def load(self):
        c = self.cfg
        for w in (self.opacity, self.font_size):
            w.blockSignals(True)
        self.opacity.setValue(int(c.get("opacity", 75)))
        self.font_size.setValue(int(c.get("font_size", 12)))
        for w in (self.opacity, self.font_size):
            w.blockSignals(False)
        self._set_swatch(self.text_btn, c.get("text_color"))
        self._set_swatch(self.accent_btn, c.get("accent_color"))
        self.tray.setChecked(bool(c.get("minimize_to_tray")))
        self.fallback.setChecked(bool(c.get("auto_fallback", True)))
        self.teach.setChecked(bool(c.get("teach_mode")))
        populate_device_combo(self.device, c.get("audio_device_name", ""))
        self._providers = copy.deepcopy(c.get("providers"))
        self._current_provider = None
        self.provider.blockSignals(True)
        self.provider.setCurrentIndex(max(0, self.provider.findData(c.get("provider", "ollama"))))
        self.provider.blockSignals(False)
        self._provider_changed()
        self.stats.setText("📊 " + c.stats_text())
        self._update_labels()

    def _update_labels(self):
        self.opacity_lbl.setText(f"{self.opacity.value()}%")
        self.font_lbl.setText(f"{self.font_size.value()}pt")

    def _theme_values(self):
        return {"opacity": self.opacity.value(), "font_size": self.font_size.value(),
                "text_color": self.text_btn.property("color"), "accent_color": self.accent_btn.property("color")}

    def _emit_preview(self):
        self._update_labels()
        self.preview.emit(self._theme_values())

    def _pick(self, which):
        btn = self.text_btn if which == "text" else self.accent_btn
        color = QColorDialog.getColor(QColor(btn.property("color")), self.window(), f"Choose {which} color")
        if color.isValid():
            self._set_swatch(btn, color.name())
            self._emit_preview()

    def _store_provider_fields(self):
        if self._current_provider:
            p = self._providers.setdefault(self._current_provider, {})
            p.update(endpoint=self.endpoint.text().strip(), model=self._model_value(),
                     api_key=self.api_key.text().strip())

    def _model_value(self):
        """Model name to save: the chosen item's name, or what was typed."""
        text = self.model.currentText().strip()
        i = self.model.findText(text)
        return (self.model.itemData(i) if i >= 0 and self.model.itemData(i) else text)

    def _fill_models(self, current):
        self.model.clear()
        if self.provider.currentData() == "ollama":
            from core.ai_engine import AIEngine
            engine = AIEngine(self.cfg)
            models = sorted(engine.installed_models(max_age=0), key=lambda m: m.get("size") or 0)
            fastest = engine.resolve_model("auto") if models else ""
            self.model.addItem(f"⚡ Auto — fastest installed{f' ({fastest})' if fastest else ''}", "auto")
            for m in models:
                size = f" · {m['size'] / 1e9:.1f} GB" if m.get("size") else ""
                self.model.addItem(f"{m['name']}{size}", m["name"])
        i = self.model.findData(current)
        if i >= 0:
            self.model.setCurrentIndex(i)
        else:
            self.model.setEditText(current)

    def _provider_changed(self, *_):
        self._store_provider_fields()
        key = self.provider.currentData()
        p = self._providers.get(key, {})
        self.endpoint.setText(p.get("endpoint", ""))
        self._current_provider = None  # don't store while refilling
        self._fill_models(p.get("model", ""))
        self.api_key.setText(p.get("api_key", ""))
        self.api_key.setEnabled(key != "ollama")
        self._current_provider = key

    def _selected_device(self):
        return self.device.currentData() or (None, "")

    def save_and_close(self):
        self._store_provider_fields()
        d = self.cfg.data
        d.update(self._theme_values())
        d["minimize_to_tray"] = self.tray.isChecked()
        d["auto_fallback"] = self.fallback.isChecked()
        d["teach_mode"] = self.teach.isChecked()
        d["audio_device"], d["audio_device_name"] = self._selected_device()
        d["provider"] = self.provider.currentData()
        d["providers"] = self._providers
        self.cfg.save()
        self.saved.emit()
        self.close_panel()

    def _do_action(self, key):
        self.close_panel()
        self.action.emit(key)

    # ---- slide animation --------------------------------------------------------
    def _geometry(self):
        parent = self.parentWidget()
        width = min(320, parent.width() - 16)
        height = parent.height() - self.TOP - 10
        return width, height, QPoint(parent.width() - width - 8, self.TOP)

    def reposition(self):
        if self.isVisible() and not self._closing:
            w, h, pos = self._geometry()
            self.resize(w, h)
            self.move(pos)

    def is_open(self):
        return self.isVisible() and not self._closing

    def open_panel(self):
        self.load()
        w, h, end = self._geometry()
        self.resize(w, h)
        self._closing = False
        self.move(QPoint(self.parentWidget().width(), end.y()))
        self.show()
        self.raise_()
        self._anim.stop()
        self._anim.setStartValue(self.pos())
        self._anim.setEndValue(end)
        self._anim.start()

    def close_panel(self):
        if not self.isVisible() or self._closing:
            return
        self._closing = True
        self._anim.stop()
        self._anim.setStartValue(self.pos())
        self._anim.setEndValue(QPoint(self.parentWidget().width(), self.y()))
        self._anim.start()

    def _after_anim(self):
        if self._closing:
            self.hide()
            self._closing = False
            self.closed.emit()
