"""A rotated image keeps its exact size: no extra pixel, so no white frame around a tiny
image scaled up (a 12 x 9 px TIFF rotated 90 degrees showed white space in PyFigures,
user 2026-12-11)."""
import numpy as np
import pytest


@pytest.mark.parametrize('w,h,theta,expected', [
    (12, 9, 0, (12, 9)), (12, 9, 90, (9, 12)), (12, 9, 180, (12, 9)), (12, 9, -90, (9, 12)),
    (9, 12, 270, (12, 9)), (512, 384, 90, (384, 512)), (12, 9, 45, (15, 15)),
])
def test_rotate_image_has_the_exact_rotated_size(qapp, w, h, theta, expected):
    from qtpy.QtGui import QColor, QImage
    from batoolset.pyqts.tools import rotate_image
    img = QImage(w, h, QImage.Format.Format_ARGB32)
    img.fill(QColor(255, 0, 0))
    rot = rotate_image(img, theta)
    assert (rot.width(), rot.height()) == expected


def test_tiny_image_rotated_90_fills_its_panel(qapp):
    from qtpy.QtCore import Qt
    from qtpy.QtGui import QColor, QImage, QPainter
    from batoolset.drawings.shapes.image2d import Image2D

    data = np.zeros((9, 12, 3), np.uint8)
    data[..., 0] = 255                                   # red, 12 wide x 9 high
    panel = Image2D(data)
    panel.set_rotation(90)
    assert (panel.getRect(all=True).width(), panel.getRect(all=True).height()) == (9, 12)   # was 10 x 13
    assert (panel.getRect().width(), panel.getRect().height()) == (9, 12)   # what the row packer reads
    panel.scale = 0.1                                    # drawn 10 x larger (scale divides)
    box = panel.getRect(all=True)
    assert box.width() == pytest.approx(90, abs=0.01)
    assert box.height() == pytest.approx(120, abs=0.01)  # 12 / 9 of the width, nothing added

    canvas = QImage(200, 200, QImage.Format.Format_RGB32)
    canvas.fill(QColor(255, 255, 255))
    painter = QPainter(canvas)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
    panel.draw(painter)
    painter.end()
    box = panel.getRect(all=True)
    # every pixel inside the box (a 1 px edge aside, for antialiasing) is the image, not white
    white = 0
    for y in range(int(box.top()) + 1, int(box.bottom()) - 1):
        for x in range(int(box.left()) + 1, int(box.right()) - 1):
            if QColor(canvas.pixel(x, y)).green() > 128:
                white += 1
    assert white == 0, f'{white} white pixels inside the rotated panel {box}'
    assert Qt is not None
