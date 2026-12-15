"""Windows integration for every batoolset Qt application.

Three fixes that used to live in DudeMail, now shared:

install_screen_fix(app)
    Keeps windows at the right scale when they are dragged between screens
    with different Windows scaling (a 150 % laptop next to a 100 % monitor).
    Qt 6.4 sometimes keeps the old screen's device pixel ratio after a
    title-bar drag: text giant or tiny, content filling only part of the
    window, a maximized window keeping the other screen's width.

install_titlebar_themer(app, dark=None)
    Colours the title bar Windows draws (Qt's stylesheet cannot reach it) to
    match the window: dark title bar on a dark palette, light on a light one.
    Every window as it opens, and again when the palette changes.

set_app_id(app_id), install_taskbar_identity(window, ...)
    The application's own taskbar button and icon instead of python.exe's.

install_window_fixes(app) installs the first two once; batoolset.theme's
apply_theme calls it, so an application that uses apply_theme needs no code
change. Everything here is a no-op off Windows and never raises: a fix that
fails is logged and left out.
"""
from __future__ import annotations

import ctypes
import logging
import os
import sys
from typing import Callable, Dict, List, Optional, Tuple

from qtpy import QtCore, QtWidgets

logger = logging.getLogger(__name__)

__all__ = ['install_window_fixes', 'install_screen_fix', 'install_titlebar_themer',
           'set_dark_titlebar', 'refresh_titlebars', 'set_app_id',
           'install_taskbar_identity', 'pick_screen']

_IS_WINDOWS = sys.platform == 'win32'


def _native_windows(app) -> bool:
    """True on Windows with the real windowing platform (not offscreen/minimal)."""
    return _IS_WINDOWS and app is not None and app.platformName() == 'windows'


# ---------------------------------------------------------------------------
# Screen change fix
# ---------------------------------------------------------------------------

WM_SIZING = 0x0214
WM_ENTERSIZEMOVE = 0x0231
WM_EXITSIZEMOVE = 0x0232
WM_SIZE = 0x0005
SIZE_RESTORED = 0
SIZE_MAXIMIZED = 2
WM_DPICHANGED = 0x02E0
MONITOR_DEFAULTTONEAREST = 2
SM_CXFRAME = 32
SM_CXPADDEDBORDER = 92
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020


def pick_screen(screens: List, origin: Tuple[int, int], dpi: int):
    """The QScreen for a monitor Windows reports by its native top-left
    corner and DPI. Qt keeps each screen's native origin as its geometry's
    top-left; the DPI match is a fallback, and only when it is unambiguous."""
    for screen in screens:
        top_left = screen.geometry().topLeft()
        if (top_left.x(), top_left.y()) == tuple(origin):
            return screen
    same_dpi = [s for s in screens if round(s.devicePixelRatio() * 96) == dpi]
    return same_dpi[0] if len(same_dpi) == 1 else None


class _RECT(ctypes.Structure):
    _fields_ = [('left', ctypes.c_long), ('top', ctypes.c_long),
                ('right', ctypes.c_long), ('bottom', ctypes.c_long)]


class _MONITORINFO(ctypes.Structure):
    _fields_ = [('cbSize', ctypes.c_ulong), ('rcMonitor', _RECT),
                ('rcWork', _RECT), ('dwFlags', ctypes.c_ulong)]


