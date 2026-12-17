"""The 3D view: OpenCascade's own viewer drawing inside a Qt widget."""

import ctypes
import math
import sys

from OCP.AIS import AIS_InteractiveContext, AIS_SelectionScheme, AIS_Shape
from OCP.Aspect import (
    Aspect_DisplayConnection,
    Aspect_GDM_Lines,
    Aspect_GFM_VER,
    Aspect_GT_Rectangular,
    Aspect_TOTP_LEFT_LOWER,
)
from OCP.Bnd import Bnd_Box
from OCP.BRep import BRep_Builder
from OCP.BRepBndLib import BRepBndLib
from OCP.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf
from OCP.Graphic3d import (
    Graphic3d_MaterialAspect,
    Graphic3d_NameOfMaterial,
    Graphic3d_TypeOfLimit,
    Graphic3d_ZLayerId_Top,
)
from OCP.OpenGl import OpenGl_GraphicDriver
from OCP.Prs3d import Prs3d_TypeOfHighlight
from OCP.Quantity import Quantity_Color, Quantity_TOC_sRGB
from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE
from OCP.TopoDS import TopoDS_Compound
from OCP.V3d import V3d_Viewer, V3d_ZBUFFER
from PySide6.QtCore import QPointF, Qt, QTimer, Signal
from PySide6.QtWidgets import QWidget

from datum.naming import sub_shapes

# Direction from the part towards the camera, and which way is up on screen.
VIEWS = {
    "Home": ((1, -1.4, 1), (0, 0, 1)),
    "Top": ((0, 0, 1), (0, 1, 0)),
    "Front": ((0, -1, 0), (0, 0, 1)),
    "Right": ((1, 0, 0), (0, 0, 1)),
}

DEGREES_PER_PIXEL = 0.4
EDGE_REACH = 5  # how many pixels away from an edge still counts as on it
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

    picked = Signal(list)  # the picked OpenCascade faces and edges

    def __init__(self, parent=None):
        super().__init__(parent)
        # OpenCascade paints this widget itself, so Qt must keep its hands off.
        self.setAttribute(Qt.WidgetAttribute.WA_NativeWindow)
        self.setAttribute(Qt.WidgetAttribute.WA_PaintOnScreen)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setMouseTracking(True)
        self.setMinimumSize(320, 240)

        self._shape = None
        self._outlines = []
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
            style = shape.Attributes()
            style.FaceBoundaryAspect().SetWidth(1.5)
            self._shape = shape
        self.picked.emit([])
        if first:
            self._fit()
        else:
            self.view.ZFitAll()
            self.view.Redraw()

    def show_outlines(self, flats) -> None:
        """Draw flat shapes as orange outlines on top of everything."""
        first = not self._outlines and self._shape is None
        for outline in self._outlines:
            self.context.Remove(outline, False)
        self._outlines = []
        lines = [edge.wrapped for flat in flats for edge in flat.edges()]
        if lines:
            # One object for all of them: hundreds of separate ones are slow to draw.
            together, builder = TopoDS_Compound(), BRep_Builder()
            builder.MakeCompound(together)
            for line in lines:
                builder.Add(together, line)
            outline = AIS_Shape(together)
            outline.SetColor(color("#ff9f43"))
            outline.SetWidth(3)
            outline.SetZLayer(Graphic3d_ZLayerId_Top)
            self.context.Display(outline, 0, -1, False)  # -1 = can't be picked
            self._outlines.append(outline)
        if first and self._outlines:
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
        """
        self.context.MoveTo(*self._pixels(point), self.view, False)
        found = []
        self.context.InitDetected()
        while self.context.MoreDetected():
            owner = self.context.DetectedCurrentOwner()
            found.append(owner.Shape() if hasattr(owner, "Shape") else None)
            self.context.NextDetected()
        if found and found[0] is not None and found[0].ShapeType() == TopAbs_FACE:
            borders = sub_shapes(found[0], TopAbs_EDGE)
            for place, shape in enumerate(found):
                if shape is not None and any(shape.IsSame(edge) for edge in borders):
                    for _ in range(place):
                        self.context.HilightNextDetected(self.view, False)
                    break
        self.view.RedrawImmediate()

    def pick(self, point: QPointF, more=False) -> None:
        """Pick what's under the mouse. `more` adds to what's picked already."""
        self.aim(point)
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
        self.picked.emit(found)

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

    def mousePressEvent(self, event):
        self._last = self._pressed_at = event.position()
        self._dragging = False

    def mouseMoveEvent(self, event):
        position = event.position()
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
        if event.button() == Qt.MouseButton.LeftButton and not self._dragging:
            extra = Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.ControlModifier
            self.pick(event.position(), more=bool(event.modifiers() & extra))
        self._pressed_at = None

    def wheelEvent(self, event):
        x, y = self._pixels(event.position())
        step = round(event.angleDelta().y() / 4)
        self.view.StartZoomAtPoint(x, y)
        self.view.ZoomAtPoint(0, 0, step, 0)
