import ctypes
import os
import random
import sys
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QImage,
    QLinearGradient,
    QPainter,
    QPen,
    QPixmap,
    QRadialGradient,
)

# Obsidian Studio Palette — calm, high-contrast, matte luxury
BG_ABYSS = "#090A0F"
BG_CARD_TOP = "#141720"
BG_CARD_BOT = "#101219"
BG_INPUT = "#0C0E14"
BG_INPUT_HOVER = "#11141D"
BG_INPUT_ERR = "#1E1116"
BG_POPUP = "#131620"

BORDER_OUTER = "#06070B"
BORDER_SUBTLE = "#232836"
BORDER_HOVER = "#353D52"
BORDER_FOCUS = "#3B82F6"
BORDER_ERROR = "#EF4444"

TEXT_PRIMARY = "#F3F4F6"
TEXT_SECONDARY = "#9CA3AF"
TEXT_MUTED = "#687286"
TEXT_DIM = "#4B5365"

ACCENT_TOP = "#3B82F6"
ACCENT_BOT = "#225BE0"
ACCENT_GLOW = "#60A5FA"

SUCCESS = "#34D399"
SUCCESS_DARK = "#059669"
WARNING = "#F59E0B"
ERROR = "#EF4444"
ERROR_SOFT = "#FCA5A5"

# Format pill colors: (text_hex, bg_rgba, border_rgba)
FORMAT_STYLES = {
    ".docx": ("#60A5FA", (59, 130, 246, 36), (96, 165, 250, 95)),
    ".pptx": ("#FBBF24", (245, 158, 11, 34), (251, 191, 36, 95)),
    ".xlsx": ("#34D399", (16, 185, 129, 34), (52, 211, 153, 95)),
}


def pick_ui_font() -> str:
    families = set(QFontDatabase.families())
    if os.name == "nt":
        candidates = ["Segoe UI Variable Text", "Segoe UI Variable", "Segoe UI", "Inter"]
    elif sys.platform == "darwin":
        candidates = ["SF Pro Text", "Helvetica Neue", "Inter"]
    else:
        candidates = ["Inter", "Ubuntu", "Cantarell", "Noto Sans", "DejaVu Sans"]
    for fam in candidates:
        if fam in families:
            return fam
    return QFont().defaultFamily()


def pick_mono_font() -> str:
    families = set(QFontDatabase.families())
    candidates = [
        "Cascadia Mono",
        "JetBrains Mono",
        "Consolas",
        "SF Mono",
        "DejaVu Sans Mono",
    ]
    for fam in candidates:
        if fam in families:
            return fam
    return "Consolas"


def create_noise_pixmap(size: int = 192) -> QPixmap:
    """Subtle tileable anodized-aluminum micro-grain (rendered once at startup)."""
    rng = random.Random(202607)
    buf = bytearray(size * size * 4)
    idx = 0
    for _ in range(size * size):
        bright = 255 if rng.getrandbits(1) else 0
        alpha = rng.randint(0, 6)
        buf[idx] = bright
        buf[idx + 1] = bright
        buf[idx + 2] = bright
        buf[idx + 3] = alpha
        idx += 4
    img = QImage(bytes(buf), size, size, size * 4, QImage.Format.Format_ARGB32).copy()
    return QPixmap.fromImage(img)


