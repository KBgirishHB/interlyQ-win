"""Startup checklist: checks each requirement one by one, shows how to fix it, and ticks it off.

A passed step gets a green ✅ and its title is struck through. "Start interlyQ" is enabled
once every required step has passed.
"""
import threading
import webbrowser

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (QApplication, QCheckBox, QDialog, QFrame, QHBoxLayout, QLabel,
                               QLineEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget)

from core.requirements_check import requirements, run_check

STYLE = """
QDialog, QWidget#Rows { background: #0A0A14; color: #E6F7FF; }
QLabel, QCheckBox { color: #E6F7FF; background: transparent; }
QFrame#Row { background: #12121F; border: 1px solid #1E2A3A; border-radius: 8px; }
QFrame#Row[ok="true"] { border-color: #00C48C; }
QLabel#Title { font-size: 14px; font-weight: 600; }
QLabel#Detail { color: #8FA3B8; }
QLabel#How { color: #C9D6E3; }
QLineEdit { background: #05050C; color: #00FFD1; border: 1px solid #1E2A3A; border-radius: 4px;
            padding: 3px 6px; font-family: Consolas, monospace; }
QPushButton { background: #1A2433; color: #E6F7FF; border: 1px solid #2A3A50; border-radius: 5px;
              padding: 4px 10px; }
QPushButton:hover { border-color: #00A8FF; }
QPushButton#Primary { background: #00A8FF; color: #0A0A14; font-weight: 700; }
QPushButton#Primary:disabled { background: #2A3A50; color: #6B7B8C; }
"""


class _Relay(QObject):
    result = Signal(str, bool, str)   # key, ok, detail
    finished = Signal()


class _Row(QFrame):
    def __init__(self, req, on_check):
        super().__init__()
        self.req, self.ok = req, None
        self.setObjectName("Row")
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        self.icon = QLabel("⏳")
        self.icon.setFixedWidth(26)
        self.title = QLabel(req.title + ("" if req.required else "  (optional)"))
        self.title.setObjectName("Title")
        self.check_btn = QPushButton("Check")
        self.check_btn.clicked.connect(lambda: on_check(self))
        top.addWidget(self.icon)
        top.addWidget(self.title, 1)
        top.addWidget(self.check_btn)
        lay.addLayout(top)
        self.detail = QLabel("Waiting…")
        self.detail.setObjectName("Detail")
        self.detail.setWordWrap(True)
        self.title.setWordWrap(True)
        lay.addWidget(self.detail)
        # how-to-fix block, shown only while the step fails
        self.fix = QWidget()
        fix = QVBoxLayout(self.fix)
        fix.setContentsMargins(26, 0, 0, 0)
        how = QLabel(req.how)
        how.setObjectName("How")
        how.setWordWrap(True)
        fix.addWidget(how)
        line = QHBoxLayout()
        if req.cmd:
            cmd = QLineEdit(req.cmd)
            cmd.setReadOnly(True)
            copy = QPushButton("Copy")
            copy.clicked.connect(lambda: (QApplication.clipboard().setText(req.cmd), copy.setText("Copied ✓")))
            line.addWidget(cmd, 1)
            line.addWidget(copy)
        if req.url:
            link = QPushButton("Open download page" if "download" in req.url else "Open page")
            link.clicked.connect(lambda: webbrowser.open(req.url))
            line.addWidget(link)
        fix.addLayout(line)
        lay.addWidget(self.fix)
        self.fix.hide()

    def set_checking(self):
        self.icon.setText("⏳")
        self.detail.setText("Checking…")
        self.check_btn.setEnabled(False)

    def set_result(self, ok, detail):
        self.ok = ok
        self.check_btn.setEnabled(True)
        self.icon.setText("✅" if ok else ("⚠️" if not self.req.required else "❌"))
        font = self.title.font()
        font.setStrikeOut(ok)
        self.title.setFont(font)
        self.title.setStyleSheet("color: #00C48C;" if ok else "")
        self.detail.setText(detail)
        self.fix.setVisible(not ok)
        self.setProperty("ok", "true" if ok else "false")
        self.style().unpolish(self)
        self.style().polish(self)


