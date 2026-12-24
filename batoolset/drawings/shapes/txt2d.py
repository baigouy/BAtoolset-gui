# TODO allow text for be written at an angle and determine it size then
from batoolset.settings.global_settings import set_UI # set the UI to qtpy
set_UI()
from batoolset.pyqts.tools import get_painter_transform_and_rotation
from batoolset.drawings.shapes.textorientation import get_angle
from batoolset.drawings.shapes.Position import Position
from qtpy import QtCore
from qtpy.QtCore import QRect
from qtpy.QtGui import QTextDocument, QTextOption
from qtpy.QtGui import QPainter, QImage, QColor, QFont, QBrush, QTransform
from qtpy.QtCore import QRectF, QPointF
import sys
from qtpy import QtGui
from qtpy.QtCore import Qt
from qtpy.QtWidgets import QApplication
from batoolset.drawings.shapes.rectangle2d import Rectangle2D
# log errors
from batoolset.tools.logger import TA_logger
logger = TA_logger()


def draw_document(doc, painter):
    """doc.drawContents(painter), but text with no colour of its own is black:
    drawContents takes it from the application palette, so on a dark UI theme
    (or Windows in dark mode) figure labels came out light grey on a white
    page, in exports too. A figure must not depend on the UI theme."""
    from qtpy.QtGui import QAbstractTextDocumentLayout, QPalette
    ctx = QAbstractTextDocumentLayout.PaintContext()
    palette = QPalette(ctx.palette)
    palette.setColor(QPalette.ColorRole.Text, QColor(0, 0, 0))
    ctx.palette = palette
    doc.documentLayout().draw(painter, ctx)