def render_static_backdrop(width: int, height: int, noise_pm: QPixmap, dpr: float = 1.0) -> QPixmap:
    """
    Pre-render the entire studio backdrop to a cached QPixmap.
    Rebuilt ONLY on window resize -> 0% idle CPU and zero frame stutter.
    """
    pw = max(1, int(round(width * dpr)))
    ph = max(1, int(round(height * dpr)))
    pm = QPixmap(pw, ph)
    pm.setDevicePixelRatio(dpr)
    pm.fill(QColor(BG_ABYSS))

    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    w, h = float(width), float(height)
    rect = QRectF(0.0, 0.0, w, h)

    # Vertical obsidian depth gradient
    base_grad = QLinearGradient(0.0, 0.0, 0.0, h)
    base_grad.setColorAt(0.0, QColor("#0C0E15"))
    base_grad.setColorAt(0.45, QColor("#090A0F"))
    base_grad.setColorAt(1.0, QColor("#08090D"))
    painter.fillRect(rect, base_grad)

    # Soft static off-axis studio zenith lighting (no movement, no gimmicks)
    g1 = QRadialGradient(QPointF(w * 0.82, h * 0.06), max(w, h) * 0.54)
    g1.setColorAt(0.0, QColor(56, 114, 240, 26))
    g1.setColorAt(0.45, QColor(37, 84, 196, 10))
    g1.setColorAt(1.0, QColor(9, 10, 15, 0))
    painter.fillRect(rect, g1)

    g2 = QRadialGradient(QPointF(w * 0.14, h * 0.90), max(w, h) * 0.46)
    g2.setColorAt(0.0, QColor(20, 134, 154, 17))
    g2.setColorAt(0.50, QColor(14, 86, 110, 6))
    g2.setColorAt(1.0, QColor(9, 10, 15, 0))
    painter.fillRect(rect, g2)

    g3 = QRadialGradient(QPointF(w * 0.48, -h * 0.06), w * 0.44)
    g3.setColorAt(0.0, QColor(220, 234, 255, 14))
    g3.setColorAt(1.0, QColor(220, 234, 255, 0))
    painter.fillRect(rect, g3)

    # Subtle architectural micro-grid near the top header fading cleanly out
    grid_step = 32
    grid_h = min(int(h * 0.30), 220)
    painter.setPen(QPen(QColor(255, 255, 255, 4), 1.0))
    for gx in range(grid_step, int(w), grid_step):
        painter.drawLine(gx, 50, gx, grid_h)
    for gy in range(50 + grid_step, grid_h, grid_step):
        painter.drawLine(0, gy, int(w), gy)

    grid_fade = QRadialGradient(QPointF(w * 0.5, 50.0), w * 0.48)
    grid_fade.setColorAt(0.0, QColor(9, 10, 15, 0))
    grid_fade.setColorAt(0.65, QColor(9, 10, 15, 125))
    grid_fade.setColorAt(1.0, QColor(9, 10, 15, 200))
    painter.fillRect(QRectF(0.0, 50.0, w, float(max(0, grid_h - 50))), grid_fade)

    # Tiled micro-grain to eliminate gradient banding
    painter.drawTiledPixmap(0, 0, int(w), int(h), noise_pm)

    # Crisp header bottom hairline
    painter.setPen(QPen(QColor(255, 255, 255, 15), 1.0))
    painter.drawLine(QPointF(0.0, 50.0), QPointF(w, 50.0))

    painter.end()
    return pm


def apply_windows_dwm(hwnd: int) -> None:
    """Enable Windows 11 native rounded corners, dark frame, and subtle border."""
    if os.name != "nt" or not hwnd:
        return
    try:
        dwmapi = ctypes.windll.dwmapi
        dark = ctypes.c_int(1)
        dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(dark), ctypes.sizeof(dark))
        corner = ctypes.c_int(2)
        dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(corner), ctypes.sizeof(corner))
        border = ctypes.c_uint(0x003B2D27)
        dwmapi.DwmSetWindowAttribute(hwnd, 34, ctypes.byref(border), ctypes.sizeof(border))
    except Exception:
        pass


