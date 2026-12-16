from __future__ import annotations
"""
Centralised theme management for all batoolset-based Qt applications.

Built-in themes:
  "dark"     – Catppuccin Mocha  [default]  (full stylesheet)
  "white"    – Catppuccin Latte             (full stylesheet)
  "graphite" – grey dark, PyFigures' look   (Fusion + palette only)
  "warm"     – cream paper and brown ink    (Fusion + palette only)
  "default"  – the platform's own look

Public API
----------
apply_theme(app, name, *, font_size=None, window_fixes=True)
    Apply a theme to a QApplication.  Pass font_size (px) to also set the
    application font; omit to leave the font unchanged.  On Windows it also
    installs batoolset.window_fixes (title bars follow the theme; windows keep
    the right scale between screens with different scaling).

current_theme() -> str
    Return the name of the currently active theme.

painter_colors() -> dict
    Colour-token dict for the active theme.  Use this in QPainter-based
    widgets that QSS cannot reach.

load_theme(settings_path=None, default='dark') -> str
    Read the saved theme from a JSON file.  If settings_path is None the
    call returns default without touching the filesystem.

save_theme(name, settings_path=None) -> None
    Persist the theme name to a JSON file.  No-op when settings_path is None.

tokens(palette=None) -> dict
    Semantic colours (window, base, text, muted, border, accent...) read from
    a QPalette, whatever set it.  Widgets hosted by several applications (the
    qtpy_ai_sidecar chat panel) use them to match the host's theme.

is_dark(palette=None), detect_system_theme(), mix(a, b, t), contrast(a, b)
    Small helpers for the same purpose.

follow_system_theme(app, dark='dark', light='default') -> SystemThemeFollower
    Follow the OS light/dark mode (also on Qt 6.4, which cannot report it):
    applies the matching theme now and on every change, emits changed(dark).

Every new Qt application uses this module for its theme rather than its own
stylesheet or palette code, so the apps and the widgets they host match.

Typical usage in an application
---------------------------------
    import os
    from batoolset.theme import apply_theme, load_theme, save_theme, current_theme

    _SETTINGS = os.path.join(os.path.dirname(__file__), 'settings.json')

    # On startup:
    t = load_theme(_SETTINGS)
    apply_theme(app, t)

    # When the user picks a theme:
    apply_theme(app, 'dark')
    save_theme('dark', _SETTINGS)
"""

import json
import os
import subprocess
import sys

from qtpy.QtCore    import QObject, Qt, QTimer, Signal
from qtpy.QtGui     import QColor, QFont, QGuiApplication, QPainter, QPainterPath, QPalette
from qtpy.QtWidgets import QApplication, QProxyStyle, QStyle

# ---------------------------------------------------------------------------
# Proxy style – draws visible filled-triangle arrows for QSpinBox / QComboBox
#
# When QSS sets background-color on QSpinBox, Fusion hands full sub-control
# ownership to the stylesheet engine and the native arrows vanish unless an
# image: rule is provided.  We intercept all four PE_IndicatorArrow* primitives
# and paint filled triangles in the palette's ButtonText colour, which tracks
# theme changes automatically.
# ---------------------------------------------------------------------------