def _ink_rows(doc, oversample=4):
    """(top, bottom) of the drawn ink of *doc*, in its own coordinates: drawn
    alone at *oversample* x into a transparent image, the rows with any ink.
    None when nothing is drawn."""
    import numpy as np
    size = doc.documentLayout().documentSize()
    w, h = int(size.width() * oversample) + 4, int(size.height() * oversample) + 4
    if w <= 4 or h <= 4:
        return None
    image = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    painter.scale(oversample, oversample)
    draw_document(doc, painter)
    painter.end()
    ptr = image.constBits()
    ptr.setsize(image.sizeInBytes())
    alpha = np.frombuffer(ptr, np.uint8).reshape(h, image.bytesPerLine() // 4, 4)[:, :w, 3]
    rows = np.nonzero((alpha > 40).any(axis=1))[0]
    if not len(rows):
        return None
    return rows[0] / oversample, (rows[-1] + 1) / oversample


class TAText2D(Rectangle2D):

    # TODO add bg to it so that it can be drawn
    def __init__(self, text=None, doc=None, opacity=1.,x=None, y=None, fill_color=None, color=None, text_orientation='X',placement=Position(),range=None, is_letter=False,__version=1.0,*args, **kwargs):
        if doc is not None and isinstance(doc, QTextDocument):
            self.doc = doc
            self.doc.setDocumentMargin(0)  # important so that the square is properly placed
            # self.text = self.doc.toHtml()
        else:
            self.doc = QTextDocument()
            self.doc.setDocumentMargin(0) # important so that the square is properly placed

            textOption = self.doc.defaultTextOption()
            textOption.setWrapMode(QTextOption.NoWrap)
            self.doc.setDefaultTextOption(textOption)

            if text is not None:
                self.doc.setHtml(text)
                # self.setText(text)
            # else:
                # self.setText('')
            # self.text = text
        # self.isSet = True
        self.doc.adjustSize()
        size = self.getSize()

        super(TAText2D, self).__init__(x if x is not None else 0, y if y is not None else 0, size.width(), size.height())
        self.opacity = opacity
        self.immutable=True
        self.line_style = None # useless just for compat with other shapes
        if placement is not None:
            if not isinstance(placement, Position):
                placement = Position(placement)
        self.placement = placement
        self.fill_color = fill_color
        self.color = color
        self.text_orientation = text_orientation
        self.range = range # this will contain the spanning of text over several elements only used and useful for text rows
        self.__version = __version
        self.is_letter = is_letter
        # if x is not None:
        #     self.setX(x)
        # if y is not None:
        #     self.setY(y)

    def _layout_doc(self):
        """The document that is drawn and measured: a copy of self.doc at its true
        size on the page, its $…$ typeset as maths (batoolset.drawings.math_text).
        self.doc keeps the raw text: it is what is saved and edited."""
        # (cached in math_text, never on self: self is saved and copied)
        try:
            from batoolset.drawings.math_text import typeset_for
            return typeset_for(self, self.doc, on_page=True)
        except Exception:
            logger.error('could not typeset the maths in "' + self.doc.toPlainText() + '"')
            return self.doc

    def _letter_ink_shift(self):
        """How far up a plain top letter is drawn so that its ink top is the top
        of its box: the line box leaves room above every letter (more above
        'a', 'c', 'e'... than above 'b'), so letters sat low in the corner and
        not all at the same height. The gap to the panel edge is then
        image2d.EDGE_MARGIN, as on the left. 0 for other texts, letters on a
        box (centred in it) and bottom letters (aligned on the baseline)."""
        if not getattr(self, 'is_letter', False) or self.fill_color is not None:
            return 0.
        if self.placement is None or not self.placement.check_position('top'):
            return 0.
        if (self.text_orientation is not None and 'X' not in self.text_orientation) or self.theta:
            return 0.
        doc = self._layout_doc()
        text = doc.toPlainText().strip()
        if not text:
            return 0.
        key = ('shift', doc.toHtml())
        cache = TAText2D._ink_shift_cache
        if key not in cache:
            # measured on the document as drawn: font metrics did not match its
            # layout ("l" and "b" sat lower than "a", 2026-11-17)
            band = _ink_rows(doc)
            cache[key] = max(0., band[0]) if band else 0.
        return cache[key]

    _ink_shift_cache = {}

    BOX_PAD = 0.1     # padding of a letter's box, as a fraction of its line height
    # 'uniform': cap height to baseline for every letter; 'hug': the letter's own ink
    # (its top where it is without a box); 'line': the old full line box
    LETTER_BOX = 'hug'      # the letter stays where it is without a box (user, 2026-11-17)

    def _boxed_letter_band(self):
        """(top, bottom) of the box drawn behind a top letter, in its document
        coordinates: from the font's cap height (or the letter's own top, if
        higher) to the baseline (or its descender, for g, j, p, q, y), padded.
        The same band for every plain letter, so the boxes of a, b, c... match.
        None when the old full-line box applies (other texts, bottom letters,
        rotated text).

        User, 2026-11-17: after a black background was added to the letters "all
        the letters went slightly down": the box was the whole line box, flush in
        the corner, and the letter was no longer lifted to the top (see
        _letter_ink_shift), so a lowercase letter sat low under a band of empty
        black."""
        if not getattr(self, 'is_letter', False) or self.fill_color is None or self.LETTER_BOX == 'line':
            return None
        if self.placement is None or not self.placement.check_position('top'):
            return None
        if (self.text_orientation is not None and 'X' not in self.text_orientation) or self.theta:
            return None
        doc = self._layout_doc()
        text = doc.toPlainText().strip()
        if not text:
            return None
        key = ('band', self.LETTER_BOX, doc.toHtml())
        cache = TAText2D._ink_shift_cache
        if key not in cache:
            # measured on the document as drawn: font metrics did not match its
            # layout (the box came out taller than the line)
            probe = doc.clone()
            if self.LETTER_BOX == 'uniform':
                from qtpy.QtGui import QTextCursor
                cursor = QTextCursor(probe)
                cursor.movePosition(QTextCursor.MoveOperation.End)
                cursor.insertText('H')          # cap height and baseline, in the same format
            band = _ink_rows(probe)
            if band is None:
                return None
            top, bottom = band
            # from the font size, not the letter: an "l" got more than an "a"
            pad = self.BOX_PAD * probe.documentLayout().documentSize().height()
            cache[key] = (top - pad, bottom + pad)
        return cache[key]

    def ink_extent(self):
        """(top, bottom) of what this text shows (its ink, or its box when it has
        one), below its rect top, as draw() places it; None when it cannot tell
        (rotated or vertical text). Used to stack corner texts by what is seen."""
        if (self.text_orientation is not None and 'X' not in self.text_orientation) or self.theta:
            return None
        band = self._boxed_letter_band()
        if band is not None:
            return 0., band[1] - band[0]
        doc = self._layout_doc()
        size = doc.documentLayout().documentSize()
        if self.fill_color is not None:
            # the old full-line box behind other texts: the box is what shows
            return 0., size.height()
        key = ('ink', doc.toHtml())
        cache = TAText2D._ink_shift_cache
        if key not in cache:
            cache[key] = _ink_rows(doc)
        rows = cache[key]
        if rows is None:
            return None
        offset = (self.height() - size.height()) / 2 - self._letter_ink_shift()
        return offset + rows[0], offset + rows[1]

    def set_range(self, range):
        # this is the range of labels in text rows
        self.range = range

    def set_opacity(self, opacity):
        self.opacity = opacity

    def setText(self, html):
        self.doc.setHtml(html)
        # self.doc.adjustSize()
        # size = self.getSize()
        # self.setWidth(size.width())
        # self.setHeight(size.height())
        self.setDoc(self.doc)
        # self.text = html

    def setDoc(self, doc):
        self.doc = doc
        self.doc.setDocumentMargin(0)
        self.doc.adjustSize()
        size = self.getSize()
        self.setWidth(size.width())
        self.setHeight( size.height())
        # self.text = self.getHtmlText()

    def draw(self, painter, draw=True, parent=None):
        if draw:
            self.scale=1 # TODO FIX THIS BETTER TATEXT SHOULD NEVER BE RESCALED just a hack so that the scale is always preserved (importantly the square is properly positioned but the text is not (probably needs be cntered on the rect center) no big deal I guess
            # LaTeX "PDF+LaTeX" export renders the graphics with text suppressed so
            # the text can be typeset by LaTeX; the rect/size is left untouched so the
            # parent's placement is unaffected and the overlay coordinates stay correct
            if getattr(self, '_latex_hide', False):
                return
            painter.save()
            if self.opacity is not None:
                painter.setOpacity(painter.opacity() * self.opacity)

            # transform = QTransform()
            # transform.rotate(0)  # Rotate 45 degrees clockwise
            # painter.setWorldTransform(transform)


            # Get the rotation angle of the transform
            # Get the current transformation and rotation

            # transform, rotation_angle = get_painter_transform_and_rotation(painter) # this is ok --> this is 0
            # print(f"Current transformation matrix: {transform}")
            # print(f"Current rotation angle: {rotation_angle:.2f} degrees")

            painter.setPen(Qt.NoPen)
            painter.setBrush(Qt.NoBrush)

            # Get the current clip rect of the painter
            # current_clip_rect = painter.clipBoundingRect()
            # print('current_clip_rect',current_clip_rect)

            # print('self.placement, self.placement.isEmpty()',self.placement, self.placement.isEmpty())

            rect_to_plot = self.getRect(scale=True)
            if self.placement is  None or self.placement.isEmpty():
            # if True:
                # painter.setClipRect(self.getRect(scale=True)) # in fact this is needed to get text to work!!! # DO NOT DO THIS OTHERWISE THE TEXT IS NOT CLIPPED WHICH IS NOT WHAT I WANT!!!!
                # if text --> need center v or h --> TODO
            # else:
                rect_to_plot = self.getRect(scale=True)

                if parent is not None and parent.scale is not None and parent.scale != 1:
                    rect_to_plot = QRectF(rect_to_plot.x() / parent.scale, rect_to_plot.y() / parent.scale, rect_to_plot.width() / parent.scale,rect_to_plot.height() / parent.scale)
                    # neo
                    # rect_to_plot = self.getRect(scale=True)
                    # rect_to_plot.setX(rect_to_plot.x()/parent.scale)
                    # rect_to_plot.setY(rect_to_plot.y()/parent.scale) # now this shit is huge
                    # somehow this is required for text but why ????

                # print('rect_to_plot', rect_to_plot)
                if parent is not None:
                    rect_to_plot = rect_to_plot.translated(parent.topLeft())
                # print('rect_to_plot2',rect_to_plot)

            #DEBUG
            if False:
                painter.setPen(QtCore.Qt.red)
                painter.drawRect(rect_to_plot)

            band = self._boxed_letter_band()
            # do not move this, this is where the fill color should be applied
            if self.fill_color is not None and band is None:
                # if isinstance(self.fill_color, QColor):
                #     self.fill_color = self.fill_color.rgb() & 0xFFFFFF

                # print(self, self.fill_color, 'inside drawing')

                # somehow the rect pos is completely wrong

                # painter.setPen(QtCore.Qt.red)
                painter.setBrush(QBrush(QColor(self.fill_color)))
                painter.save()

                # all seems to be fixed now but allI do here is totally crazy -−> DO A CLEAN FIX OF THE STUFF SOME DAY
                rect2 =QRectF(rect_to_plot.x(), rect_to_plot.y(), rect_to_plot.width(), rect_to_plot.height())
                text_width = self._layout_doc().documentLayout().documentSize().width()
                text_height = self._layout_doc().documentLayout().documentSize().height()
                # very dirty fix I have to fix all more poperly some day this is totally abnormal that I have to do all of this !!! --< now that fixes the size but not the position --> somehow I am missing something still
                rect2.setWidth(text_width)
                rect2.setHeight(text_height)





                # this is not totally ok
                if self.text_orientation is not None and not 'X' in self.text_orientation:
                    # painter.translate(rect_to_plot.center())
                    # painter.rotate(90)
                    # painter.translate(-(rect_to_plot.center()))
                    # painter.translate(-)
                    painter.translate(rect_to_plot.topLeft())
                    painter.translate(rect_to_plot.height(), 0)
                    painter.rotate(get_angle(self.text_orientation))
                    painter.translate(-rect_to_plot.topLeft())  # presque -−> doit etre aligne au coin gaughe


                # else:
                painter.translate(rect_to_plot.center() - rect2.center())


                painter.drawRect(rect2)
                painter.restore()
                # self.doc.drawContents(painter)

                # this is positioned properly so why isn't text positioned there too!!! ???

            # self.doc.drawContents(painter)

            # if self.theta is not None and self.theta != 0:
            if self.theta is not None and self.theta != 0:
              # I have added support for rotation to that maybe I will need something smarter if rotation 90 degrees or flips and images no same width and height
              painter.translate(rect_to_plot.center())
              painter.rotate(self.theta)
              painter.translate(-rect_to_plot.center())

            if  self.text_orientation is not None and not 'X' in self.text_orientation: # self.text_orientation is not None: #  and not 'X' in self.text_orientation
                # very good -> that does the job --> the only thing is that of course it selection is not correct --> need fix it
                painter.translate(rect_to_plot.topLeft())
                painter.translate(rect_to_plot.height(), 0)
                painter.rotate(get_angle(self.text_orientation))
                painter.translate(-rect_to_plot.topLeft()) # presque -−> doit etre aligne au coin gaughe
                # painter.translate(rect_to_plot.height(),0) # presque -−> doit etre aligne au coin gaughe

            # self.doc.drawContents(painter)
            # if True: #TODO remove that debug only
            #     painter.drawRect(rect_to_plot)

            # if False:
            painter.translate(rect_to_plot.x(), rect_to_plot.y())



            if False:
                text_width = self.doc.documentLayout().documentSize().width()
                text_height = self.doc.documentLayout().documentSize().height()
                # rect_of_doc = self.doc.documentRect()
                painter.setClipRect(QRectF(rect_to_plot.x(), rect_to_plot.y(),min(text_width, rect_to_plot.width()),min(text_height, rect_to_plot.height())))



            if True:
                text_width = self._layout_doc().documentLayout().documentSize().width()
                text_height = self._layout_doc().documentLayout().documentSize().height()
                # print('text_width, text_height',text_width, text_height, rect_to_plot, 'BINGO BINGO2')
                painter.translate((rect_to_plot.width()-text_width)/2, (rect_to_plot.height()-text_height)/2) # le bug est bien ici --> somehow the rect is still not correct and wrongly scaled --> what is the bug ?


                # with that the rect size is ok but the position is completely crap
                # if self.fill_color:
                #     text_width = self.doc.documentLayout().documentSize().width()
                #     text_height = self.doc.documentLayout().documentSize().height()
                #     # very dirty fix I have to fix all more poperly some day this is totally abnormal that I have to do all of this !!! --< now that fixes the size but not the position --> somehow I am missing something still
                #     rect_to_plot.setWidth(text_width)
                #     rect_to_plot.setHeight(text_height)
                #     painter.setBrush(QBrush(QColor(self.fill_color)))
                #     painter.drawRect(rect_to_plot)

            # painter.translate(self.x()+self.width()/2., self.y()+self.height()/2.) # if I do that the square and the

            # here I need a cliprect of just the size of the stuff and not even that but the intersection with the parent
            # painter.translate(-rect_to_plot.center())

            # shall I get the rect of the doc and see if it fits the other otherwise probably I need to center it at least I can check that


            # not 'X' in self.text_orientation
            if self.text_orientation and '-' in self.text_orientation:# self.text_orientation and '-' in self.text_orientation:
                painter.rotate(180) # ok but the pb is then I need to shift it back again
                painter.translate(-rect_to_plot.width(), -rect_to_plot.height())

            # painter.setWorldTransform(QTransform())
            #
            # transform, rotation_angle = get_painter_transform_and_rotation(painter) # this is ok --> this is 0
            # print(f"DEBUG Current transformation matrix: {transform}")
            # print(f"Current rotation angle: {rotation_angle:.2f} degrees")
            # print(self.text_orientation, '-->',get_angle(self.text_orientation)) # NO BUG IS THERE YET RANDOM ....
            # painter.resetTransform()
            if band is not None:
                # a box that hugs the letter, its top where the box's top was (the
                # corner): the text moves up by the empty part of the line above it
                top, bottom = band
                painter.translate(0, -top)
                painter.save()
                painter.setPen(Qt.NoPen)
                painter.setBrush(QBrush(QColor(self.fill_color)))
                painter.drawRect(QRectF(0, top, self._layout_doc().documentLayout().documentSize().width(),
                                        bottom - top))
                painter.restore()
            else:
                painter.translate(0, -self._letter_ink_shift())
            draw_document(self._layout_doc(), painter)








            painter.restore()
            # maybe activate this upon debug
            # painter.save()
            # painter.setPen(QtCore.Qt.red)
            # painter.drawRect(self)
            # painter.restore()

    # def set_to_scale(self, factor): # this object should not be rescalable
        # raise Exception('this should not be called --> this creates a bug because the size fo this object is immutable')
        # self.scale = 1

    def boundingRect(self): # is that ok also
        return self

    def getSize(self): # is that ok ???
        return self._layout_doc().size()

    def getWidth(self):
        return self.boundingRect().width()

    def getHeight(self):
        return self.boundingRect().height()

    def setText(self, text):
        self.doc.setHtml(text)
        # size = self.size()
        # self.setWidth(size.width(), size.height())
        self.setDoc(self.doc)

    # def sync_text(self): # TODO always make sure to call this whenever a change to the text is made -−> will ease the serialization
    #     self.text = self.getHtmlText()

    def getRect(self,*args, **kwargs):
        # print('self.scale of the text', self.scale)

        text_width = self._layout_doc().documentLayout().documentSize().width()
        text_height = self._layout_doc().documentLayout().documentSize().height()
        # if args:
        if args or kwargs:
            rect = QRectF(self.x()*self.scale, self.y()*self.scale, text_width, text_height)
            if self.text_orientation is not None and not 'X' in self.text_orientation and 'all' in kwargs:
                # turned 90° about its top-left then moved right by its height:
                # the same corner, width and height swapped. (Mapping rect.toRect()
                # rounded to whole pixels at its current position, so one label
                # measured 15 or 16 px depending on where it was: undo/redo and
                # reopening changed the row — monkey seed 149.)
                rect = QRectF(rect.x(), rect.y(), text_height, text_width)
            return rect
        else:
            # if args or kwargs:
            return QRectF(self.x(), self.y(), text_width, text_height)

    def width(self, *args, **kwargs):
        return self.getRect(*args, **kwargs).width()

    def height(self, *args, **kwargs):
        return self.getRect(*args, **kwargs).height()

    # def getRect(self,*args, **kwargs):
    #     if args or kwargs:
    #         if 'all' in kwargs:
    #             # print('in there!')
    #             # rect_to_plot = QRectF(*super().getRect())#QRectF(self.x(), self.y(), self.width() / self.scale, self.height() / self.scale)
    #             rect_to_plot = QRectF(self.x(), self.y(), self.width() / self.scale, self.height() / self.scale)
    #             center = rect_to_plot.center()
    #             if self.theta:
    #                 # t = QTransform().translate(center.x(), center.y()).rotate(self.theta).translate(-center.x(),-center.y())
    #                 # rotatedRect = t.mapToPolygon(rect_to_plot.toRect())  # // mapRect() returns the bounding rect
    #                 t = QTransform().translate(center.x(), center.y()).rotate(self.theta).translate(-center.x(),
    #                                                                                                 -center.y())
    #                 rotatedPolygon = t.mapToPolygon(rect_to_plot.toRect())  # Map the rectangle to a rotated polygon
    #
    #                 # Create a QRectF from the bounding rectangle of the rotated polygon
    #                 rotatedRect = QRectF(rotatedPolygon.boundingRect())
    #             else:
    #                 return rect_to_plot
    #             try:
    #                 return QRectF(rotatedRect.boundingRect())
    #             except:
    #                 return rotatedRect
    #             # return QRectF(self.x(), self.y(), self.width() / self.scale, self.height() / self.scale)
    #         else:
    #             # default to scaled object
    #             return QRectF(self.x(), self.y(), self.width()/self.scale, self.height()/self.scale)

    # def __getstate__(self):
    #     # Return a dictionary containing the state of the object
    #     return {'text': self.getHtmlText()}
    #
    # def __setstate__(self, state):
    #     # Set the state of the object from the dictionary
    #     self.setText(state['text'])

    # shall I rather compute its size including the roitation so that it never gets truncated --> that does make sense -−> need compute the bounds of the rotated stuff
    # and the incompressible size should also depend on that

    # def getIncompressibleWidth(self):
    #     # TODO in fact take the rotated size --> much smarter here --> see how I can do
    #     return self.width()
    #
    # def getIncompressibleHeight(self):
    #     return self.height()
    #
    # def get_incompressible_size(self, axis=None):
    #     # if True:
    #     #     return self.width()
    #     # if self.theta is not None:
    #         # get width and or height
    #     if axis:
    #         if axis == 'X':
    #             return self.getIncompressibleWidth()
    #         else:
    #             return self.getIncompressibleHeight()

    def setTopLeft(self, *args):
        if args:
            # cur_top_left = self.topLeft()
            # print('cur_top_left', cur_top_left, args)
            if len(args)==1:
            #     # assume a QpointF
                self.moveTo(args[0].x(), args[0].y())
            elif len(args) == 2:
                self.moveTo(QPointF(args[0], args[1]))
            # self.update_bounds()
            # elif len(args)==2:
            #     for img in self.content:
            #         img.moveTopLeft(QPointF(args[0], args[1]))
            # else:
            #     # logger.error('invalid args for top left')
            #     print('invalid args for top left')


    # def set_P1(self, *args):
    #     if not args:
    #         logger.error("no coordinate set...")
    #         return
    #     if len(args) == 1:
    #         self.moveTo(args[0].x(), args[0].y())
    #     else:
    #         self.moveTo(QPointF(args[0], args[1]))
    #
    # def get_P1(self):
    #     return QPointF(self.x(), self.y())

    def getPlainText(self):
        return self.doc.toPlainText()

    def getHtmlText(self):
        return self.doc.toHtml()

    def __repr__(self):
        class_name = type(self).__name__
        memory_address = hex(id(self))
        return f"{class_name}-{memory_address}"

    def to_dict(self):
        x = self.x()
        y = self.y()
        # width = self.width()
        # height = self.height()

        # Create a dictionary representation of the values of the super object
        output_dict = {
            'x': x,
            'y': y,
            'text': self.getHtmlText(),

            # 'width': width,
            # 'height': height,
            # 'args':self.filename,
            # 'filename':self.filename,
        }

        # print(output_dict)
        # Update the dictionary with the __dict__ of Rectangle2D
        output_dict.update(self.__dict__) # not smart because overrides the outputdict

        output_dict['range']=self.range if self.range is None else str(self.range) # force convert it to text]


        return output_dict

if __name__ == '__main__':
    # this could be a pb ...
    app = QApplication(sys.argv)# IMPORTANT KEEP !!!!!!!!!!!

    # window = MyWidget()
    # window.show()

    # ça marche car ça override la couleur par defaut du truc
    # c'est parfait et 2000X plus facile que ds java --> cool

    html = '''
<!DOCTYPE html>
<html>
  <head>
    <title>Font Face</title>
  </head>
  <body>
    <font color="red">
      <font face="Symbol" size="5">Symbol</font><br />
      <font face="Times New Roman" size="5">Times New Roman</font><br />
      <font face="Verdana" size="5">Verdana</font><br />
      <font face="Comic Sans MS" size="5">Comic Sans MS</font><br />
      <font face="WildWest" size="5">WildWest</font><br />
      <font face="Bedrock" size="5">Bedrock</font><br />
    </font>
  </body>
</html>
'''

    # html = "<font color=blue size=24>this is a test<sup>2</sup><br></font><font color=green size=12>continued<sub>1</sub><br></font><font color=white size=12>test greek <font face='Symbol' size=32>a</font> another &alpha;<font face='Arial' color='Orange'>I am a sentence!</font>"
    text = TAText2D(html)

    # hexagon.append(QPointF(10, 20))
    print(text)

    # print(hexagon.translate(10, 20)) # why none ???
    # translate and so on can all be saved...

    image = QImage('/E/Sample_images/sample_images_PA/mini/focused_Series012/handCorrection.png')
    # image = QImage(QSize(400, 300), QImage.Format_RGB32)
    painter = QPainter()
    painter.begin(image)
    # painter.setOpacity(0.3);
    painter.drawImage(0, 0, image)
    painter.setPen(QtCore.Qt.blue)
    text.opacity = 0.7
    painter.translate(10, 20)
    painter.setPen(QColor(168, 34, 3))

    text.draw(painter) # ça marche pourrait overloader ça avec du svg

    painter.drawRect(text)# try to draw the bounds

    # painter.setPen(QtCore.Qt.green)
    # painter.setFont(QFont('SansSerif', 50))


    painter.setFont(QFont('Decorative', 10))
    painter.drawText(256, 256, "this is a test")

# nothing works it just doesn't draw for unknown reason ????
#     painter.drawText(QRect(60,60,256,256), Qt.AlignCenter, "this is a test")

    painter.setPen(QtGui.QColor(0, 255, 255)) # colors are weird !!!
    # painter.drawText(20, 20, "MetaGenerator") # fait planter le soft --> pkoi exit(139) ...
    painter.drawText(QRect(60,60,256,256), Qt.AlignCenter, "Text centerd in the drawing area")

    # painter.drawText(QRect(100, 100, 200, 100), "Text you want to draw...");
    print('here')
    painter.end()

    # image = QImage(QSize(400, 300), QImage::Format_RGB32);
    # QPainter
    # painter( & image);
    # painter.setBrush(QBrush(Qt::green));
    # painter.fillRect(QRectF(0, 0, 400, 300), Qt::green);
    # painter.fillRect(QRectF(100, 100, 200, 100), Qt::white);
    # painter.setPen(QPen(Qt::black));


    # painter.save()
    # painter.setCompositionMode(QtGui.QPainter.CompositionMode_Clear)
    # painter.eraseRect(r)
    # painter.restore()
    print('saving', '/E/trash//test_pyQT_draw_text.png')
    image.save('/E/trash/test_pyQT_draw_text.png', "PNG")


    # split text and find bounding rect of the stuff --> so that it is well positioned
    # or do everything in svg and just show what's needed ???

    #pas mal TODO faire une classe drawsmthg qui dessine n'importe quelle forme que l'on lui passe avec des parametres de couleur, transparence, ...

    # tt marche aps mal ça va très vite
    sys.exit(0)