class SetupCheckDialog(QDialog):
    def __init__(self, cfg, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        self.setWindowTitle("interlyQ — setup check")
        self.setStyleSheet(STYLE)
        self.resize(640, 640)
        lay = QVBoxLayout(self)
        head = QLabel("<b>Before you start</b><br>interlyQ checks each requirement one by one. "
                      "Fix any ❌ step, then press <b>Check</b> on it.")
        head.setWordWrap(True)
        lay.addWidget(head)

        self.rows = [_Row(r, self._check_one) for r in requirements(cfg)]
        holder = QWidget()
        holder.setObjectName("Rows")
        rows = QVBoxLayout(holder)
        for row in self.rows:
            rows.addWidget(row)
        rows.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(holder)
        lay.addWidget(scroll, 1)

        self.summary = QLabel()
        lay.addWidget(self.summary)
        self.auto = QCheckBox("Next time, show this only when something is missing")
        self.auto.setChecked(cfg.get("setup_check", "auto") == "auto")
        lay.addWidget(self.auto)
        buttons = QHBoxLayout()
        self.recheck = QPushButton("Check all again")
        self.recheck.clicked.connect(self.check_all)
        skip = QPushButton("Skip for now")
        skip.clicked.connect(self.accept)
        self.start = QPushButton("Start interlyQ")
        self.start.setObjectName("Primary")
        self.start.setEnabled(False)
        self.start.clicked.connect(self.accept)
        buttons.addWidget(self.recheck)
        buttons.addStretch(1)
        buttons.addWidget(skip)
        buttons.addWidget(self.start)
        lay.addLayout(buttons)

        self._relay = _Relay()
        self._relay.result.connect(self._on_result)
        self._relay.finished.connect(lambda: self.recheck.setEnabled(True))
        self._update_summary()

    # ---- checks run in a background thread, one by one, so the window never freezes ----
    def check_all(self):
        self.recheck.setEnabled(False)
        for row in self.rows:
            row.set_checking()
        self._run([r.req.key for r in self.rows])

    def _check_one(self, row):
        row.set_checking()
        # the model step depends on Ollama, so re-check Ollama with it
        keys = ["ollama", "model"] if row.req.key in ("ollama", "model") else [row.req.key]
        self._run(keys)

    def _run(self, keys):
        def work():
            for key in keys:
                ok, detail = run_check(key, self.cfg)
                self._relay.result.emit(key, ok, detail)
            self._relay.finished.emit()
        threading.Thread(target=work, daemon=True).start()

    def _on_result(self, key, ok, detail):
        for row in self.rows:
            if row.req.key == key:
                row.set_result(ok, detail)
        self._update_summary()

    def all_required_ok(self):
        return all(r.ok for r in self.rows if r.req.required)

    def _update_summary(self):
        done = sum(1 for r in self.rows if r.ok)
        ready = self.all_required_ok()
        self.start.setEnabled(ready)
        self.summary.setText(f"✅ {done} of {len(self.rows)} ready — all set, interlyQ will run smoothly."
                             if ready else f"{done} of {len(self.rows)} ready")

    def done(self, result):
        self.cfg.set("setup_check", "auto" if self.auto.isChecked() else "always")
        self.cfg.save()
        super().done(result)


def quick_ok(cfg):
    """Silent check at startup: True when every required step passes."""
    return all(run_check(r.key, cfg)[0] for r in requirements(cfg) if r.required)


def run_setup_check(cfg, parent=None, force=False):
    """Show the checklist unless it is set to 'auto' and everything already passes."""
    if not force and cfg.get("setup_check", "always") == "auto" and quick_ok(cfg):
        return
    dialog = SetupCheckDialog(cfg, parent)
    dialog.show()
    dialog.check_all()
    dialog.exec()
