"""The 3D view: OpenCascade's own viewer drawing inside a Qt widget."""

import ctypes
import math
import sys

from OCP.AIS import AIS_InteractiveContext, AIS_Point, AIS_SelectionScheme, AIS_Shape
from OCP.Aspect import (
    Aspect_DisplayConnection,
    Aspect_GDM_Lines,
    Aspect_GFM_VER,
    Aspect_GT_Rectangular,
    Aspect_TOTP_LEFT_LOWER,
    Aspect_TypeOfMarker,
)
from OCP.Bnd import Bnd_Box
from OCP.BRep import BRep_Builder
from OCP.BRepBndLib import BRepBndLib
from OCP.collections import IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher as ShapeMap
from OCP.Geom import Geom_CartesianPoint
from OCP.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf
from OCP.Graphic3d import (
    Graphic3d_Camera,
    Graphic3d_MaterialAspect,
    Graphic3d_NameOfMaterial,
    Graphic3d_TypeOfLimit,
    Graphic3d_ZLayerId_Top,
    Graphic3d_ZLayerId_Topmost,
)
from OCP.OpenGl import OpenGl_GraphicDriver
from OCP.Prs3d import Prs3d_TypeOfHighlight
from OCP.Quantity import Quantity_Color, Quantity_TOC_sRGB
from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_VERTEX
from OCP.TopoDS import TopoDS_Compound
from OCP.V3d import V3d_Viewer, V3d_ZBUFFER
from PySide6.QtCore import QPointF, Qt, QTimer, Signal
from PySide6.QtWidgets import QWidget

from datum.naming import corners, sub_shapes

# Direction from the part towards the camera, and which way is up on screen.
VIEWS = {
    "Home": ((1, -1.4, 1), (0, 0, 1)),
    "Top": ((0, 0, 1), (0, 1, 0)),
    "Front": ((0, -1, 0), (0, 0, 1)),
    "Right": ((1, 0, 0), (0, 0, 1)),
}

DEGREES_PER_PIXEL = 0.4
EDGE_REACH = 5  # how many pixels away from an edge still counts as on it
CORNER_REACH = 8
CLICK_SLACK = 4  # mouse can wobble this many pixels and still count as a click


def color(hex_code: str) -> Quantity_Color:
    r, g, b = (int(hex_code[i : i + 2], 16) / 255 for i in (1, 3, 5))
    return Quantity_Color(r, g, b, Quantity_TOC_sRGB)


def native_window(display: Aspect_DisplayConnection, win_id: int):
    """Wrap the Qt widget's real system window so OpenCascade can draw in it."""
    if sys.platform == "win32":
        from OCP.WNT import WNT_Window

        capsule = ctypes.pythonapi.PyCapsule_New
        capsule.restype = ctypes.py_object
        capsule.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_void_p]
        return WNT_Window(capsule(win_id, None, None))

    from OCP.Xw import Xw_Window

    return Xw_Window(display, win_id)