class _FusionArrowFix(QProxyStyle):
    _ARROW_ELEMENTS = frozenset({
        QStyle.PrimitiveElement.PE_IndicatorArrowUp,
        QStyle.PrimitiveElement.PE_IndicatorArrowDown,
        QStyle.PrimitiveElement.PE_IndicatorArrowLeft,
        QStyle.PrimitiveElement.PE_IndicatorArrowRight,
    })

    def drawPrimitive(self, element, option, painter, widget=None):
        if element not in self._ARROW_ELEMENTS:
            super().drawPrimitive(element, option, painter, widget)
            return
        color = QApplication.instance().palette().color(QPalette.ColorRole.ButtonText)
        r    = option.rect
        cx   = r.center().x()
        cy   = r.center().y()
        half = max(3, min(r.width(), r.height()) // 4)
        path = QPainterPath()
        PE   = QStyle.PrimitiveElement
        if element == PE.PE_IndicatorArrowUp:
            path.moveTo(cx,        cy - half)
            path.lineTo(cx - half, cy + half)
            path.lineTo(cx + half, cy + half)
        elif element == PE.PE_IndicatorArrowDown:
            path.moveTo(cx,        cy + half)
            path.lineTo(cx - half, cy - half)
            path.lineTo(cx + half, cy - half)
        elif element == PE.PE_IndicatorArrowLeft:
            path.moveTo(cx - half, cy)
            path.lineTo(cx + half, cy - half)
            path.lineTo(cx + half, cy + half)
        else:
            path.moveTo(cx + half, cy)
            path.lineTo(cx - half, cy - half)
            path.lineTo(cx - half, cy + half)
        path.closeSubpath()
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawPath(path)
        painter.restore()


# Kept alive at module level so GC does not destroy it after setStyle()
# transfers C++ ownership.
_proxy_style: _FusionArrowFix | None = None
_active: str = "default"
# Original palette/style captured before the first theme change so 'default'
# can restore the platform appearance.
_original_palette: QPalette | None = None
_original_style_name: str | None = None

# ---------------------------------------------------------------------------
# WHITE — Catppuccin Latte
# ---------------------------------------------------------------------------

WHITE_QSS = """
QWidget {
    background-color: #eff1f5;
    color: #4c4f69;
    font-size: 13px;
}
QMainWindow, QDialog { background-color: #eff1f5; }
QFrame { background-color: #eff1f5; border: none; }
QSplitter::handle { background-color: #ccd0da; }

QMenuBar {
    background-color: #e6e9ef;
    color: #4c4f69;
    border-bottom: 1px solid #ccd0da;
}
QMenuBar::item:selected { background-color: #ccd0da; }
QMenu {
    background-color: #eff1f5;
    border: 1px solid #bcc0cc;
    color: #4c4f69;
}
QMenu::item:selected { background-color: #ccd0da; }
QMenu::separator { height: 1px; background: #bcc0cc; margin: 2px 8px; }

QToolBar {
    background-color: #e6e9ef;
    border-bottom: 1px solid #ccd0da;
    spacing: 3px;
    padding: 2px 4px;
}
QToolBar::separator { background-color: #bcc0cc; width: 1px; margin: 3px 4px; }

QPushButton {
    background-color: #ccd0da;
    color: #4c4f69;
    border: 1px solid #bcc0cc;
    border-radius: 4px;
    padding: 3px 10px;
}
QPushButton:hover   { background-color: #bcc0cc; border-color: #acb0be; }
QPushButton:pressed { background-color: #acb0be; }
QPushButton:checked { background-color: #1e66f5; color: #eff1f5; border-color: #1e66f5; }
QPushButton:disabled { background-color: #dce0e8; color: #9ca0b0; border-color: #ccd0da; }

QLineEdit, QTextEdit, QPlainTextEdit {
    background-color: #ffffff;
    color: #4c4f69;
    border: 1px solid #bcc0cc;
    border-radius: 4px;
    padding: 2px 6px;
    selection-background-color: #1e66f5;
    selection-color: #ffffff;
}
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus { border-color: #1e66f5; }
QLineEdit:read-only { background-color: #eff1f5; color: #9ca0b0; }

/* SpinBox / date-time: styled only via the palette so Fusion renders
   up/down buttons and arrows natively.  Only font-size is set here. */
QSpinBox, QDoubleSpinBox, QDateEdit, QTimeEdit, QDateTimeEdit { font-size: 13px; }

QComboBox {
    background-color: #ffffff;
    color: #4c4f69;
    border: 1px solid #bcc0cc;
    border-radius: 4px;
    padding: 2px 6px;
}
QComboBox:focus { border-color: #1e66f5; }
QComboBox::drop-down { border: none; width: 20px; }
QComboBox QAbstractItemView {
    background-color: #ffffff;
    color: #4c4f69;
    selection-background-color: #ccd0da;
    border: 1px solid #bcc0cc;
}

QLabel { background: transparent; color: #4c4f69; }

QCheckBox { color: #4c4f69; spacing: 6px; }
QCheckBox::indicator {
    width: 14px; height: 14px;
    border: 1px solid #bcc0cc;
    border-radius: 3px;
    background-color: #ffffff;
}
QCheckBox::indicator:checked { background-color: #1e66f5; border-color: #1e66f5; }

QListWidget, QTreeWidget, QListView, QTreeView {
    background-color: #ffffff;
    color: #4c4f69;
    border: 1px solid #ccd0da;
    border-radius: 4px;
    alternate-background-color: #eff1f5;
    outline: none;
}
QListWidget::item, QTreeWidget::item { padding: 3px 6px; }
QListWidget::item:selected, QTreeWidget::item:selected {
    background-color: #ccd0da; color: #1e66f5;
}
QListWidget::item:hover, QTreeWidget::item:hover { background-color: #e6e9ef; }

QTableWidget, QTableView {
    background-color: #ffffff;
    color: #4c4f69;
    gridline-color: #ccd0da;
    border: 1px solid #ccd0da;
    alternate-background-color: #eff1f5;
    outline: none;
}
QTableWidget::item:selected, QTableView::item:selected {
    background-color: #ccd0da; color: #1e66f5;
}
QHeaderView::section {
    background-color: #e6e9ef;
    color: #5c5f77;
    border: none;
    border-right: 1px solid #ccd0da;
    border-bottom: 1px solid #ccd0da;
    padding: 4px 8px;
    font-weight: 600;
}
QHeaderView::section:checked { background-color: #ccd0da; }

QScrollBar:vertical { background: #e6e9ef; width: 10px; margin: 0; }
QScrollBar::handle:vertical { background: #bcc0cc; border-radius: 5px; min-height: 20px; }
QScrollBar::handle:vertical:hover { background: #acb0be; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar:horizontal { background: #e6e9ef; height: 10px; margin: 0; }
QScrollBar::handle:horizontal { background: #bcc0cc; border-radius: 5px; min-width: 20px; }
QScrollBar::handle:horizontal:hover { background: #acb0be; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }

QTabWidget::pane { border: 1px solid #ccd0da; background-color: #eff1f5; }
QTabBar::tab {
    background-color: #e6e9ef; color: #6c6f85;
    border: 1px solid #ccd0da; border-bottom: none;
    padding: 5px 14px;
    border-top-left-radius: 4px; border-top-right-radius: 4px;
}
QTabBar::tab:selected { background-color: #eff1f5; color: #4c4f69; border-bottom: 2px solid #1e66f5; }
QTabBar::tab:hover:!selected { background-color: #dce0e8; }

QDockWidget { color: #4c4f69; titlebar-close-icon: none; }
QDockWidget::title {
    background-color: #e6e9ef; color: #4c4f69;
    padding: 4px 8px; border-bottom: 1px solid #ccd0da;
}

QGroupBox {
    border: 1px solid #ccd0da; border-radius: 4px;
    margin-top: 12px; color: #6c6f85;
}
QGroupBox::title { subcontrol-origin: margin; subcontrol-position: top left; padding: 0 4px; left: 10px; }

QStatusBar { background-color: #e6e9ef; color: #5c5f77; border-top: 1px solid #ccd0da; }
QStatusBar::item { border: none; }

QProgressDialog { background-color: #eff1f5; color: #4c4f69; }
QProgressBar {
    background-color: #dce0e8; border: 1px solid #bcc0cc;
    border-radius: 4px; text-align: center; color: #4c4f69; height: 14px;
}
QProgressBar::chunk { background-color: #1e66f5; border-radius: 4px; }

QScrollArea { border: none; background-color: transparent; }
QScrollArea > QWidget > QWidget { background-color: transparent; }
QMessageBox { background-color: #eff1f5; }
"""

# ---------------------------------------------------------------------------
# DARK — Catppuccin Mocha
# ---------------------------------------------------------------------------

DARK_QSS = """
QWidget {
    background-color: #1e1e2e;
    color: #cdd6f4;
    font-size: 13px;
}
QMainWindow, QDialog { background-color: #1e1e2e; }
QFrame { background-color: #1e1e2e; border: none; }
QSplitter::handle { background-color: #313244; }

QMenuBar {
    background-color: #181825;
    color: #cdd6f4;
    border-bottom: 1px solid #313244;
}
QMenuBar::item:selected { background-color: #313244; }
QMenu {
    background-color: #1e1e2e;
    border: 1px solid #45475a;
    color: #cdd6f4;
}
QMenu::item:selected { background-color: #313244; }
QMenu::separator { height: 1px; background: #45475a; margin: 2px 8px; }

QToolBar {
    background-color: #181825;
    border-bottom: 1px solid #313244;
    spacing: 3px;
    padding: 2px 4px;
}
QToolBar::separator { background-color: #45475a; width: 1px; margin: 3px 4px; }

QPushButton {
    background-color: #313244;
    color: #cdd6f4;
    border: 1px solid #45475a;
    border-radius: 4px;
    padding: 3px 10px;
}
QPushButton:hover   { background-color: #45475a; border-color: #585b70; }
QPushButton:pressed { background-color: #585b70; }
QPushButton:checked { background-color: #89b4fa; color: #1e1e2e; border-color: #89b4fa; }
QPushButton:disabled { background-color: #27273a; color: #6c7086; border-color: #313244; }

QLineEdit, QTextEdit, QPlainTextEdit {
    background-color: #181825;
    color: #cdd6f4;
    border: 1px solid #45475a;
    border-radius: 4px;
    padding: 2px 6px;
    selection-background-color: #89b4fa;
    selection-color: #1e1e2e;
}
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus { border-color: #89b4fa; }
QLineEdit:read-only { background-color: #1e1e2e; color: #6c7086; }

/* SpinBox / date-time: styled only via the palette so Fusion renders
   up/down buttons and arrows natively. */
QSpinBox, QDoubleSpinBox, QDateEdit, QTimeEdit, QDateTimeEdit { font-size: 13px; }

QComboBox {
    background-color: #181825;
    color: #cdd6f4;
    border: 1px solid #45475a;
    border-radius: 4px;
    padding: 2px 6px;
}
QComboBox:focus { border-color: #89b4fa; }
QComboBox::drop-down { border: none; width: 20px; }
QComboBox QAbstractItemView {
    background-color: #181825;
    color: #cdd6f4;
    selection-background-color: #313244;
    border: 1px solid #45475a;
}

QLabel { background: transparent; color: #cdd6f4; }

QCheckBox { color: #cdd6f4; spacing: 6px; }
QCheckBox::indicator {
    width: 14px; height: 14px;
    border: 1px solid #45475a;
    border-radius: 3px;
    background-color: #181825;
}
QCheckBox::indicator:checked { background-color: #89b4fa; border-color: #89b4fa; }

QListWidget, QTreeWidget, QListView, QTreeView {
    background-color: #181825;
    color: #cdd6f4;
    border: 1px solid #313244;
    border-radius: 4px;
    alternate-background-color: #1e1e2e;
    outline: none;
}
QListWidget::item, QTreeWidget::item { padding: 3px 6px; }
QListWidget::item:selected, QTreeWidget::item:selected {
    background-color: #313244; color: #89b4fa;
}
QListWidget::item:hover, QTreeWidget::item:hover { background-color: #27273a; }

QTableWidget, QTableView {
    background-color: #181825;
    color: #cdd6f4;
    gridline-color: #313244;
    border: 1px solid #313244;
    alternate-background-color: #1e1e2e;
    outline: none;
}
QTableWidget::item:selected, QTableView::item:selected {
    background-color: #313244; color: #89b4fa;
}
QHeaderView::section {
    background-color: #1e1e2e;
    color: #a6adc8;
    border: none;
    border-right: 1px solid #313244;
    border-bottom: 1px solid #313244;
    padding: 4px 8px;
    font-weight: 600;
}
QHeaderView::section:checked { background-color: #313244; }

QScrollBar:vertical { background: #181825; width: 10px; margin: 0; }
QScrollBar::handle:vertical { background: #45475a; border-radius: 5px; min-height: 20px; }
QScrollBar::handle:vertical:hover { background: #585b70; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar:horizontal { background: #181825; height: 10px; margin: 0; }
QScrollBar::handle:horizontal { background: #45475a; border-radius: 5px; min-width: 20px; }
QScrollBar::handle:horizontal:hover { background: #585b70; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }

QTabWidget::pane { border: 1px solid #313244; background-color: #1e1e2e; }
QTabBar::tab {
    background-color: #181825; color: #a6adc8;
    border: 1px solid #313244; border-bottom: none;
    padding: 5px 14px;
    border-top-left-radius: 4px; border-top-right-radius: 4px;
}
QTabBar::tab:selected { background-color: #1e1e2e; color: #cdd6f4; border-bottom: 2px solid #89b4fa; }
QTabBar::tab:hover:!selected { background-color: #27273a; }

QDockWidget { color: #cdd6f4; titlebar-close-icon: none; }
QDockWidget::title {
    background-color: #181825; color: #cdd6f4;
    padding: 4px 8px; border-bottom: 1px solid #313244;
}

QGroupBox {
    border: 1px solid #313244; border-radius: 4px;
    margin-top: 12px; color: #a6adc8;
}
QGroupBox::title { subcontrol-origin: margin; subcontrol-position: top left; padding: 0 4px; left: 10px; }

QStatusBar { background-color: #181825; color: #a6adc8; border-top: 1px solid #313244; }
QStatusBar::item { border: none; }

QProgressDialog { background-color: #1e1e2e; color: #cdd6f4; }
QProgressBar {
    background-color: #181825; border: 1px solid #45475a;
    border-radius: 4px; text-align: center; color: #cdd6f4; height: 14px;
}
QProgressBar::chunk { background-color: #89b4fa; border-radius: 4px; }

QScrollArea { border: none; background-color: transparent; }
QScrollArea > QWidget > QWidget { background-color: transparent; }
QMessageBox { background-color: #1e1e2e; }
"""

# ---------------------------------------------------------------------------
# Painter colour tokens
# For QPainter-based widgets that QSS cannot reach (canvas, ruler, etc.)
# ---------------------------------------------------------------------------

_DARK_COLORS: dict = {
    "bg":             "#1e1e2e",
    "bg_empty":       "#1e1e2e",
    "empty_text":     "#888888",
    "backbone":       "#cccccc",
    "tick_minor":     "#555555",
    "tick_major":     "#888888",
    "tick_label":     "#999999",
    "title":          "#eeeeee",
    "ruler_line":     "#555555",
    "ruler_tick":     "#888888",
    "ruler_label":    "#999999",
    "sel_outline":    "#ffffff",
    "feat_label_sel": "#ffffff",
    "seq_row_bg":     "#181825",
    "seq_text":       "#cdd6f4",
}

_WHITE_COLORS: dict = {
    "bg":             "#eff1f5",
    "bg_empty":       "#eff1f5",
    "empty_text":     "#9ca0b0",
    "backbone":       "#4c4f69",
    "tick_minor":     "#bcc0cc",
    "tick_major":     "#9ca0b0",
    "tick_label":     "#6c6f85",
    "title":          "#4c4f69",
    "ruler_line":     "#bcc0cc",
    "ruler_tick":     "#9ca0b0",
    "ruler_label":    "#6c6f85",
    "sel_outline":    "#313244",
    "feat_label_sel": "#1e1e2e",
    "seq_row_bg":     "#ffffff",
    "seq_text":       "#4c4f69",
}

# ---------------------------------------------------------------------------
# Palette themes: Fusion + a QPalette, no big stylesheet (only the tooltip).
# Widgets keep their own small stylesheets, so these suit applications with
# many custom widgets (PyFigures). Role name -> colour; 'Disabled' holds the
# disabled text colour.
# ---------------------------------------------------------------------------

PALETTE_THEMES: dict = {
    # PyFigures' grey dark theme.
    'graphite': dict(
        Window='#2d2d2d', WindowText='#dcdcdc', Base='#1e1e1e', AlternateBase='#373737',
        ToolTipBase='#282828', ToolTipText='#dcdcdc', Text='#dcdcdc', Button='#373737',
        ButtonText='#dcdcdc', BrightText='#ff5050', Link='#5096ff', Highlight='#2a64be',
        HighlightedText='#ffffff', PlaceholderText='#969696', Light='#4a4a4a',
        Midlight='#404040', Dark='#323232', Mid='#1e1e1e', Shadow='#000000',
        Disabled='#787878'),
    # Cream paper and brown ink: the chat panel's first look, for a whole application.
    'warm': dict(
        Window='#f6efe5', WindowText='#3f342b', Base='#fffdf9', AlternateBase='#f4ece1',
        ToolTipBase='#fffdf9', ToolTipText='#3f342b', Text='#3f342b', Button='#efe4d6',
        ButtonText='#3f342b', BrightText='#b3261e', Link='#8f5530', Highlight='#9c5f38',
        HighlightedText='#ffffff', PlaceholderText='#8a7a6a', Light='#fffdf9',
        Midlight='#f4ece1', Dark='#ddd0bd', Mid='#c9b8a3', Shadow='#6b5a48',
        Disabled='#a39584'),
    # White surfaces, near-black text and one clear blue: DudeMail's light look (from
    # DudeMail, 2026-12-16), close to a web mail client's.
    'paper': dict(
        Window='#ffffff', WindowText='#202124', Base='#ffffff', AlternateBase='#f2f6fc',
        ToolTipBase='#ffffff', ToolTipText='#202124', Text='#202124', Button='#f6f8fc',
        ButtonText='#202124', BrightText='#d93025', Link='#1a73e8', Highlight='#1a73e8',
        HighlightedText='#ffffff', PlaceholderText='#5f6368', Light='#ffffff',
        Midlight='#f6f8fc', Dark='#c4c7cc', Mid='#e0e3e7', Shadow='#5f6368',
        Disabled='#9aa0a6'),
    # Its dark twin: near-black surfaces, soft pastel accents with dark text on them (a
    # saturated blue on black is hard to read), DudeMail's dark look.
    'night': dict(
        Window='#202124', WindowText='#e8eaed', Base='#202124', AlternateBase='#28292c',
        ToolTipBase='#202124', ToolTipText='#e8eaed', Text='#e8eaed', Button='#171717',
        ButtonText='#e8eaed', BrightText='#f28b82', Link='#8ab4f8', Highlight='#8ab4f8',
        HighlightedText='#202124', PlaceholderText='#9aa0a6', Light='#3c4043',
        Midlight='#33353a', Dark='#171717', Mid='#3c4043', Shadow='#000000',
        Disabled='#80868b'),
}

_TOOLTIP_QSS = 'QToolTip {{ color: {fg}; background-color: {bg}; border: 1px solid {border}; }}'

# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def current_theme() -> str:
    """Return the name of the currently active theme ('dark' or 'white')."""
    return _active


def painter_colors() -> dict:
    """Return the colour-token dict for the active theme.

    Use these values in QPainter-based widgets that cannot be reached by QSS.
    Falls back to white palette tokens for the 'default' theme.
    """
    if _active == "dark" or (_active in PALETTE_THEMES and theme_is_dark(_active)):
        return _DARK_COLORS
    return _WHITE_COLORS


def theme_names() -> tuple:
    """Every name apply_theme knows, besides 'default'."""
    return ('dark', 'white') + tuple(PALETTE_THEMES)


def theme_is_dark(name: str) -> bool:
    """True for the dark themes ('dark' and the dark palette themes)."""
    name = (name or '').lower()
    if name in PALETTE_THEMES:
        return luminance(PALETTE_THEMES[name]['Window']) < 0.2
    return name == 'dark'


def apply_theme(app: QApplication, name: str, *, font_size: int | None = None,
                window_fixes: bool = True) -> None:
    """Apply a theme to *app*.

    On Windows this also installs, once, batoolset.window_fixes: the title
    bars follow the theme (dark title bar on a dark theme) and windows keep
    the right scale when dragged between screens with different scaling.
    Pass window_fixes=False to leave them out.
    """
    _apply_theme(app, name, font_size=font_size)
    if window_fixes:
        try:
            from batoolset.window_fixes import install_window_fixes, refresh_titlebars
            install_window_fixes(app)
            refresh_titlebars(app)      # a theme with the same palette as before
        except Exception:               # never let a window fix break theming
            import logging
            logging.getLogger(__name__).debug('window fixes not installed', exc_info=True)


def _apply_theme(app: QApplication, name: str, *, font_size: int | None = None) -> None:
    """Apply a theme to *app* (apply_theme without the window fixes).

    Parameters
    ----------
    app:
        The QApplication instance to style.
    name:
        'dark', 'white' (Catppuccin stylesheets), a PALETTE_THEMES name
        ('graphite', 'warm': Fusion + palette only), or 'default'.  'default' restores the platform
        appearance (clears QSS and resets the palette/style to what they were
        before the first call to apply_theme).  Any unrecognised value is
        treated as 'default'.
    font_size:
        If given, set the application-wide font to this pixel size.
        Omit to leave the font unchanged.
    """
    global _active, _proxy_style, _original_palette, _original_style_name

    # Capture the pristine palette/style name on the very first call.
    if _original_palette is None:
        _original_palette = QPalette(app.palette())
    if _original_style_name is None:
        _original_style_name = app.style().objectName()  # e.g. 'windowsvista'

    name_lc = name.lower() if name else 'default'
    _active = name_lc if name_lc in theme_names() else 'default'

    # --- Default: restore platform appearance ---
    if _active == 'default':
        app.setStyleSheet('')
        app.setPalette(_original_palette)
        if _proxy_style is not None:
            app.setStyle(_original_style_name)
            _proxy_style = None     # Qt deleted it: the next theme makes a new one
        return

    # --- Dark / White / palette themes: Fusion + colours ---
    if _proxy_style is None:
        _proxy_style = _FusionArrowFix('Fusion')
        app.setStyle(_proxy_style)

    if font_size is not None:
        f = QFont(app.font())
        f.setPixelSize(font_size)
        app.setFont(f)

    if _active in PALETTE_THEMES:
        colours = PALETTE_THEMES[_active]
        pal = QPalette(_original_palette)
        for role, colour in colours.items():
            if role != 'Disabled':
                pal.setColor(getattr(QPalette.ColorRole, role), QColor(colour))
        for role in (QPalette.ColorRole.WindowText, QPalette.ColorRole.Text,
                     QPalette.ColorRole.ButtonText):
            pal.setColor(QPalette.ColorGroup.Disabled, role, QColor(colours['Disabled']))
        app.setPalette(pal)
        app.setStyleSheet(_TOOLTIP_QSS.format(fg=colours['ToolTipText'], bg=colours['ToolTipBase'],
                                              border=mix(colours['ToolTipText'],
                                                         colours['ToolTipBase'], 0.7)))
        return

    app.setStyleSheet(DARK_QSS if _active == 'dark' else WHITE_QSS)

    pal = QPalette(_original_palette)   # no role left over from the previous theme
    for role, colour in _STYLESHEET_PALETTES[_active].items():
        pal.setColor(getattr(QPalette.ColorRole, role), QColor(colour))
    app.setPalette(pal)


# The palette roles the two stylesheet themes set (their stylesheets draw the rest).
_STYLESHEET_PALETTES = {
    'dark': dict(Window='#1e1e2e', WindowText='#cdd6f4', Base='#181825', AlternateBase='#1e1e2e',
                 Text='#cdd6f4', Button='#313244', ButtonText='#cdd6f4', Mid='#45475a',
                 Dark='#585b70', Highlight='#89b4fa', HighlightedText='#1e1e2e',
                 ToolTipBase='#181825', ToolTipText='#cdd6f4'),
    'white': dict(Window='#eff1f5', WindowText='#4c4f69', Base='#ffffff', AlternateBase='#eff1f5',
                  Text='#4c4f69', Button='#dce0e8', ButtonText='#4c4f69', Mid='#bcc0cc',
                  Dark='#9ca0b0', Highlight='#1e66f5', HighlightedText='#ffffff',
                  ToolTipBase='#ffffff', ToolTipText='#4c4f69'),
}


def theme_colours(name: str) -> dict:
    """The colours of theme *name* as palette roles ('Window', 'Text', 'Highlight'...),
    every theme_names() theme, without applying it: for an application that draws parts
    itself in the theme's colours (DudeMail's mail list). Link, BrightText (errors),
    PlaceholderText and Disabled are filled in for the themes that leave them out.
    Unknown name: KeyError."""
    name = (name or '').lower()
    if name in PALETTE_THEMES:
        colours = dict(PALETTE_THEMES[name])
    elif name in _STYLESHEET_PALETTES:
        colours = dict(_STYLESHEET_PALETTES[name])
    else:
        raise KeyError(f'no theme named {name!r}: one of {", ".join(theme_names())}')
    dark = luminance(colours['Window']) < 0.2
    colours.setdefault('Link', colours['Highlight'])
    colours.setdefault('BrightText', _STATUS[dark]['danger'])
    colours.setdefault('PlaceholderText', mix(colours['Text'], colours['Base'], 0.45))
    colours.setdefault('Disabled', mix(colours['Text'], colours['Base'], 0.6))
    return colours


# ---------------------------------------------------------------------------
# Semantic colour tokens read from a QPalette
#
# The palette is the contract between an application and the widgets it hosts
# (the qtpy_ai_sidecar chat panel above all): whatever theme an application uses
# (apply_theme above, its own palette, or the platform's), it sets the QApplication
# palette, and a hosted widget builds its look from tokens(palette) so it matches.
# An application styled by a stylesheet only should also set the palette roles
# (Window, WindowText, Base, Text, Button, ButtonText, Highlight, HighlightedText).
# ---------------------------------------------------------------------------

def _hex(c: QColor) -> str:
    return QColor(c).name()


def mix(a, b, t: float) -> str:
    """Colour *t* of the way from *a* to *b* (0 = a, 1 = b), as '#rrggbb'."""
    a, b = QColor(a), QColor(b)
    return QColor(round(a.red() + (b.red() - a.red()) * t),
                  round(a.green() + (b.green() - a.green()) * t),
                  round(a.blue() + (b.blue() - a.blue()) * t)).name()


def luminance(colour) -> float:
    """Relative luminance (WCAG), 0 = black, 1 = white."""
    def channel(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    c = QColor(colour)
    return 0.2126 * channel(c.red()) + 0.7152 * channel(c.green()) + 0.0722 * channel(c.blue())


def contrast(a, b) -> float:
    """WCAG contrast ratio between two colours (1 to 21)."""
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def is_dark(palette: QPalette | None = None) -> bool:
    """True when the palette's window colour is dark."""
    if palette is None:
        palette = QApplication.instance().palette()
    return luminance(palette.color(QPalette.ColorRole.Window)) < 0.2


def system_is_dark() -> bool | None:
    """True/False when the OS says it uses dark mode, None when unknown.

    Qt 6.5+ reports the colour scheme itself; older Qt (6.4) does not, so on
    Windows the registry is read and on Linux the GNOME setting.
    """
    try:
        scheme = QGuiApplication.styleHints().colorScheme()
        if scheme == Qt.ColorScheme.Dark:
            return True
        if scheme == Qt.ColorScheme.Light:
            return False
    except AttributeError:
        pass
    if os.name == 'nt':
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r'Software\Microsoft\Windows\CurrentVersion\Themes\Personalize') as key:
                return winreg.QueryValueEx(key, 'AppsUseLightTheme')[0] == 0
        except OSError:
            return None
    if sys.platform.startswith('linux'):
        try:
            out = subprocess.run(['gsettings', 'get', 'org.gnome.desktop.interface', 'color-scheme'],
                                 capture_output=True, text=True, timeout=2).stdout
            if 'dark' in out:
                return True
            if 'default' in out or 'light' in out:
                return False
        except (OSError, subprocess.SubprocessError):
            pass
    return None


def detect_system_theme() -> str:
    """'dark' or 'light' from the OS colour scheme, else from the palette."""
    dark = system_is_dark()
    if dark is not None:
        return 'dark' if dark else 'light'
    app = QApplication.instance()
    return 'dark' if app is not None and is_dark(app.palette()) else 'light'


class SystemThemeFollower(QObject):
    """Applies *dark* or *light* (theme names for apply_theme) to follow the OS.

    Applies the right theme at once and again whenever the OS setting changes:
    on Qt 6.5+ through the colorSchemeChanged signal, before that by looking
    every few seconds. Emits changed(dark) after each switch.
    """

    changed = Signal(bool)

    def __init__(self, app: QApplication, dark: str = 'dark', light: str = 'default',
                 poll_ms: int = 5000):
        super().__init__(app)
        self.app, self.dark_theme, self.light_theme = app, dark, light
        self.dark: bool | None = None
        hints = QGuiApplication.styleHints()
        self.timer = None
        if hasattr(hints, 'colorSchemeChanged'):
            hints.colorSchemeChanged.connect(lambda *_: self.apply())
        elif poll_ms:
            self.timer = QTimer(self)
            self.timer.timeout.connect(self.apply)
            self.timer.start(poll_ms)
        self.apply()

    def is_dark(self) -> bool:
        return is_dark(self.app.palette())

    def apply(self) -> None:
        dark = bool(system_is_dark())
        if dark == self.dark:
            return
        self.dark = dark
        apply_theme(self.app, self.dark_theme if dark else self.light_theme)
        self.changed.emit(self.is_dark())


def follow_system_theme(app: QApplication, dark: str = 'dark',
                        light: str = 'default') -> SystemThemeFollower:
    """Keep *app* in the theme matching the OS light/dark mode (see SystemThemeFollower)."""
    return SystemThemeFollower(app, dark, light)


# Status colours readable on a light and on a dark background.
_STATUS = {
    False: dict(success='#2e7d32', danger='#b3261e', warning='#a15c00', info='#3d7ab8',
                purple='#9a5fb8', danger_bg='#fdecea', flash='#ffe9a8'),
    True: dict(success='#81c995', danger='#f28b82', warning='#fbbc66', info='#8ab4f8',
               purple='#d7aefb', danger_bg='#4a2b2b', flash='#6b5a1e'),
}


def tokens(palette: QPalette | None = None) -> dict:
    """Semantic colours ('#rrggbb') of *palette* (default: the application's).

    window, base, text, muted (secondary text), border, hover, accent (the
    palette's Highlight), on_accent, accent_hover, accent_soft (a pale accent
    surface: the user's bubble), disabled_bg, disabled_text, and status colours
    success, danger, warning, info, purple, danger_bg, flash; dark (bool).
    """
    if palette is None:
        palette = QApplication.instance().palette()
    CR = QPalette.ColorRole
    window = _hex(palette.color(CR.Window))
    base = _hex(palette.color(CR.Base))
    text = _hex(palette.color(CR.WindowText))
    accent = _hex(palette.color(CR.Highlight))
    on_accent = _hex(palette.color(CR.HighlightedText))
    dark = luminance(window) < 0.2
    # a Base equal to Window (some palettes) gives no card surface: lift it a little
    if base == window:
        base = mix(window, '#ffffff', 0.06 if dark else 0.6)
    t = dict(
        dark=dark, window=window, base=base, text=text,
        muted=mix(text, window, 0.4),
        border=mix(text, window, 0.75),
        hover=mix(text, window, 0.9),
        accent=accent, on_accent=on_accent,
        accent_hover=mix(accent, '#ffffff' if dark else '#000000', 0.15),
        accent_soft=mix(accent, base, 0.82 if dark else 0.86),
        disabled_bg=mix(text, window, 0.85),
        disabled_text=mix(text, window, 0.5),
        # links and other accent-coloured text: the accent, pulled towards the text
        # colour when it is too faint on the base (a dark blue on a dark theme)
        link=accent if contrast(accent, base) >= 4.5 else mix(accent, text, 0.45),
    )
    t.update(_STATUS[dark])
    return t


def load_theme(settings_path: str | None = None, default: str = "dark") -> str:
    """Load the saved theme name from a JSON settings file.

    Parameters
    ----------
    settings_path:
        Path to a JSON file that contains a ``"theme"`` key.
        Pass None (or omit) to skip file I/O and just return *default*.
    default:
        Fallback value when the file is missing, unreadable, or has no
        ``"theme"`` key.  Must be ``'dark'`` or ``'white'``.
    """
    if settings_path is None:
        return default
    try:
        with open(settings_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data.get("theme", default)
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return default


def save_theme(name: str, settings_path: str | None = None) -> None:
    """Persist *name* to a JSON settings file.

    Parameters
    ----------
    name:
        Theme name to save (``'dark'`` or ``'white'``).
    settings_path:
        Path to the JSON file.  If None the call is a no-op.
    """
    if settings_path is None:
        return
    data: dict = {}
    try:
        with open(settings_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        pass
    data["theme"] = name
    try:
        with open(settings_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
    except OSError:
        pass