class ScreenDragFix(QtCore.QAbstractNativeEventFilter):
    """When a drag ends (WM_EXITSIZEMOVE), ask Windows which monitor the
    window is really on, point Qt at that screen if it disagrees, and put back
    the size the window had before a plain move. A programmatic move() never
    goes wrong; only the OS's modal move loop does. Installed once on the
    application, so it covers every top-level window."""

    def __init__(self):
        super().__init__()
        import ctypes.wintypes
        self._msg_type = ctypes.wintypes.MSG
        self._user32 = ctypes.windll.user32
        self._user32.GetDpiForWindow.restype = ctypes.c_uint
        self._user32.MonitorFromWindow.restype = ctypes.c_void_p
        self._user32.MonitorFromWindow.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        self._user32.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        self._user32.SetWindowPos.argtypes = [
            ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
            ctypes.c_int, ctypes.c_int, ctypes.c_uint]
        # hwnd -> [logical size when the drag started, resized during it?]
        self._drags: Dict[int, list] = {}

    def nativeEventFilter(self, event_type, message):
        try:
            if event_type == b'windows_generic_MSG':
                msg = self._msg_type.from_address(int(message))
                if msg.message == WM_ENTERSIZEMOVE:
                    widget = self._widget(msg.hWnd)
                    if widget is not None:
                        self._drags[msg.hWnd] = [widget.size(), False]
                elif msg.message == WM_SIZING and msg.hWnd in self._drags:
                    self._drags[msg.hWnd][1] = True
                elif msg.message == WM_EXITSIZEMOVE:
                    hwnd = msg.hWnd
                    state = self._drags.pop(hwnd, None)
                    # After the move loop has fully unwound, not inside it -
                    # and once more a little later, because dropping on the
                    # top edge snaps the window maximized only after the loop.
                    QtCore.QTimer.singleShot(0, lambda: self._settle(hwnd, state))
                    QtCore.QTimer.singleShot(400, lambda: self._settle(hwnd, None))
                elif msg.message == WM_DPICHANGED and msg.hWnd not in self._drags:
                    # Moved to the other screen without a drag (Win+Shift+Arrow).
                    hwnd = msg.hWnd
                    QtCore.QTimer.singleShot(300, lambda: self._settle(hwnd, None))
        except Exception:
            logger.exception('screen drag fix failed')
        return False, 0

    @staticmethod
    def _widget(hwnd) -> Optional[QtWidgets.QWidget]:
        for widget in QtWidgets.QApplication.topLevelWidgets():
            # Only already-native windows: winId() on another would create one.
            handle = widget.windowHandle()      # not widget.winId(): see set_dark_titlebar
            if handle is not None and int(handle.winId()) == int(hwnd or 0):
                return widget
        return None

    def _settle(self, hwnd, state) -> None:
        try:
            widget = self._widget(hwnd)
            if widget is None or widget.windowHandle() is None:
                return
            monitor = self._user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
            info = _MONITORINFO()
            info.cbSize = ctypes.sizeof(_MONITORINFO)
            if not self._user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
                return
            target = pick_screen(
                QtWidgets.QApplication.screens(),
                (info.rcMonitor.left, info.rcMonitor.top),
                self._user32.GetDpiForWindow(hwnd))
            handle = widget.windowHandle()
            if target is not None and target is not handle.screen():
                logger.info('window dragged to %s but Qt still on %s - fixing',
                            target.name(), handle.screen().name())
                handle.setScreen(target)
            if widget.isMaximized():
                self._fill_monitor(hwnd, info.rcWork)
            self._sync_size(hwnd, widget)
            if (state is not None and not state[1] and widget.size() != state[0]
                    and not (widget.isMaximized() or widget.isFullScreen())):
                widget.resize(state[0])
        except Exception:
            logger.exception('screen drag fix failed')

    def _fill_monitor(self, hwnd, work: _RECT) -> None:
        """A maximized window moved to the other screen can keep the
        maximized size Qt worked out for the first one (1707 px wide - the
        150 % laptop's width - on a 1920 px monitor). Put it back over the
        whole work area, overhanging by the frame the way Windows itself
        places a maximized window."""
        rect = _RECT()
        self._user32.GetWindowRect(hwnd, ctypes.byref(rect))
        if (rect.left <= work.left and rect.top <= work.top
                and rect.right >= work.right and rect.bottom >= work.bottom):
            return
        dpi = self._user32.GetDpiForWindow(hwnd)
        border = (self._user32.GetSystemMetricsForDpi(SM_CXFRAME, dpi)
                  + self._user32.GetSystemMetricsForDpi(SM_CXPADDEDBORDER, dpi))
        logger.info('maximized window %d..%d does not cover its screen %d..%d - refilling',
                    rect.left, rect.right, work.left, work.right)
        self._user32.SetWindowPos(
            hwnd, None, work.left - border, work.top - border,
            work.right - work.left + 2 * border, work.bottom - work.top + 2 * border,
            SWP_NOZORDER | SWP_NOACTIVATE)

    def _sync_size(self, hwnd, widget) -> None:
        """Qt's idea of the window's size can be left computed with the old
        screen's scale - the content then fills only part of the window (or
        overflows it). Replaying WM_SIZE makes Qt re-read the real client
        area with the scale it has now; works maximized too."""
        client = _RECT()
        self._user32.GetClientRect(hwnd, ctypes.byref(client))
        dpr = widget.windowHandle().devicePixelRatio()
        if (abs(round(widget.width() * dpr) - client.right) <= 2
                and abs(round(widget.height() * dpr) - client.bottom) <= 2):
            return
        # the content size in real pixels, at the scale Qt has now (may be the old screen's)
        logger.info('window content %dx%d px (Qt scale %.2g) does not fill its %dx%d px area'
                    ' - resyncing', round(widget.width() * dpr), round(widget.height() * dpr),
                    dpr, client.right, client.bottom)
        kind = SIZE_MAXIMIZED if widget.isMaximized() else SIZE_RESTORED
        self._user32.SendMessageW(
            hwnd, WM_SIZE, kind, (client.bottom << 16) | (client.right & 0xFFFF))
        if (abs(round(widget.width() * dpr) - client.right) > 2
                and not (widget.isMaximized() or widget.isFullScreen())):
            # Replay not honoured: set the size ourselves, which Qt then
            # applies natively at the right scale.
            widget.resize(round(client.right / dpr), round(client.bottom / dpr))


