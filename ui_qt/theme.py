# ui_qt/theme.py
"""
Design tokens and the application stylesheet for the Qt interface.

The palette is plain dark greys with no tint, 1px card borders and one muted accent the
user picks. No glows: colour is only for what is selected, going well or wrong.

Unlike the old theme, the accent is applied live: changing it in Settings rebuilds
the stylesheet and repaints, no restart.
"""
import config
import settings

FONT_FAMILY = "Segoe UI"

BG_APP = "#141415"
BG_CARD = "#1b1b1d"
BG_RAISED = "#232326"
BG_SUNKEN = "#161618"
BG_ELEVATED = "#2e2e32"
BORDER = "#313135"
BORDER_STRONG = "#4a4a50"
SEGMENT = "#3e3e44"

TEXT = "#ececee"
TEXT_SOFT = "#d0d0d4"
TEXT_MUTED = "#a6a6ac"
TEXT_DIM = "#84848b"

SUCCESS = "#2e8550"
SUCCESS_TEXT = "#6cc48c"
SUCCESS_INK = "#ffffff"
DANGER = "#c44747"
DANGER_TEXT = "#e58080"
WARNING = "#dcae4a"
INFO = "#7fb2d4"

RADIUS_CARD = 14
RADIUS_CONTROL = 8

_state = {"accent": "#d9743a", "accent_hover": "#c4642d", "on_accent": "#ffffff", "reduce_motion": False}


def load_from_settings(user_settings):
    palette = settings.ACCENT_PALETTES.get(user_settings.get("accent"), settings.ACCENT_PALETTES["orange"])
    _state["accent"] = palette["accent"]
    _state["accent_hover"] = palette["accent_hover"]
    _state["on_accent"] = palette["on_accent"]
    _state["reduce_motion"] = bool(user_settings.get("reduce_motion", False))


def accent():
    return _state["accent"]


def accent_hover():
    return _state["accent_hover"]


def on_accent():
    return _state["on_accent"]


def reduce_motion():
    return _state["reduce_motion"] or config.low_power()       # a slow PC keeps its power for Roblox


def dur(ms):
    """Animation duration, or 0 when Reduce motion is on."""
    return 0 if reduce_motion() else ms


def rgba(hex_color, alpha):
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return f"rgba({r},{g},{b},{alpha})"


