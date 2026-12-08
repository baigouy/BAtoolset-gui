"""batoolset.theme: the one place theming lives for the BAtools applications (user 2026-12-08:
"theming should become integral part of BA_tools_GUI ... gather tests in ba_tools GUI").

Applications use apply_theme (or set their own palette); widgets shared between applications
- the qtpy_ai_sidecar chat panel - read tokens(palette) so they match the host."""
import json

import pytest
from qtpy.QtGui import QColor, QPalette

from batoolset import theme

CR = QPalette.ColorRole


def _palette(window, text, base=None, accent='#1e66f5', on_accent='#ffffff'):
    p = QPalette()
    p.setColor(CR.Window, QColor(window))
    p.setColor(CR.WindowText, QColor(text))
    p.setColor(CR.Base, QColor(base or window))
    p.setColor(CR.Text, QColor(text))
    p.setColor(CR.Highlight, QColor(accent))
    p.setColor(CR.HighlightedText, QColor(on_accent))
    return p


# --- apply_theme -------------------------------------------------------------------------

@pytest.mark.parametrize('name, window, text', [('dark', '#1e1e2e', '#cdd6f4'),
                                                 ('white', '#eff1f5', '#4c4f69')])
def test_apply_theme_sets_the_palette_and_the_stylesheet(clean_theme, name, window, text):
    app = clean_theme
    theme.apply_theme(app, name)
    assert theme.current_theme() == name
    assert app.palette().color(CR.Window) == QColor(window)
    assert app.palette().color(CR.WindowText) == QColor(text)
    assert app.styleSheet() == (theme.DARK_QSS if name == 'dark' else theme.WHITE_QSS)
    assert theme.is_dark() == (name == 'dark')


def test_default_restores_the_platform_look(clean_theme):
    app = clean_theme
    theme.apply_theme(app, 'default')
    before = QColor(app.palette().color(CR.Window))
    theme.apply_theme(app, 'dark')
    theme.apply_theme(app, 'default')
    assert theme.current_theme() == 'default'
    assert app.styleSheet() == ''
    assert app.palette().color(CR.Window) == before


def test_an_unknown_name_is_the_default(clean_theme):
    theme.apply_theme(clean_theme, 'neon')
    assert theme.current_theme() == 'default'


def test_painter_colours_follow_the_theme(clean_theme):
    theme.apply_theme(clean_theme, 'dark')
    assert theme.painter_colors()['bg'] == '#1e1e2e'
    theme.apply_theme(clean_theme, 'white')
    assert theme.painter_colors()['bg'] == '#eff1f5'


def test_font_size_is_applied(clean_theme):
    theme.apply_theme(clean_theme, 'white', font_size=15)
    assert clean_theme.font().pixelSize() == 15


# --- load / save -------------------------------------------------------------------------

def test_save_and_load_keep_other_settings(tmp_path):
    path = tmp_path / 'settings.json'
    path.write_text(json.dumps({'other': 1}))
    theme.save_theme('white', str(path))
    assert theme.load_theme(str(path)) == 'white'
    assert json.loads(path.read_text())['other'] == 1


def test_load_falls_back_to_the_default(tmp_path):
    assert theme.load_theme(None, default='white') == 'white'
    assert theme.load_theme(str(tmp_path / 'missing.json')) == 'dark'
    bad = tmp_path / 'bad.json'
    bad.write_text('{not json')
    assert theme.load_theme(str(bad), default='white') == 'white'


def test_save_without_a_path_writes_nothing(tmp_path):
    theme.save_theme('dark', None)
    assert list(tmp_path.iterdir()) == []


# --- colour helpers ----------------------------------------------------------------------

def test_mix_and_contrast():
    assert theme.mix('#000000', '#ffffff', 0) == '#000000'
    assert theme.mix('#000000', '#ffffff', 1) == '#ffffff'
    assert theme.mix('#000000', '#ffffff', 0.5) == '#808080'
    assert theme.contrast('#000000', '#ffffff') == pytest.approx(21)
    assert theme.contrast('#777777', '#777777') == pytest.approx(1)


