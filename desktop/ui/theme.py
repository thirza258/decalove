"""Colours and the application style sheet, normal and high contrast."""

from __future__ import annotations

NORMAL = {
    "bg": "#1d1b26", "panel": "#272433", "panel2": "#312d40", "text": "#ece8f4", "muted": "#a59fb8",
    "accent": "#e05a72", "accent_text": "#ffffff", "border": "#3d3850", "danger": "#d9534f", "ok": "#4bb3a0",
    "dialogue": "rgba(20, 18, 28, 225)",
}
HIGH_CONTRAST = {
    "bg": "#000000", "panel": "#000000", "panel2": "#111111", "text": "#ffffff", "muted": "#e0e0e0",
    "accent": "#ffd400", "accent_text": "#000000", "border": "#ffffff", "danger": "#ff6b6b", "ok": "#7CFC00",
    "dialogue": "rgba(0, 0, 0, 245)",
}


def palette(high_contrast: bool) -> dict[str, str]:
    return HIGH_CONTRAST if high_contrast else NORMAL


def stylesheet(high_contrast: bool, font_size: int) -> str:
    c = palette(high_contrast)
    return f"""
    QWidget {{ background: {c['bg']}; color: {c['text']}; font-size: {font_size}px; }}
    QFrame#panel, QGroupBox, QTabWidget::pane {{ background: {c['panel']}; border: 1px solid {c['border']};
        border-radius: 8px; }}
    QGroupBox {{ margin-top: 14px; padding: 10px; }}
    QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px; color: {c['muted']}; }}
    QLabel#muted {{ color: {c['muted']}; }}
    QLabel#title {{ font-size: {font_size + 9}px; font-weight: 600; }}
    QLabel#banner {{ background: {c['danger']}; color: #ffffff; padding: 8px; border-radius: 6px; }}
    QLabel#privacy_local {{ color: {c['ok']}; font-weight: 600; }}
    QLabel#privacy_cloud {{ color: {c['accent']}; font-weight: 600; }}
    QPushButton {{ background: {c['panel2']}; border: 1px solid {c['border']}; border-radius: 6px;
        padding: 6px 12px; }}
    QPushButton:hover, QPushButton:focus {{ border-color: {c['accent']}; }}
    QPushButton:disabled {{ color: {c['muted']}; }}
    QPushButton#primary {{ background: {c['accent']}; color: {c['accent_text']}; border: none; font-weight: 600; }}
    QPushButton#danger {{ color: {c['danger']}; }}
    QPushButton#choice {{ background: {c['dialogue']}; text-align: left; padding: 10px 16px;
        border: 1px solid {c['border']}; }}
    QPushButton#choice:hover, QPushButton#choice:focus {{ border: 2px solid {c['accent']}; }}
    QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit, QTextBrowser, QListWidget, QTableWidget {{
        background: {c['panel2']}; border: 1px solid {c['border']}; border-radius: 6px; padding: 4px; }}
    QListWidget::item {{ padding: 6px; }}
    QListWidget::item:selected, QTableWidget::item:selected {{ background: {c['accent']}; color: {c['accent_text']}; }}
    QListWidget#nav {{ background: {c['panel']}; border: none; }}
    QFrame#dialogue {{ background: {c['dialogue']}; border: 1px solid {c['border']}; border-radius: 10px; }}
    QLabel#speaker {{ color: {c['accent']}; font-weight: 700; font-size: {font_size + 2}px; background: transparent; }}
    QLabel#line {{ background: transparent; font-size: {font_size + 2}px; }}
    QTabBar::tab {{ background: {c['panel2']}; padding: 6px 12px; border: 1px solid {c['border']}; }}
    QTabBar::tab:selected {{ background: {c['accent']}; color: {c['accent_text']}; }}
    """
