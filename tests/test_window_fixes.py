"""batoolset.window_fixes: the screen change fix, title bars that follow the theme and
the taskbar identity, moved from DudeMail so every Qt app gets them (user 2026-12-14).

The tests run offscreen, where the fixes install nothing; the Windows paths are reached
by pretending the platform is the real one and recording what would be sent to Windows.
Nothing here moves or resizes a window on the desktop."""
import sys

import pytest
from qtpy import QtCore
from qtpy.QtGui import QColor, QPalette
from qtpy.QtWidgets import QDialog, QMainWindow, QMenu, QWidget

from batoolset import theme, window_fixes as wf


# --- picking the screen Windows reports --------------------------------------------------

class FakeScreen:
    def __init__(self, x, y, w, h, dpr):
        self._geometry = QtCore.QRect(x, y, w, h)
        self._dpr = dpr

    def geometry(self):
        return self._geometry

    def devicePixelRatio(self):
        return self._dpr


# The user's set-up: a 150 % laptop and a 100 % monitor on its left.
LAPTOP = FakeScreen(0, 0, 1707, 1067, 1.5)
MONITOR = FakeScreen(-1920, 0, 1920, 1080, 1.0)


def test_pick_screen_by_native_origin():
    assert wf.pick_screen([LAPTOP, MONITOR], (-1920, 0), 96) is MONITOR
    assert wf.pick_screen([LAPTOP, MONITOR], (0, 0), 144) is LAPTOP


def test_pick_screen_falls_back_to_a_unique_dpi():
    assert wf.pick_screen([LAPTOP, MONITOR], (5, 5), 144) is LAPTOP


def test_pick_screen_gives_up_when_the_dpi_is_ambiguous():
    other = FakeScreen(1707, 0, 1920, 1080, 1.0)
    assert wf.pick_screen([LAPTOP, MONITOR, other], (5, 5), 96) is None


# --- nothing happens off the real Windows platform ----------------------------------------

def test_offscreen_installs_nothing(qapp):
    assert wf.install_screen_fix(qapp) is None
    assert wf.install_titlebar_themer(qapp) is None
    wf.install_window_fixes(qapp)            # no error either
    assert wf._screen_fix is None and wf._themer is None


def test_set_app_id_is_harmless(monkeypatch):
    monkeypatch.setattr(wf, '_IS_WINDOWS', False)
    assert wf.set_app_id('Aigouy.Test.1') is False


# --- title bars ----------------------------------------------------------------------------

@pytest.fixture
def fake_windows(qapp, monkeypatch):
    """The real-platform code paths, with every title bar change recorded instead of sent."""
    calls = []
    monkeypatch.setattr(wf, '_native_windows', lambda app: app is not None)
    monkeypatch.setattr(wf, 'set_dark_titlebar',
                        lambda widget, dark: calls.append((widget, dark)) or True)
    monkeypatch.setattr(wf, '_themer', None)
    monkeypatch.setattr(wf, '_screen_fix', None)
    monkeypatch.setattr(wf, 'install_screen_fix', lambda app=None: None)
    yield calls
    if wf._themer is not None:
        qapp.removeEventFilter(wf._themer)
        wf._themer.deleteLater()
    theme.apply_theme(qapp, 'default', window_fixes=False)
    qapp.processEvents()


@pytest.fixture
def windows(qapp):
    made = []

    def make(cls=QMainWindow):
        w = cls()
        made.append(w)
        return w
    yield make
    for w in made:
        w.close()
        w.deleteLater()
    qapp.processEvents()


def _dark_calls(calls, widget):
    return [dark for w, dark in calls if w is widget]


def test_a_window_gets_a_dark_title_bar_under_a_dark_theme(qapp, fake_windows, windows):
    theme.apply_theme(qapp, 'dark')
    win = windows()
    win.show()
    qapp.processEvents()
    assert _dark_calls(fake_windows, win)[-1] is True


def test_dialogs_follow_too_but_child_widgets_and_menus_do_not(qapp, fake_windows, windows):
    """DudeMail's compose window and message boxes kept a light title bar."""
    theme.apply_theme(qapp, 'dark')
    dialog = windows(QDialog)
    dialog.show()
    child = QWidget(dialog)
    child.show()
    menu = windows(QMenu)
    menu.popup(dialog.pos())
    qapp.processEvents()
    assert _dark_calls(fake_windows, dialog)[-1] is True
    assert _dark_calls(fake_windows, child) == []
    assert _dark_calls(fake_windows, menu) == []


