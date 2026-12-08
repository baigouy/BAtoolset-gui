"""Following the OS light/dark mode, and the applications that take their theme from
batoolset.theme (user 2026-12-08: "gather tests in ba_tools GUI"; PyRunner and LLM_exchanger
moved onto it the same day)."""
import importlib
import importlib.util
import os
import sys

import pytest
from qtpy.QtGui import QColor, QPalette

from batoolset import theme

CR = QPalette.ColorRole
PYTHON = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


# --- following the system ------------------------------------------------------------------

def test_system_is_dark_answers_true_false_or_none(qapp):
    assert theme.system_is_dark() in (True, False, None)
    assert theme.detect_system_theme() in ('dark', 'light')


def test_detect_system_theme_uses_the_os_answer(qapp, monkeypatch):
    monkeypatch.setattr(theme, 'system_is_dark', lambda: True)
    assert theme.detect_system_theme() == 'dark'
    monkeypatch.setattr(theme, 'system_is_dark', lambda: False)
    assert theme.detect_system_theme() == 'light'


def test_the_follower_switches_theme_with_the_system(clean_theme, monkeypatch):
    app = clean_theme
    state = {'dark': True}
    monkeypatch.setattr(theme, 'system_is_dark', lambda: state['dark'])
    follower = theme.SystemThemeFollower(app, dark='dark', light='white', poll_ms=0)
    seen = []
    follower.changed.connect(seen.append)
    try:
        assert theme.current_theme() == 'dark' and follower.is_dark()
        state['dark'] = False
        follower.apply()
        assert theme.current_theme() == 'white'
        assert app.palette().color(CR.Window) == QColor('#eff1f5')
        follower.apply()                      # no change: no second signal
        assert seen == [False]
    finally:
        follower.deleteLater()


def test_the_follower_light_side_restores_the_platform_look(clean_theme, monkeypatch):
    app = clean_theme
    platform = QColor(app.palette().color(CR.Window))
    monkeypatch.setattr(theme, 'system_is_dark', lambda: False)
    follower = theme.follow_system_theme(app)
    try:
        assert theme.current_theme() == 'default'
        assert app.styleSheet() == ''
        assert app.palette().color(CR.Window) == platform
    finally:
        follower.deleteLater()


# --- applications that delegate to batoolset.theme ---------------------------------------

def _load(name, path):
    if not os.path.exists(path):
        pytest.skip(f'{path} not here')
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize('name, path', [
    ('openbase_theme', os.path.join(PYTHON, 'OpenBase', 'ui', 'theme.py')),
    ('pyrunner_theme', os.path.join(PYTHON, 'PyRunner', 'ui', 'theme.py')),
])
def test_app_theme_modules_are_batoolsets(clean_theme, tmp_path, monkeypatch, name, path):
    module = _load(name, path)
    assert module.apply_theme is theme.apply_theme
    assert module.DARK_QSS is theme.DARK_QSS and module.WHITE_QSS is theme.WHITE_QSS
    monkeypatch.setattr(module, '_SETTINGS_PATH', str(tmp_path / 'settings.json'))
    assert module.load_theme() == 'dark'
    module.save_theme('white')
    assert module.load_theme() == 'white'


def test_llm_exchanger_follows_the_system_through_batoolset(clean_theme, monkeypatch):
    root = os.path.join(PYTHON, 'LLM_exchanger')
    if not os.path.isdir(root):
        pytest.skip('LLM_exchanger not here')
    monkeypatch.syspath_prepend(root)
    llmx_theme = importlib.import_module('llm_exchanger.gui.theme')
    assert issubclass(llmx_theme.ThemeFollower, theme.SystemThemeFollower)
    monkeypatch.setattr(theme, 'system_is_dark', lambda: True)
    follower = llmx_theme.ThemeFollower(clean_theme)
    try:
        assert theme.current_theme() == 'dark' and follower.is_dark()
    finally:
        follower.timer and follower.timer.stop()
        follower.deleteLater()
    sys.modules.pop('llm_exchanger.gui.theme', None)