def build_app_stylesheet(ui_font: str, mono_font: str) -> str:
    return f"""
    QWidget {{
        font-family: "{ui_font}";
        color: {TEXT_PRIMARY};
        selection-background-color: #2563EB;
        selection-color: #FFFFFF;
    }}

    QToolTip {{
        background-color: #161924;
        color: {TEXT_PRIMARY};
        border: 1px solid #2E3548;
        border-radius: 6px;
        padding: 5px 8px;
        font-size: 11px;
    }}

    QScrollArea {{
        background: transparent;
        border: none;
    }}
    QScrollArea > QWidget > QWidget {{
        background: transparent;
    }}

    QScrollBar:vertical {{
        background: transparent;
        width: 5px;
        margin: 4px 0px 4px 0px;
    }}
    QScrollBar::handle:vertical {{
        background: rgba(148, 163, 184, 0.22);
        min-height: 28px;
        border-radius: 2px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: rgba(148, 163, 184, 0.42);
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
        background: transparent;
        height: 0px;
    }}
    QScrollBar:horizontal {{
        height: 0px;
    }}

    QLineEdit {{
        background-color: {BG_INPUT};
        color: {TEXT_PRIMARY};
        border: 1px solid {BORDER_SUBTLE};
        border-radius: 8px;
        padding: 0px 10px;
        font-size: 12px;
    }}
    QLineEdit:hover {{
        background-color: {BG_INPUT_HOVER};
        border: 1px solid {BORDER_HOVER};
    }}
    QLineEdit:focus {{
        background-color: #10141F;
        border: 1px solid {BORDER_FOCUS};
    }}
    QLineEdit[invalid="true"] {{
        background-color: {BG_INPUT_ERR};
        border: 1px solid {BORDER_ERROR};
    }}
    QLineEdit:disabled {{
        background-color: rgba(12, 14, 20, 0.55);
        color: #5E677A;
        border: 1px dashed rgba(255, 255, 255, 0.09);
    }}
    QLineEdit[mono="true"] {{
        font-family: "{mono_font}";
        font-size: 11.5px;
    }}

    QComboBox {{
        background-color: {BG_INPUT};
        color: {TEXT_PRIMARY};
        border: 1px solid {BORDER_SUBTLE};
        border-radius: 8px;
        padding: 0px 30px 0px 10px;
        font-size: 12px;
    }}
    QComboBox:hover {{
        background-color: {BG_INPUT_HOVER};
        border: 1px solid {BORDER_HOVER};
    }}
    QComboBox:focus, QComboBox:on {{
        border: 1px solid {BORDER_FOCUS};
    }}
    QComboBox::drop-down {{
        border: none;
        width: 26px;
        background: transparent;
    }}
    QComboBox::down-arrow {{
        image: none;
        width: 0px;
        height: 0px;
    }}
    QComboBox QAbstractItemView {{
        background-color: #141720;
        color: {TEXT_PRIMARY};
        border: 1px solid #2D3344;
        border-radius: 8px;
        padding: 4px;
        outline: 0px;
        selection-background-color: #2563EB;
        selection-color: #FFFFFF;
    }}
    QComboBox QAbstractItemView::item {{
        height: 27px;
        padding: 0px 8px;
        border-radius: 5px;
    }}

    QSpinBox {{
        background-color: {BG_INPUT};
        color: {TEXT_PRIMARY};
        border: 1px solid {BORDER_SUBTLE};
        border-radius: 7px;
        padding: 2px 6px;
        font-family: "{mono_font}";
        font-size: 12px;
    }}
    QSpinBox:focus {{
        border: 1px solid {BORDER_FOCUS};
    }}
    QSpinBox::up-button, QSpinBox::down-button {{
        width: 16px;
        border: none;
        background: transparent;
    }}

    QCalendarWidget QWidget {{
        background-color: #12151E;
        color: {TEXT_PRIMARY};
    }}
    QCalendarWidget QWidget#qt_calendar_navigationbar {{
        background-color: #181C28;
        border-bottom: 1px solid #252B3B;
        padding: 4px;
    }}
    QCalendarWidget QToolButton {{
        color: {TEXT_PRIMARY};
        background-color: transparent;
        border: none;
        border-radius: 6px;
        padding: 4px 8px;
        font-weight: 600;
        font-size: 11.5px;
    }}
    QCalendarWidget QToolButton:hover {{
        background-color: rgba(255, 255, 255, 0.08);
    }}
    QCalendarWidget QMenu {{
        background-color: #161A25;
        color: {TEXT_PRIMARY};
        border: 1px solid #2B3245;
    }}
    QCalendarWidget QAbstractItemView:enabled {{
        background-color: #10131B;
        color: {TEXT_PRIMARY};
        selection-background-color: #2563EB;
        selection-color: #FFFFFF;
        outline: 0px;
        font-size: 11px;
    }}
    QCalendarWidget QAbstractItemView:disabled {{
        color: #454D5E;
    }}

    QTextEdit#ActivityLog {{
        background-color: rgba(9, 10, 15, 0.78);
        color: {TEXT_PRIMARY};
        border: 1px solid rgba(255, 255, 255, 0.06);
        border-radius: 8px;
        padding: 6px 8px;
        font-family: "{mono_font}";
        font-size: 11px;
    }}
    """
