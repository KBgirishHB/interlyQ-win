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


def main():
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
    window = MainWindow(config, icon)
    window.show_with_fade()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
