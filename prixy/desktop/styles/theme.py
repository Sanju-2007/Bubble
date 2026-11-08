"""Modern macOS Dark Acrylic Theme and Stylesheet for Prixy."""

from __future__ import annotations

# Color Palette
BG_DARK = "#0D1117"
BG_CARD = "#161B22"
BG_CARD_HOVER = "#21262D"
BORDER_SUBTLE = "#30363D"
BORDER_FOCUS = "#58A6FF"

ACCENT_CYAN = "#00E5FF"
ACCENT_PURPLE = "#8B5CF6"
ACCENT_GREEN = "#10B981"
ACCENT_RED = "#EF4444"
ACCENT_YELLOW = "#F59E0B"

TEXT_PRIMARY = "#F0F6FC"
TEXT_SECONDARY = "#8B949E"
TEXT_MUTED = "#6E7681"

QSS_MAIN_WINDOW = f"""
QMainWindow {{
    background-color: transparent;
}}

QWidget#CentralContainer {{
    background-color: rgba(13, 17, 23, 0.92);
    border: 1px solid rgba(88, 166, 255, 0.25);
    border-radius: 20px;
}}

QLabel {{
    color: {TEXT_PRIMARY};
    font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", "Segoe UI", Roboto, sans-serif;
}}

QLineEdit {{
    background-color: {BG_CARD};
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER_SUBTLE};
    border-radius: 12px;
    padding: 8px 14px;
    font-size: 14px;
}}

QLineEdit:focus {{
    border: 1px solid {ACCENT_CYAN};
    background-color: rgba(22, 27, 34, 0.95);
}}

QPushButton {{
    background-color: {BG_CARD};
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER_SUBTLE};
    border-radius: 10px;
    padding: 6px 14px;
    font-weight: 500;
}}

QPushButton:hover {{
    background-color: {BG_CARD_HOVER};
    border-color: {ACCENT_CYAN};
}}

QPushButton:pressed {{
    background-color: #2D333B;
}}

QPushButton#PrimaryButton {{
    background-color: {ACCENT_CYAN};
    color: #000000;
    font-weight: 600;
    border: none;
}}

QPushButton#PrimaryButton:hover {{
    background-color: #33ECFF;
}}

QPushButton#DangerButton {{
    background-color: rgba(239, 68, 68, 0.15);
    color: {ACCENT_RED};
    border: 1px solid rgba(239, 68, 68, 0.4);
}}

QPushButton#DangerButton:hover {{
    background-color: rgba(239, 68, 68, 0.25);
}}

QScrollArea {{
    background-color: transparent;
    border: none;
}}

QScrollBar:vertical {{
    border: none;
    background: transparent;
    width: 6px;
    margin: 0px;
}}

QScrollBar::handle:vertical {{
    background: {BORDER_SUBTLE};
    min-height: 20px;
    border-radius: 3px;
}}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}
"""

