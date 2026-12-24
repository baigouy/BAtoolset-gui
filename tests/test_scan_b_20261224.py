"""Scan of 2026-12-24, area B: styles kept in plot text, opacity of labels."""
import pytest

SVG = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 50">'
       '<text x="5" y="20" style="font-size:10px;font-family:Arial">{}</text></svg>')


def _runs(qapp, body):
    from batoolset.drawings.svg_text_renderer import TextAsTextRenderer
    return [(r[0], r[1], r[3]) for r in TextAsTextRenderer(SVG.format(body).encode())._texts]


def test_an_italic_gene_name_is_not_joined_to_the_roman_text(qapp):
    """'wild type vs $\\it{wg}$' came out all roman, '$\\it{hh}$ RNAi' all italic."""
    runs = _runs(qapp, '<tspan x="5" y="20" style="font-style:italic">h</tspan>'
                       '<tspan x="11" y="20" style="font-style:italic">h</tspan>'
                       '<tspan x="17" y="20"> </tspan><tspan x="20" y="20">R</tspan>')
    assert [(t, x, st.get("font-style", "normal")) for t, x, st in runs] == [("hh ", 5, "italic"), ("R", 20, "normal")]


def test_a_greek_letter_of_mathtext_does_not_cut_the_label(qapp):
    italic = 'style="font-style:oblique"'
    runs = _runs(qapp, f'<tspan x="5" y="20">5 </tspan><tspan x="15" y="20" {italic}>\u03bc</tspan><tspan x="21" y="20">m</tspan>')
    assert [(t, st.get("font-style", "normal")) for t, _, st in runs] == [("5 \u03bcm", "normal")]
    runs = _runs(qapp, f'<tspan x="5" y="20" {italic}>wg</tspan><tspan x="15" y="20">1</tspan>')
    assert [t for t, _, _ in runs] == ["wg", "1"]


def test_a_run_of_another_colour_goes_on_where_the_text_before_it_ends(qapp):
    runs = _runs(qapp, '<tspan>dpp</tspan><tspan style="fill:#ff0000"> level</tspan>')
    assert [(t, st.get("fill")) for t, _, st in runs] == [("dpp", None), (" level", "#ff0000")]
    assert runs[1][1] > runs[0][1]


@pytest.mark.parametrize("unit, size", [("nm", 65.0), ("um", 0.065), ("micron", 0.065), ("mm", 6.5e-5), ("cm", 6.5e-6)])
def test_the_pixel_size_of_a_tiff_is_in_micrometres(qapp, tmp_path, unit, size):
    import numpy as np
    import tifffile
    from batoolset.drawings.shapes.image2d import Image2D
    f = str(tmp_path / f"{unit}.tif")
    tifffile.imwrite(f, np.arange(4800, dtype=np.uint16).reshape(60, 80), imagej=True,
                     resolution=(1 / size, 1 / size), metadata={"unit": unit})
    assert Image2D(f).px_to_unit_conversion_factor == pytest.approx(0.065, rel=1e-3)


@pytest.mark.parametrize("fill", [None, 0x000000])
def test_the_opacity_of_a_label_is_drawn(qapp, fill):
    from qtpy.QtGui import QImage, QPainter
    from batoolset.drawings.shapes.rectangle2d import Rectangle2D  # noqa: F401  (shape base, loaded first)
    from batoolset.drawings.shapes.txt2d import TAText2D

    def darkest(opacity):
        label = TAText2D('<span style="font-size:30pt">HHH</span>', fill_color=fill, opacity=opacity)
        img = QImage(120, 60, QImage.Format.Format_RGB32)
        img.fill(0xFFFFFFFF)
        p = QPainter(img)
        label.draw(p)
        assert p.opacity() == 1.0         # what is drawn next is not faded
        p.end()
        return min((img.pixel(x, y) & 0xFF) for x in range(120) for y in range(60))
    if fill is None and darkest(1.0) > 200:
        pytest.skip("no font on this offscreen platform")
    assert darkest(1.0) < 60
    assert 110 < darkest(0.3) < 200         # (black text on a black box: both show)