def test_detect_system_theme_says_light_or_dark(qapp):
    assert theme.detect_system_theme() in ('light', 'dark')


# --- tokens: what a hosted widget (the chat panel) builds its look from -------------------

HOSTS = {
    'batoolset dark': ('dark', None),
    'batoolset white': ('white', None),
    'PyFigures dark': (None, _palette('#2d2d2d', '#dcdcdc', '#1e1e1e', '#2a64be')),
    'litsearch': (None, _palette('#f4f5f9', '#1f2430', '#ffffff', '#8199c9')),
    'DudeMail dark': (None, _palette('#202124', '#e8eaed', '#202124', '#8ab4f8', '#202124')),
    'DudeMail light': (None, _palette('#ffffff', '#202124', '#ffffff', '#1a73e8')),
}


def _host_tokens(app, name):
    applied, palette = HOSTS[name]
    if applied:
        theme.apply_theme(app, applied)
        return theme.tokens()
    return theme.tokens(palette)


@pytest.mark.parametrize('name', HOSTS)
def test_tokens_are_readable_on_every_host(clean_theme, name):
    t = _host_tokens(clean_theme, name)
    for key in ('window', 'base', 'text', 'muted', 'border', 'accent', 'link', 'success', 'danger'):
        assert QColor(t[key]).isValid(), key
    assert theme.contrast(t['text'], t['window']) >= 7
    assert theme.contrast(t['text'], t['base']) >= 7
    assert theme.contrast(t['muted'], t['base']) >= 3
    assert theme.contrast(t['link'], t['base']) >= 3
    for key in ('success', 'danger', 'warning', 'info', 'purple'):
        assert theme.contrast(t[key], t['base']) >= 3, key
    assert theme.contrast(t['on_accent'], t['accent']) >= 2.5
    assert t['dark'] == (theme.luminance(t['window']) < 0.2)


def test_tokens_follow_the_palette_not_a_fixed_look(clean_theme):
    theme.apply_theme(clean_theme, 'dark')
    dark = theme.tokens()
    theme.apply_theme(clean_theme, 'white')
    light = theme.tokens()
    assert dark['dark'] and not light['dark']
    assert dark['window'] == '#1e1e2e' and light['window'] == '#eff1f5'
    assert dark['accent'] == '#89b4fa' and light['accent'] == '#1e66f5'


def test_a_base_equal_to_the_window_still_gives_cards_a_surface():
    t = theme.tokens(_palette('#202124', '#e8eaed'))
    assert t['base'] != t['window']


# --- the chat panel (qtpy_ai_sidecar) uses these tokens ---------------------------------

@pytest.mark.parametrize('name', HOSTS)
def test_the_chat_panel_fallback_gives_the_same_tokens(clean_theme, name):
    """The sidecar does not require batoolset-gui: its copy of tokens() must not drift."""
    sidecar_theme = pytest.importorskip('qtpy_ai_sidecar.theme')
    applied, palette = HOSTS[name]
    if applied:
        theme.apply_theme(clean_theme, applied)
        palette = clean_theme.palette()
    assert sidecar_theme.fallback_tokens(palette) == theme.tokens(palette)
    assert sidecar_theme.tokens(palette) == theme.tokens(palette)


def test_the_chat_panel_stylesheet_uses_the_host_colours(clean_theme):
    sidecar_theme = pytest.importorskip('qtpy_ai_sidecar.theme')
    theme.apply_theme(clean_theme, 'dark')
    qss = sidecar_theme.panel_qss(sidecar_theme.tokens())
    assert '#1e1e2e' in qss and '#89b4fa' in qss
    for warm in ('#fbf7f1', '#fffdf9', '#b5754c', '#493c32'):      # the old fixed cream look
        assert warm not in qss
