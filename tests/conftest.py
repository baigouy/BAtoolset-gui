"""One Qt application, offscreen, for the whole batoolset-gui test session."""
import os

os.environ.setdefault('QT_API', 'pyqt6')
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest


@pytest.fixture(scope='session')
def qapp():
    from qtpy.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    yield app
    app.processEvents()


@pytest.fixture
def clean_theme(qapp):
    """Each test starts from, and returns to, the platform look."""
    from batoolset import theme
    yield qapp
    theme.apply_theme(qapp, 'default')