_screen_fix: Optional[Tuple[object, ScreenDragFix]] = None


def install_screen_fix(app=None) -> Optional[ScreenDragFix]:
    """Install the screen change fix on *app* once (Windows only). The filter
    is kept alive here; calling again returns the same one."""
    global _screen_fix
    app = app or QtWidgets.QApplication.instance()
    if not _native_windows(app):
        return None
    if _screen_fix is not None and _screen_fix[0] is app:
        return _screen_fix[1]
    try:
        fix = ScreenDragFix()
        app.installNativeEventFilter(fix)
    except Exception:
        logger.exception('could not install the screen change fix')
        return None
    _screen_fix = (app, fix)
    return fix


# ---------------------------------------------------------------------------
# Title bar colour
# ---------------------------------------------------------------------------

_TITLED = (QtCore.Qt.WindowType.Window, QtCore.Qt.WindowType.Dialog)
_DARK_PROPERTY = '_batoolset_dark_titlebar'


def _palette_is_dark(widget) -> bool:
    from batoolset.theme import is_dark
    return is_dark(widget.palette())


def set_dark_titlebar(widget, dark: bool) -> bool:
    """Make the title bar Windows draws for *widget* dark or light. Returns
    True when Windows took it. Needs a native window (call on or after Show)."""
    # Offscreen and other non-native platforms hand out a winId that is not a
    # window handle at all; passing it to DWM can take the process down.
    if not _native_windows(QtWidgets.QApplication.instance()):
        return False
    try:
        handle = widget.windowHandle()
        if handle is None:
            return False
        # Never widget.winId(): it marks the widget native for good (WA_NativeWindow). A widget
        # shown for a moment before it gets its parent then stays a window of its own inside an
        # OpenGL window (web view), which came up blank after a minimize (litsearch, 2026-12-14).
        hwnd = int(handle.winId())
        value = ctypes.c_int(1 if dark else 0)
        dwm = ctypes.windll.dwmapi
        ok = False
        # 20 = DWMWA_USE_IMMERSIVE_DARK_MODE (Windows 10 20H1+); 19 is the
        # same attribute on the earlier builds that shipped it under that id.
        for attribute in (20, 19):
            if dwm.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(value),
                                         ctypes.sizeof(value)) == 0:
                ok = True
                break
        previous = widget.property(_DARK_PROPERTY)
        widget.setProperty(_DARK_PROPERTY, bool(dark))
        if ok and previous is not None and bool(previous) != bool(dark) and widget.isVisible():
            # An open window keeps its old frame until Windows redraws it.
            ctypes.windll.user32.SetWindowPos(
                ctypes.c_void_p(hwnd), None, 0, 0, 0, 0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED)
        return ok
    except Exception as exc:          # a themed frame is never worth a crash
        logger.debug('could not theme the title bar: %s', exc)
        return False