def test_a_new_native_window_is_themed_again(qapp, fake_windows, windows):
    """A QWebEngineView recreates its window's native handle, which drops the dark frame."""
    theme.apply_theme(qapp, 'dark')
    win = windows()
    win.show()
    qapp.processEvents()
    before = len(_dark_calls(fake_windows, win))
    qapp.sendEvent(win, QtCore.QEvent(QtCore.QEvent.Type.WinIdChange))
    assert len(_dark_calls(fake_windows, win)) == before + 1


def test_switching_theme_rethemes_the_open_windows(qapp, fake_windows, windows):
    theme.apply_theme(qapp, 'dark')
    win = windows()
    win.show()
    qapp.processEvents()
    theme.apply_theme(qapp, 'white')
    qapp.processEvents()
    assert _dark_calls(fake_windows, win)[-1] is False
    theme.apply_theme(qapp, 'graphite')
    qapp.processEvents()
    assert _dark_calls(fake_windows, win)[-1] is True


def test_an_app_with_its_own_palette_gets_matching_title_bars(qapp, fake_windows, windows):
    """DudeMail-style: no apply_theme, just the application palette."""
    wf.install_titlebar_themer(qapp)
    win = windows()
    win.show()
    qapp.processEvents()
    palette = QPalette(qapp.palette())
    palette.setColor(QPalette.ColorRole.Window, QColor('#202124'))
    palette.setColor(QPalette.ColorRole.WindowText, QColor('#e8eaed'))
    qapp.setPalette(palette)
    qapp.processEvents()
    assert _dark_calls(fake_windows, win)[-1] is True


def test_an_app_can_decide_itself(qapp, fake_windows, windows):
    wf.install_titlebar_themer(qapp, dark=lambda widget: True)
    win = windows()
    win.show()
    qapp.processEvents()
    assert _dark_calls(fake_windows, win)[-1] is True
    wf.install_titlebar_themer(qapp, dark=lambda widget: False)   # same themer, new rule
    assert _dark_calls(fake_windows, win)[-1] is False


def test_installed_once(qapp, fake_windows):
    first = wf.install_titlebar_themer(qapp)
    assert wf.install_titlebar_themer(qapp) is first


def test_window_fixes_can_be_left_out(qapp, fake_windows, windows):
    theme.apply_theme(qapp, 'dark', window_fixes=False)
    assert wf._themer is None


def test_a_failing_fix_never_breaks_theming(qapp, monkeypatch):
    def boom(app=None, **kw):
        raise RuntimeError('no')
    monkeypatch.setattr(wf, 'install_window_fixes', boom)
    theme.apply_theme(qapp, 'dark')
    assert theme.current_theme() == 'dark'
    theme.apply_theme(qapp, 'default', window_fixes=False)


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows only')
def test_set_dark_titlebar_without_a_native_window_does_nothing(qapp, windows):
    win = windows()                       # never shown: no native window
    assert wf.set_dark_titlebar(win, True) is False


def test_theming_the_title_bar_never_makes_a_widget_native(qapp, monkeypatch, windows):
    """2026-12-14, litsearch blank after a minimize: a button shown for a moment before getting its
    parent stayed a native window inside the OpenGL window. The damage was done while the button
    moved into its parent (WinIdChange with the window handle half gone)."""
    import ctypes
    from types import SimpleNamespace
    sent = []
    dwm = SimpleNamespace(DwmSetWindowAttribute=lambda hwnd, *a: sent.append(hwnd) or 0)
    monkeypatch.setattr(wf, 'ctypes', SimpleNamespace(c_int=ctypes.c_int, byref=ctypes.byref,
                                                      sizeof=ctypes.sizeof, windll=SimpleNamespace(dwmapi=dwm)))
    monkeypatch.setattr(wf, '_native_windows', lambda app: True)
    monkeypatch.setattr(wf, '_themer', None)
    parent = windows()
    parent.show()
    themer = wf.install_titlebar_themer(qapp)
    try:
        button = QWidget()
        button.show()                        # for a moment a window of its own
        button.setParent(parent)
        button.show()
        qapp.processEvents()
        assert sent                          # the themer did run
        assert not button.testAttribute(QtCore.Qt.WidgetAttribute.WA_NativeWindow)
    finally:
        qapp.removeEventFilter(themer)
        themer.deleteLater()
