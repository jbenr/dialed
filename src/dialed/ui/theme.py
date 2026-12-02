"""Colours and style sheets."""

from __future__ import annotations

BACKGROUND = "#0b0c11"
SIDEBAR = "#0e0f15"
SURFACE = "#13151d"
SURFACE_RAISED = "#1a1d27"
LINE = "#1f2230"
TEXT = "#d9dbe6"
TEXT_SOFT = "#8b90a5"
TEXT_FAINT = "#5d6278"
ACCENT = "#8087e0"
ACCENT_DIM = "#3b3f72"
WARNING = "#d8a56b"


def menu_style() -> str:
    return f"""
    QMenu {{
        background: {SURFACE}; color: {TEXT}; border: 1px solid {LINE};
        padding: 6px; font-family: "Segoe UI Variable Text", "Segoe UI"; font-size: 9.5pt;
    }}
    QMenu::item {{ padding: 6px 26px 6px 24px; border-radius: 5px; }}
    QMenu::item:selected {{ background: {SURFACE_RAISED}; }}
    QMenu::item:disabled {{ color: {TEXT_FAINT}; }}
    QMenu::separator {{ height: 1px; background: {LINE}; margin: 5px 8px; }}
    QMenu::indicator {{ width: 6px; height: 6px; left: 9px; border-radius: 3px; }}
    QMenu::indicator:checked {{ background: {ACCENT}; }}
    """


def settings_style() -> str:
    return f"""
    * {{ font-family: "Segoe UI Variable Text", "Segoe UI"; font-size: 9.5pt; color: {TEXT}; }}
    QWidget#window {{ background: {BACKGROUND}; }}
    QWidget#sidebar {{ background: {SIDEBAR}; }}
    QLabel#wordmark {{ font-family: "Segoe UI Variable Display", "Segoe UI"; font-size: 13pt;
        font-weight: 300; letter-spacing: 1px; color: {TEXT}; }}
    QLabel#status {{ color: {TEXT_FAINT}; font-size: 8.5pt; }}
    QLabel#pageTitle {{ font-family: "Segoe UI Variable Display", "Segoe UI"; font-size: 17pt;
        font-weight: 300; }}
    QLabel#hint {{ color: {TEXT_SOFT}; font-size: 8.5pt; }}
    QLabel#value {{ color: {TEXT_SOFT}; }}
    QLabel#warning {{ color: {WARNING}; font-size: 8.5pt; }}
    QPushButton#nav {{ text-align: left; padding: 9px 14px; border: none; border-radius: 7px;
        color: {TEXT_SOFT}; background: transparent; }}
    QPushButton#nav:hover {{ color: {TEXT}; background: {SURFACE}; }}
    QPushButton#nav:checked {{ color: {TEXT}; background: {SURFACE_RAISED}; }}
    QPushButton#nav:focus {{ outline: none; border: 1px solid {ACCENT_DIM}; padding: 8px 13px; }}
    QPushButton#action {{ padding: 7px 16px; border: 1px solid {LINE}; border-radius: 7px;
        background: {SURFACE}; color: {TEXT_SOFT}; }}
    QPushButton#action:hover {{ color: {TEXT}; background: {SURFACE_RAISED}; }}
    QPushButton#action:focus {{ border-color: {ACCENT}; }}
    QPushButton#action:disabled {{ color: {TEXT_FAINT}; }}
    QPushButton#hotkey {{ padding: 7px 14px; border: 1px solid {LINE}; border-radius: 7px;
        background: {SURFACE}; min-width: 150px; }}
    QPushButton#hotkey:hover {{ background: {SURFACE_RAISED}; }}
    QPushButton#hotkey:focus {{ border-color: {ACCENT}; }}
    QPushButton#hotkey:checked {{ border-color: {ACCENT}; color: {TEXT_SOFT}; }}
    QComboBox {{ padding: 6px 12px; border: 1px solid {LINE}; border-radius: 7px;
        background: {SURFACE}; min-width: 150px; }}
    QComboBox:hover {{ background: {SURFACE_RAISED}; }}
    QComboBox:focus {{ border-color: {ACCENT}; }}
    QComboBox::drop-down {{ border: none; width: 26px; }}
    QComboBox::down-arrow {{ image: none; }}
    QComboBox QAbstractItemView {{ background: {SURFACE}; border: 1px solid {LINE};
        selection-background-color: {SURFACE_RAISED}; selection-color: {TEXT};
        outline: none; padding: 4px; }}
    QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
    QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px; }}
    QScrollBar::handle:vertical {{ background: {LINE}; border-radius: 3px; min-height: 30px; }}
    QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page
        {{ background: none; height: 0; }}
    QToolTip {{ background: {SURFACE_RAISED}; color: {TEXT}; border: 1px solid {LINE};
        padding: 5px 8px; }}
    """
