"""interlyQ v2.0 for Windows — compact, always-on-top AI assistant.

Run:  python main.py
"""
import sys
from pathlib import Path

# allow `python path/to/main.py` from any folder
sys.path.insert(0, str(Path(__file__).resolve().parent))

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QIcon  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from core.config import ASSETS_DIR, Config  # noqa: E402
from ui.main_window import MainWindow, fallback_icon  # noqa: E402
from ui.setup_check import run_setup_check  # noqa: E402


def setup_logging():
    """Rotating log files in logs/ (3 x 1 MB): what went wrong, without `run.bat debug`."""
    import logging
    from logging.handlers import RotatingFileHandler
    folder = Path(__file__).resolve().parent / "logs"
    folder.mkdir(exist_ok=True)
    handler = RotatingFileHandler(folder / "interlyq.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)
    sys.excepthook = lambda *exc: logging.getLogger("interlyq").critical("unhandled error", exc_info=exc)


def main():
    setup_logging()
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName("interlyQ")
    app.setApplicationDisplayName("interlyQ")
    app.setQuitOnLastWindowClosed(False)  # the tray can keep the app alive

    icon_path = ASSETS_DIR / "icon.png"
    icon = QIcon(str(icon_path)) if icon_path.exists() else fallback_icon()
    app.setWindowIcon(icon)

    config = Config()
    # step-by-step requirement checklist (Python, packages, Ollama, model, speakers, internet)
    run_setup_check(config)
    window = MainWindow(config, icon)
    window.show_with_fade()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
