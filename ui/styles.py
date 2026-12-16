"""QSS stylesheet built from the user's theme (text colour, accent, font size)."""

FONT_STACK = '"SF Pro Text", "Segoe UI", "Helvetica Neue", "Noto Sans", Arial, sans-serif'


def rgba(hex_color, alpha):
    """'#RRGGBB' + alpha(0-1) -> 'rgba(r, g, b, a)'."""
    h = hex_color.lstrip("#")
    if len(h) != 6:
        h = "00FFD1"
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return f"rgba({r}, {g}, {b}, {alpha})"


def build_stylesheet(text, accent, font_size):
    fs, small = int(font_size), max(9, int(font_size) - 2)
    return f"""
* {{ font-family: {FONT_STACK}; font-size: {fs}pt; color: {text}; }}
QToolTip {{ background: #0b0b16; color: {text}; border: 1px solid {accent}; padding: 4px; }}

#TopBar {{ background: transparent; border-bottom: 1px solid {rgba(accent, 0.35)}; }}
#Title {{ font-weight: 700; letter-spacing: 1px; font-size: {fs + 1}pt; }}
#ModeBadge {{ font-size: {small}pt; color: {accent}; }}
#IconBtn, QToolButton#IconBtn {{
    background: transparent; border: none; padding: 2px 6px; border-radius: 6px; font-size: {fs + 1}pt; }}
#IconBtn:hover {{ background: {rgba(accent, 0.18)}; }}
QToolButton#IconBtn::menu-indicator {{ image: none; width: 0; }}
#StatusDot {{ background: transparent; border: none; font-size: {fs + 2}pt; padding: 0 4px; }}

QScrollArea, #ChatContainer, QStackedWidget, #Page {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 6px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {rgba(accent, 0.45)}; border-radius: 3px; min-height: 24px; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ height: 0; background: none; }}

#UserBubble {{ background: {rgba(accent, 0.16)}; border: 1px solid {rgba(accent, 0.35)}; border-radius: 10px; }}
#AnswerCard {{ background: rgba(255, 255, 255, 0.04); border: 1px solid {rgba(text, 0.22)}; border-radius: 10px; }}
#SystemNote {{ color: {rgba(text, 0.75)}; font-size: {small}pt; font-style: italic; }}
#ErrorNote {{ color: #FF6B81; font-size: {small}pt; }}
#Thinking {{ color: {accent}; font-size: {small}pt; font-style: italic; }}
#CardBtn {{ background: transparent; border: none; font-size: {fs}pt; padding: 0 3px; }}
#CardBtn:hover {{ color: {accent}; }}

#InputBox {{ background: rgba(255, 255, 255, 0.06); border: 1px solid {rgba(accent, 0.45)};
    border-radius: 8px; padding: 4px 6px; selection-background-color: {accent}; }}
#InputBox:focus {{ border: 1px solid {accent}; }}
#SendBtn {{ background: {accent}; color: #05050c; border: none; border-radius: 8px;
    font-weight: 700; padding: 6px 10px; }}
#SendBtn:disabled {{ background: {rgba(accent, 0.35)}; }}
#MicBtn {{ background: rgba(255, 255, 255, 0.06); border: 1px solid {rgba(accent, 0.45)};
    border-radius: 8px; padding: 4px 8px; }}
#MicBtn[listening="true"] {{ background: rgba(255, 40, 70, 0.35); border: 1px solid #FF3B5C; }}
#MicBtn[listening="true"][pulse="true"] {{ background: rgba(255, 40, 70, 0.75); }}
#DeviceBtn {{ background: transparent; border: none; padding: 0 2px; font-size: {small}pt; }}
QToolButton#DeviceBtn::menu-indicator {{ image: none; width: 0; }}
#LevelBar {{ background: rgba(255, 255, 255, 0.08); border: none; border-radius: 2px; }}
#LevelBar::chunk {{ background: #FF3B5C; border-radius: 2px; }}

#SettingsPanel {{ background: rgba(12, 12, 26, 0.97); border: 1px solid {rgba(accent, 0.6)}; border-radius: 12px; }}
#SectionLabel {{ color: {accent}; font-weight: 700; font-size: {small}pt; margin-top: 6px; }}
#Stats {{ font-size: {small}pt; color: {rgba(text, 0.8)}; }}

QPushButton {{ background: rgba(255, 255, 255, 0.06); border: 1px solid {rgba(accent, 0.45)};
    border-radius: 7px; padding: 5px 8px; }}
QPushButton:hover {{ background: {rgba(accent, 0.2)}; }}
QPushButton:disabled {{ color: {rgba(text, 0.35)}; border-color: {rgba(text, 0.15)}; }}
#PrimaryBtn {{ background: {accent}; color: #05050c; font-weight: 700; border: none; }}
#ColorSwatch {{ border: 1px solid #ffffff55; border-radius: 6px; min-width: 46px; }}

QLineEdit, QComboBox {{ background: rgba(255, 255, 255, 0.07); border: 1px solid {rgba(accent, 0.4)};
    border-radius: 6px; padding: 3px 6px; }}
QComboBox QAbstractItemView {{ background: #0e0e1c; selection-background-color: {rgba(accent, 0.4)}; }}
QMenu {{ background: #0e0e1c; border: 1px solid {accent}; padding: 4px; }}
QMenu::item {{ padding: 5px 18px 5px 10px; border-radius: 4px; }}
QMenu::item:selected {{ background: {rgba(accent, 0.3)}; }}
QSlider::groove:horizontal {{ height: 4px; background: rgba(255, 255, 255, 0.15); border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {accent}; width: 14px; margin: -6px 0; border-radius: 7px; }}
QSlider::sub-page:horizontal {{ background: {accent}; border-radius: 2px; }}
QCheckBox::indicator {{ width: 14px; height: 14px; border: 1px solid {accent}; border-radius: 3px; }}
QCheckBox::indicator:checked {{ background: {accent}; }}

#Flashcard {{ background: {rgba(accent, 0.10)}; border: 1px solid {rgba(accent, 0.6)}; border-radius: 14px;
    padding: 16px; font-size: {fs + 2}pt; }}
#Flashcard[side="answer"] {{ background: rgba(255, 255, 255, 0.07); border-color: {text}; }}
#OptionBtn {{ text-align: left; padding: 7px 10px; }}
#OptionBtn[state="correct"] {{ background: rgba(40, 200, 120, 0.35); border-color: #28C878; }}
#OptionBtn[state="wrong"] {{ background: rgba(255, 60, 90, 0.35); border-color: #FF3C5A; }}
QProgressBar {{ background: rgba(255, 255, 255, 0.08); border: none; border-radius: 3px; max-height: 6px; }}
QProgressBar::chunk {{ background: {accent}; border-radius: 3px; }}
"""