def stylesheet():
    a = accent()
    return f"""
    QWidget {{
        color: {TEXT};
        font-family: "{FONT_FAMILY}";
        font-size: 13px;
    }}
    QMainWindow, #appRoot {{ background: {BG_APP}; }}
    #sidebar {{ background: {BG_CARD}; border-right: 1px solid {BORDER}; }}
    #strip {{ background: {BG_CARD}; border-top: 1px solid {BORDER}; }}
    #filler {{ background: {BG_APP}; }}

    QLabel {{ background: transparent; }}
    QLabel[role="section"] {{ color: {TEXT_MUTED}; font-size: 12px; font-weight: 600; }}
    QLabel[role="title"] {{ font-size: 13px; font-weight: 600; }}
    QLabel[role="hint"] {{ color: {TEXT_DIM}; font-size: 11.5px; }}
    QLabel[role="muted"] {{ color: {TEXT_MUTED}; font-size: 12.5px; }}
    QLabel[role="big"] {{ font-size: 19px; font-weight: 600; }}
    QLabel[role="stat"] {{ font-size: 27px; font-weight: 700; }}
    QLabel[role="h1"] {{ font-size: 22px; font-weight: 700; }}
    QLabel[role="brand"] {{ font-size: 15px; font-weight: 700; }}

    QFrame#card {{ background: {BG_RAISED}; border: 1px solid {BORDER}; border-radius: {RADIUS_CARD - 2}px; }}
    QFrame#cardSunken {{ background: {BG_SUNKEN}; border: 1px solid {BORDER}; border-radius: {RADIUS_CARD - 2}px; }}
    QFrame#panel {{ background: {BG_CARD}; border: 1px solid {BORDER}; border-radius: {RADIUS_CARD}px; }}
    QFrame#dashed {{ background: transparent; border: 1.5px dashed {BORDER}; border-radius: {RADIUS_CARD}px; }}

    QComboBox {{
        background: {BG_SUNKEN}; border: 1px solid {BORDER}; border-radius: {RADIUS_CONTROL}px;
        padding: 0 12px; min-height: 34px; color: {TEXT};
    }}
    QComboBox:hover {{ border-color: {BORDER_STRONG}; }}
    QComboBox:focus {{ border-color: {a}; }}
    QComboBox::drop-down {{ border: none; width: 26px; }}
    QComboBox::down-arrow {{ image: none; width: 0; height: 0; }}
    QComboBox QAbstractItemView {{
        background: {BG_CARD}; border: 1px solid {BORDER}; border-radius: 8px; padding: 4px;
        selection-background-color: {rgba(a, 0.22)}; selection-color: {TEXT}; outline: none;
    }}

    QLineEdit, QPlainTextEdit, QTextEdit, QDoubleSpinBox, QSpinBox {{
        background: {BG_SUNKEN}; border: 1px solid {BORDER}; border-radius: {RADIUS_CONTROL}px;
        padding: 6px 10px; color: {TEXT}; selection-background-color: {rgba(a, 0.35)};
    }}
    QLineEdit:focus, QPlainTextEdit:focus, QDoubleSpinBox:focus, QSpinBox:focus {{ border-color: {a}; }}
    QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{
        width: 0; border: none;
    }}
    QPlainTextEdit#logView {{ font-family: Consolas, "Cascadia Mono", monospace; font-size: 11.5px; color: {TEXT_SOFT}; }}

    QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
    QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px; }}
    QScrollBar::handle:vertical {{ background: {BORDER}; border-radius: 3px; min-height: 30px; }}
    QScrollBar::handle:vertical:hover {{ background: {BORDER_STRONG}; }}
    QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ height: 0; background: none; }}
    QScrollBar:horizontal {{ height: 0; }}

    QSlider::groove:horizontal {{ height: 4px; background: {BG_SUNKEN}; border-radius: 2px; }}
    QSlider::sub-page:horizontal {{ background: {a}; border-radius: 2px; }}
    QSlider::handle:horizontal {{ background: #e2e2ea; width: 14px; height: 14px; margin: -5px 0; border-radius: 7px; }}
    QSlider::handle:horizontal:hover {{ background: #ffffff; }}
    QSlider:disabled {{ opacity: 0.4; }}

    QToolTip {{
        background: {BG_ELEVATED}; color: {TEXT}; border: 1px solid {BORDER_STRONG};
        border-radius: 6px; padding: 6px 9px; font-size: 12px;
    }}
    QMenu {{ background: {BG_CARD}; border: 1px solid {BORDER}; border-radius: 8px; padding: 4px; }}
    QMenu::item {{ padding: 6px 14px; border-radius: 5px; }}
    QMenu::item:selected {{ background: {rgba(a, 0.22)}; }}

    QListWidget {{ background: transparent; border: none; outline: none; }}
    QListWidget::item {{ border-radius: 8px; padding: 0; margin: 2px 0; }}
    QListWidget::item:selected {{ background: {rgba(a, 0.16)}; }}

    QPushButton#chip {{
        background: {BG_SUNKEN}; border: 1px solid {BORDER}; border-radius: 13px;
        padding: 4px 11px; font-size: 12px; color: {TEXT_MUTED}; min-height: 18px;
    }}
    QPushButton#chip:hover {{ border-color: {BORDER_STRONG}; color: {TEXT}; }}
    QPushButton#chip:checked {{
        background: {rgba(a, 0.18)}; border: 1px solid {a}; color: {TEXT}; font-weight: 600;
    }}
    QPushButton#segBtn {{ background: transparent; border: none; color: {TEXT_MUTED}; font-size: 12px; padding: 0 8px; }}
    QPushButton#segBtn[selected="true"] {{ color: {TEXT}; font-weight: 600; }}
    QPushButton#segBtn:disabled {{ color: {TEXT_DIM}; }}
    QDialog {{ background: {BG_CARD}; }}
    """