class Viewer(QWidget):
    """Left drag spins, right or middle drag slides, wheel zooms, click picks a face or edge.

    Shift or Ctrl and click picks more than one.
    """

    picked = Signal(list)  # the picked OpenCascade faces and edges, and corners while measuring
    measure_done = Signal()  # Esc was pressed while measuring

    def __init__(self, parent=None):
        super().__init__(parent)
        # OpenCascade paints this widget itself, so Qt must keep its hands off.
        self.setAttribute(Qt.WidgetAttribute.WA_NativeWindow)
        self.setAttribute(Qt.WidgetAttribute.WA_PaintOnScreen)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setMinimumSize(320, 240)

        self._shape = None
        self._outlines = []
        self._guides = []
        self._preview = []
        self._before = None  # the camera before drawing started
        self.drawing = None  # a Sketcher, while something is being drawn
        self.measuring = False  # clicks pick corners too, and at most two things
        self.spot = None  # the point of the part that was clicked last
        self._chosen = 0
        self._corners = ShapeMap()  # only filled in while measuring
        self._last = QPointF()
        self._pressed_at = None
        self._dragging = False
        self._fitted = False
        self._size_tries = 0

        self._display = Aspect_DisplayConnection()
        self._driver = OpenGl_GraphicDriver(self._display)
        self.viewer = V3d_Viewer(self._driver)
        self.viewer.SetDefaultLights()
        self.viewer.SetLightOn()

        self.view = self.viewer.CreateView()
        self.window_handle = native_window(self._display, int(self.winId()))
        self.view.SetWindow(self.window_handle)
        if not self.window_handle.IsMapped():
            self.window_handle.Map()
        self.view.SetBgGradientColors(color("#39424e"), color("#1b2027"), Aspect_GFM_VER)
        self.view.TriedronDisplay(
            Aspect_TOTP_LEFT_LOWER, color("#ffffff"), 0.08, V3d_ZBUFFER
        )
        # Smooth edges, but only if the graphics can do it: asking for too much draws nothing.
        most = self._driver.InquireLimit(Graphic3d_TypeOfLimit.Graphic3d_TypeOfLimit_MaxMsaa)
        self.view.ChangeRenderingParams().NbMsaaSamples = 4 if most >= 4 else 0

        self.context = AIS_InteractiveContext(self.viewer)
        # "Local" means one face of the part, not the whole part.
        for kind, hex_code in (
            (Prs3d_TypeOfHighlight.Prs3d_TypeOfHighlight_LocalDynamic, "#7fd4ff"),
            (Prs3d_TypeOfHighlight.Prs3d_TypeOfHighlight_LocalSelected, "#ff9f43"),
        ):
            style = self.context.HighlightStyle(kind)
            style.SetColor(color(hex_code))
            style.SetDisplayMode(1)  # fill the face, not just its outline

        # Grid lines every 10 mm on the ground, 200 mm across.
        self.viewer.SetRectangularGridValues(0, 0, 10, 10, 0)
        self.viewer.SetRectangularGridGraphicValues(100, 100, 0)
        self.viewer.ActivateGrid(Aspect_GT_Rectangular, Aspect_GDM_Lines)
        self.set_view("Home")

    # --- what's shown -----------------------------------------------------

    def show_part(self, part) -> None:
        """Show this solid (or None), leaving the camera where it is."""
        first = self._shape is None
        if self._shape is not None:
            self.context.ClearSelected(False)
            self.context.Remove(self._shape, False)
            self._shape = None
        if part is not None:
            shape = AIS_Shape(part.wrapped)
            shape.SetMaterial(
                Graphic3d_MaterialAspect(
                    Graphic3d_NameOfMaterial.Graphic3d_NameOfMaterial_Plastified
                )
            )
            shape.SetColor(color("#9fb4c7"))
            shape.Attributes().SetFaceBoundaryDraw(True)
            # Faces must be made pickable right here: turning them on later finds nothing.
            faces = AIS_Shape.SelectionMode_s(TopAbs_FACE)
            self.context.Display(shape, 1, faces, False)  # 1 = solid, not wireframe
            edges = AIS_Shape.SelectionMode_s(TopAbs_EDGE)
            self.context.Activate(shape, edges)
            self.context.SetSelectionSensitivity(shape, edges, EDGE_REACH)
            if self.measuring:
                self._corners_too(shape)
            style = shape.Attributes()
            style.FaceBoundaryAspect().SetWidth(1.5)
            self._shape = shape
        self._chosen = 0
        self.picked.emit([])
        if first:
            self._fit()
        else:
            self.view.ZFitAll()
            self.view.Redraw()

    def _corners_too(self, shape) -> None:
        mode = AIS_Shape.SelectionMode_s(TopAbs_VERTEX)
        self.context.Activate(shape, mode)
        self.context.SetSelectionSensitivity(shape, mode, CORNER_REACH)
        self._corners.Clear()
        for corner in corners(shape.Shape()):
            self._corners.Add(corner)

    def measure(self, on, keep=False) -> None:
        """Start or stop measuring. `keep` leaves what's picked for the next tool."""
        self.measuring = on
        if self._shape is not None:
            if on:
                self._corners_too(self._shape)
            else:
                self.context.Deactivate(self._shape, AIS_Shape.SelectionMode_s(TopAbs_VERTEX))
        self.show_preview([], [])
        if not keep:
            self.clear_picked()
        if on:
            self.setFocus()

    def clear_picked(self) -> None:
        self.context.ClearSelected(False)
        self._chosen = 0
        self.picked.emit([])
        self.view.Redraw()

    def show_outlines(self, flats, guides=()) -> None:
        """Draw flat shapes as orange outlines on top of everything, and guides in blue."""
        first = not self._outlines and self._shape is None
        self._clear(self._outlines, self._guides)
        self._guides = self._show_lines([e for g in guides for e in g.edges()], "#62b6ff", 1.5)
        self._outlines = self._show_lines([e for f in flats for e in f.edges()], "#ff9f43", 3)
        if first and self._outlines:
            self._fit()
        else:
            self.view.ZFitAll()
            self.view.Redraw()

    def _clear(self, *groups) -> None:
        for shown in groups:
            for thing in shown:
                self.context.Remove(thing, False)

    def _show_lines(self, edges, hex_code, width, through=False) -> list:
        """Lines that can't be picked. `through` shows them even behind a wall."""
        if not edges:
            return []
        # One object for all of them: hundreds of separate ones are slow to draw.
        together, builder = TopoDS_Compound(), BRep_Builder()
        builder.MakeCompound(together)
        for edge in edges:
            builder.Add(together, edge.wrapped)
        shown = AIS_Shape(together)
        shown.SetColor(color(hex_code))
        shown.SetWidth(width)
        shown.SetZLayer(Graphic3d_ZLayerId_Topmost if through else Graphic3d_ZLayerId_Top)
        self.context.Display(shown, 0, -1, False)  # -1 = can't be picked
        return [shown]

    def show_preview(self, edges, marks, through=False) -> None:
        """What's being drawn or measured right now, and a cross on each point that matters."""
        self._clear(self._preview)
        self._preview = self._show_lines(edges, "#ffd166", 2, through)
        for mark in marks:
            point = AIS_Point(Geom_CartesianPoint(*mark))
            point.SetMarker(Aspect_TypeOfMarker.Aspect_TOM_PLUS)
            point.SetColor(color("#ffffff"))
            point.SetZLayer(Graphic3d_ZLayerId_Topmost if through else Graphic3d_ZLayerId_Top)
            self.context.Display(point, 0, -1, False)
            self._preview.append(point)
        self.view.Redraw()

    def show_sketch(self, groups, marks=()) -> None:
        """A sketch being edited: groups of (edges, colour, width), and its points as
        (x, y, z, colour). Drawn in front of the part, so nothing hides it."""
        self._clear(self._preview)
        self._preview = []
        for edges, hex_code, width in groups:
            self._preview += self._show_lines(edges, hex_code, width, through=True)
        for *spot, hex_code in marks:
            point = AIS_Point(Geom_CartesianPoint(*spot))
            point.SetMarker(Aspect_TypeOfMarker.Aspect_TOM_BALL)
            point.SetColor(color(hex_code))
            point.SetZLayer(Graphic3d_ZLayerId_Topmost)
            self.context.Display(point, 0, -1, False)
            self._preview.append(point)
        self.view.Redraw()

    def look_at(self, place) -> None:
        """Look straight at a flat face, until `look_back`."""
        camera = self.view.Camera()
        if self._before is None:
            self._before = Graphic3d_Camera(camera)
        camera.SetUp(gp_Dir(*place.up))
        camera.SetDirection(gp_Dir(*(-v for v in place.out)))
        camera.OrthogonalizeUp()
        self._fit()

    def look_back(self) -> None:
        """Return to how things looked before `look_at`."""
        if self._before is None:
            return
        self.view.Camera().Copy(self._before)
        self._before = None
        if self._shape is None:
            self._fit()
        else:
            self.view.ZFitAll()
            self.view.Redraw()

    def set_view(self, name: str) -> None:
        towards_camera, up = VIEWS[name]
        camera = self.view.Camera()
        camera.SetUp(gp_Dir(*up))
        camera.SetDirection(gp_Dir(*(-v for v in towards_camera)))
        camera.OrthogonalizeUp()
        self._fit()

    def _fit(self) -> None:
        # Fit the part only, so the big ground grid doesn't make it tiny.
        self.view.FitAll(self._part_box(), 0.35, False)
        self.view.ZFitAll()
        self.view.Redraw()

    def _part_box(self) -> Bnd_Box:
        box = Bnd_Box()
        shown = [self._shape] if self._shape is not None else self._outlines
        for shape in shown:
            BRepBndLib.Add_s(shape.Shape(), box)
        if not shown:  # nothing yet, so look at the middle of the grid
            box.Add(gp_Pnt(-50, -50, 0))
            box.Add(gp_Pnt(50, 50, 0))
        return box

    def graphics_info(self) -> str:
        """The graphics card and driver doing the drawing."""
        from OCP.collections import (
            IndexedDataMap_TCollection_AsciiString_TCollection_AsciiString as Details,
        )
        from OCP.Graphic3d import Graphic3d_DiagnosticInfo

        details = Details()
        self.view.DiagnosticInformation(
            details, Graphic3d_DiagnosticInfo.Graphic3d_DiagnosticInfo_Basic
        )
        found = {
            details.FindKey(i).ToCString(): details.FindFromIndex(i).ToCString()
            for i in range(1, details.Extent() + 1)
        }
        return "\n".join(
            f"{name}: {found.get(key, 'unknown')}"
            for name, key in (
                ("Made by", "GLvendor"),
                ("Graphics", "GLdevice"),
                ("OpenGL", "GLversion"),
            )
        )

    # --- camera -----------------------------------------------------------

    def spin(self, dx: float, dy: float) -> None:
        """Turn the camera around the part, keeping the ground level."""
        camera = self.view.Camera()
        centre = self._shape_centre()

        turn = gp_Trsf()
        turn.SetRotation(gp_Ax1(centre, gp_Dir(0, 0, 1)), math.radians(-dx * DEGREES_PER_PIXEL))
        camera.Transform(turn)

        # How high the camera looks down from: 90 is straight down, -90 straight up.
        height = math.degrees(math.asin(max(-1.0, min(1.0, -camera.Direction().Z()))))
        tilt = max(-90.0, min(90.0, height + dy * DEGREES_PER_PIXEL)) - height
        sideways = camera.Direction().Crossed(camera.Up())
        lean = gp_Trsf()
        lean.SetRotation(gp_Ax1(centre, sideways), math.radians(-tilt))
        camera.Transform(lean)

        self.view.ZFitAll()
        self.view.Redraw()

    def _shape_centre(self):
        low, high = self._part_box().CornerMin(), self._part_box().CornerMax()
        return gp_Pnt(
            (low.X() + high.X()) / 2, (low.Y() + high.Y()) / 2, (low.Z() + high.Z()) / 2
        )

    # --- picking ----------------------------------------------------------

    def _pixels(self, point: QPointF) -> tuple[int, int]:
        """Qt positions ignore Windows display scaling; OpenCascade needs real pixels."""
        ratio = self.devicePixelRatioF()
        return round(point.x() * ratio), round(point.y() * ratio)

    def aim(self, point: QPointF) -> None:
        """Light up what a click here would pick.

        On a face seen at a steep angle, OpenCascade thinks the face is in front
        of its own edge. An edge of the front face is what people mean, so it wins.
        While measuring, a corner of that face or edge wins over both.
        """
        self.context.MoveTo(*self._pixels(point), self.view, False)
        found = []
        self.context.InitDetected()
        while self.context.MoreDetected():
            owner = self.context.DetectedCurrentOwner()
            found.append(owner.Shape() if hasattr(owner, "Shape") else None)
            self.context.NextDetected()
        for _ in range(self._meant(found)):
            self.context.HilightNextDetected(self.view, False)
        self.view.RedrawImmediate()

    def _meant(self, found) -> int:
        """Which of the things under the mouse is meant: the front one, or a part of it."""
        real = [
            (place, shape) for place, shape in enumerate(found)
            if shape is not None
            and (shape.ShapeType() != TopAbs_VERTEX or self._corners.Contains(shape))
        ]
        if not real:
            return 0
        first, front = real[0]
        for kind in (TopAbs_VERTEX, TopAbs_EDGE):
            if front.ShapeType() == kind:
                return first
            borders = sub_shapes(front, kind)
            for place, shape in real:
                if any(shape.IsSame(part) for part in borders):
                    return place
        return first

    def pick(self, point: QPointF, more=False) -> None:
        """Pick what's under the mouse. `more` adds to what's picked already."""
        self.aim(point)
        if self.measuring and not self.context.HasDetected():
            self.clear_picked()  # clicking beside the part starts a new measurement
            return
        seen = self.context.MainSelector()
        self.spot = None
        if seen.NbPicked():
            spot = seen.PickedPoint(1)
            self.spot = spot.X(), spot.Y(), spot.Z()
        schemes = AIS_SelectionScheme
        self.context.SelectDetected(
            schemes.AIS_SelectionScheme_XOR if more else schemes.AIS_SelectionScheme_Replace
        )
        self.view.Redraw()
        found = []
        self.context.InitSelected()
        while self.context.MoreSelected():
            found.append(self.context.SelectedShape())
            self.context.NextSelected()
        self._chosen = len(found)
        self.picked.emit(found)

    def point_on(self, point: QPointF, place) -> tuple[float, float] | None:
        """Where the mouse is on a flat face, as its across and up positions in mm."""
        x, y, z, dx, dy, dz = self.view.ConvertWithProj(*self._pixels(point))
        towards = dx * place.out[0] + dy * place.out[1] + dz * place.out[2]
        if abs(towards) < 0.02:
            return None
        start = [o - p for o, p in zip(place.origin, (x, y, z))]
        far = sum(s * n for s, n in zip(start, place.out)) / towards
        return place.position((x + far * dx, y + far * dy, z + far * dz))

    def pixel_size(self) -> float:
        """How many mm one pixel of the mouse's movement covers."""
        return self.view.Convert(1000) / 1000 * self.devicePixelRatioF()

    def pixel_of(self, x, y, z) -> QPointF:
        """Where a point of the part is on screen."""
        across, down = self.view.Convert(x, y, z)
        ratio = self.devicePixelRatioF()
        return QPointF(across / ratio, down / ratio)

    # --- Qt events --------------------------------------------------------

    def paintEngine(self):
        return None

    def paintEvent(self, event):
        self._match_size()
        self.view.Redraw()

    def resizeEvent(self, event):
        self._size_tries = 0
        self._match_size()

    def _match_size(self) -> None:
        """Make the 3D picture the same size as the widget.

        Qt says "resized" before the system window has really changed, so
        OpenCascade can read the old size. Keep checking until they agree.
        """
        self.window_handle.DoResize()
        self.view.MustBeResized()
        wanted = self._pixels(QPointF(self.width(), self.height()))
        actual = self.window_handle.Size()
        if max(abs(a - w) for a, w in zip(actual, wanted)) > 1:
            if self._size_tries < 50:
                self._size_tries += 1
                QTimer.singleShot(10, self._match_size)
        elif not self._fitted and self.isVisible():
            self._fitted = True
            self._fit()

    def keyPressEvent(self, event):
        if self.drawing is not None and self.drawing.key(event):
            return
        if self.measuring and self.drawing is None and event.key() == Qt.Key.Key_Escape:
            self.measure_done.emit()
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event):
        if self.drawing is not None and event.button() == Qt.MouseButton.LeftButton:
            self.drawing.press(event)
            return
        self._last = self._pressed_at = event.position()
        self._dragging = False

    def mouseMoveEvent(self, event):
        position = event.position()
        if self.drawing is not None and (
            not event.buttons() or event.buttons() & Qt.MouseButton.LeftButton
        ):
            self.drawing.move(event)
            return
        if not event.buttons():
            self.aim(position)
            return
        if self._pressed_at is None:
            return
        if not self._dragging:
            if (position - self._pressed_at).manhattanLength() <= CLICK_SLACK:
                return
            self._dragging = True

        step = position - self._last
        self._last = position
        if event.buttons() & Qt.MouseButton.LeftButton:
            self.spin(step.x(), step.y())
        else:
            ratio = self.devicePixelRatioF()
            self.view.Pan(round(step.x() * ratio), round(-step.y() * ratio))

    def mouseReleaseEvent(self, event):
        if self.drawing is not None:
            if event.button() == Qt.MouseButton.LeftButton:
                self.drawing.release(event)
            self._pressed_at = None
            return
        if self._pressed_at is None:
            return  # this press belonged to a drawing that has just finished
        if event.button() == Qt.MouseButton.LeftButton and not self._dragging:
            extra = Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.ControlModifier
            more = self._chosen == 1 if self.measuring else bool(event.modifiers() & extra)
            self.pick(event.position(), more)
        self._pressed_at = None

    def wheelEvent(self, event):
        x, y = self._pixels(event.position())
        step = round(event.angleDelta().y() / 4)
        self.view.StartZoomAtPoint(x, y)
        self.view.ZoomAtPoint(0, 0, step, 0)