# Shown, or given a new native window (the first visible QWebEngineView makes
# Qt recreate its top-level window, which loses the attribute): always.
# Palette changed (a theme switch): when visible.
_ALWAYS = (QtCore.QEvent.Type.Show, QtCore.QEvent.Type.WinIdChange)
_THEMER_EVENTS = _ALWAYS + (QtCore.QEvent.Type.ApplicationPaletteChange,
                            QtCore.QEvent.Type.PaletteChange)


class TitlebarThemer(QtCore.QObject):
    """Application event filter: themes each titled window when it is shown
    or gets a new native window, and again when the palette changes."""

    def __init__(self, app, dark: Optional[Callable] = None):
        super().__init__(app)
        self.dark = dark or _palette_is_dark

    def apply(self, widget) -> bool:
        return set_dark_titlebar(widget, bool(self.dark(widget)))

    def eventFilter(self, obj, event):
        # Runs inside Qt's event dispatch: an exception would abort PyQt6.
        try:
            kind = event.type()
            if (kind in _THEMER_EVENTS
                    and isinstance(obj, QtWidgets.QWidget)
                    and obj.windowType() in _TITLED
                    and (kind in _ALWAYS or obj.isVisible())):
                self.apply(obj)
        except Exception as exc:
            logger.debug('title bar theming failed: %s', exc)
        return False


_themer: Optional[TitlebarThemer] = None


def install_titlebar_themer(app=None, dark: Optional[Callable] = None) -> Optional[TitlebarThemer]:
    """Theme the title bar of every window of *app* (Windows only), once.
    *dark(widget) -> bool* decides; by default the window's palette does.
    Calling again with a *dark* replaces the rule and re-themes open windows."""
    global _themer
    app = app or QtWidgets.QApplication.instance()
    if not _native_windows(app):
        return None
    if _themer is not None and _themer.parent() is app:
        if dark is not None:
            _themer.dark = dark
            refresh_titlebars(app)
        return _themer
    _themer = TitlebarThemer(app, dark)
    app.installEventFilter(_themer)
    refresh_titlebars(app)
    return _themer


def refresh_titlebars(app=None) -> None:
    """Re-theme the title bars of the open windows (after a theme switch that
    did not change the palette)."""
    app = app or QtWidgets.QApplication.instance()
    if _themer is None or app is None:
        return
    for widget in app.topLevelWidgets():
        if widget.isVisible() and widget.windowType() in _TITLED:
            _themer.apply(widget)


def install_window_fixes(app=None, *, titlebar_dark: Optional[Callable] = None) -> None:
    """Both the screen change fix and the title bar themer (Windows only)."""
    install_screen_fix(app)
    install_titlebar_themer(app, titlebar_dark)


# ---------------------------------------------------------------------------
# Taskbar identity
# ---------------------------------------------------------------------------

def set_app_id(app_id: str) -> bool:
    """Give the process an explicit AppUserModelID (Windows only). Without
    it the taskbar groups the windows under the Python interpreter and shows
    python.exe's icon, whatever the window icon is. Call before the first
    window exists, ideally before the QApplication."""
    if not _IS_WINDOWS:
        return False
    try:
        return ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id) == 0
    except Exception as exc:
        logger.debug('could not set AppUserModelID: %s', exc)
        return False


# System.AppUserModel.* property keys (propkey.h), all in one format id.
_AUMID_FMTID = '{9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3}'
_PID_RELAUNCH_COMMAND = 2
_PID_RELAUNCH_ICON = 3
_PID_RELAUNCH_NAME = 4
_PID_ID = 5


def _set_window_properties(hwnd: int, values) -> bool:
    """Write (pid, str-or-None) pairs into a window's shell property store."""
    from ctypes import wintypes

    class GUID(ctypes.Structure):
        _fields_ = [('Data1', wintypes.DWORD), ('Data2', wintypes.WORD),
                    ('Data3', wintypes.WORD), ('Data4', ctypes.c_ubyte * 8)]

    class PROPERTYKEY(ctypes.Structure):
        _fields_ = [('fmtid', GUID), ('pid', wintypes.DWORD)]

    class PROPVARIANT(ctypes.Structure):
        _fields_ = [('vt', wintypes.WORD), ('reserved1', wintypes.WORD),
                    ('reserved2', wintypes.WORD), ('reserved3', wintypes.WORD),
                    ('pointer', ctypes.c_void_p), ('padding', ctypes.c_void_p)]

    ole32 = ctypes.windll.ole32
    iid_store = GUID()
    ole32.IIDFromString('{886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99}', ctypes.byref(iid_store))
    fmtid = GUID()
    ole32.IIDFromString(_AUMID_FMTID, ctypes.byref(fmtid))

    store = ctypes.c_void_p()
    shell32 = ctypes.windll.shell32
    shell32.SHGetPropertyStoreForWindow.argtypes = [
        wintypes.HWND, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    if shell32.SHGetPropertyStoreForWindow(hwnd, ctypes.byref(iid_store),
                                           ctypes.byref(store)) != 0:
        return False
    vtable = ctypes.cast(ctypes.cast(store, ctypes.POINTER(ctypes.c_void_p))[0],
                         ctypes.POINTER(ctypes.c_void_p))
    set_value = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p,
                                   ctypes.POINTER(PROPERTYKEY),
                                   ctypes.POINTER(PROPVARIANT))(vtable[6])
    release = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtable[2])
    ok = True
    try:
        for pid, text in values:
            key = PROPERTYKEY(fmtid, pid)
            buffer = ctypes.create_unicode_buffer(text) if text is not None else None
            value = PROPVARIANT()
            value.vt = 31 if text is not None else 0      # VT_LPWSTR / VT_EMPTY
            value.pointer = ctypes.cast(buffer, ctypes.c_void_p).value if buffer else None
            # SetValue copies the string, so the buffer may die after it.
            if set_value(store, ctypes.byref(key), ctypes.byref(value)) != 0:
                ok = False
    finally:
        release(store)
    return ok


class TaskbarIdentity(QtCore.QObject):
    """Pins the taskbar icon to an .ico file instead of asking the window.

    Explorer fetches a new button's icon with a short WM_GETICON timeout. When
    the GUI thread is busy at startup (loading data, warming up WebEngine) the
    request times out and the button stays blank for the whole session. A
    RelaunchIconResource is read from the window's property store by Explorer
    itself, so it no longer depends on the GUI thread answering. A native
    window can be recreated (WebEngine does), hence the WinIdChange hook."""

    def __init__(self, window, app_id: str, name: str, icon_path: str,
                 relaunch_command: Optional[str] = None):
        super().__init__(window)
        self._window = window
        self.app_id = app_id
        self.name = name
        self.icon_path = icon_path
        self.command = relaunch_command
        window.installEventFilter(self)
        self.apply()

    def apply(self) -> bool:
        if not os.path.exists(self.icon_path):
            return False
        try:
            values = []
            if self.command:
                # Relaunch properties first: Explorer reads them when the id lands.
                values += [(_PID_RELAUNCH_COMMAND, self.command),
                           (_PID_RELAUNCH_NAME, self.name)]
            values += [(_PID_RELAUNCH_ICON, self.icon_path + ',0'), (_PID_ID, self.app_id)]
            return _set_window_properties(int(self._window.winId()), values)
        except Exception as exc:
            logger.debug('could not set taskbar properties: %s', exc)
            return False

    def clear(self) -> None:
        """Microsoft asks for these to be removed before the window closes."""
        try:
            _set_window_properties(int(self._window.winId()), [
                (_PID_ID, None), (_PID_RELAUNCH_ICON, None),
                (_PID_RELAUNCH_NAME, None), (_PID_RELAUNCH_COMMAND, None)])
        except Exception as exc:
            logger.debug('could not clear taskbar properties: %s', exc)

    def eventFilter(self, watched, event):
        try:
            if watched is self._window and event.type() == QtCore.QEvent.Type.WinIdChange:
                self.apply()
        except Exception as exc:
            logger.debug('could not reapply taskbar properties: %s', exc)
        return False


def install_taskbar_identity(window, app_id: str, name: str, icon_path: str,
                             relaunch_command: Optional[str] = None) -> Optional[TaskbarIdentity]:
    """Pin *window*'s taskbar button to *icon_path* (an existing .ico) under
    *app_id*. Call before window.show(); keep the returned helper (it is also
    parented to the window). None off Windows."""
    if not _IS_WINDOWS:
        return None
    return TaskbarIdentity(window, app_id, name, icon_path, relaunch_command)
