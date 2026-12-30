"""색·글꼴·부품. 하늘탭과 같은 모양: 하늘 위에 반투명 유리를 얹고, 고른 것만 밤하늘색으로 칠한다."""
import ctypes
import datetime
import os
import sys

from PySide6.QtCore import (
    QByteArray,
    QEasingCurve,
    QEvent,
    QRectF,
    QSize,
    Qt,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import QColor, QFontMetrics, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QAbstractButton,
    QButtonGroup,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

FONTS = ["Noto Sans KR", "Noto Sans CJK KR", "Malgun Gothic", "Apple SD Gothic Neo", "Segoe UI"]

# 0xAARRGGBB — 하늘탭 src/Look.cs 와 같은 값
LIGHT = dict(
    Ink=0xFF111A33, InkDim=0xB3111A33, Glass=0xA6FFFFFF, Bar=0x80FFFFFF, Line=0x73FFFFFF, Rule=0x14111A33,
    Field=0xB8FFFFFF, Hover=0x59FFFFFF, Active=0xFF111A33, ActiveInk=0xFFFFFFFF, Track=0x33111A33,
    Knob=0xFFFFFFFF, Menu=0xFFFFFFFF, MenuHover=0x12111A33, Coral=0xFFD9423F, Good=0xFF0B7A5C, Focus=0xFF4C9BEA,
)
DARK = dict(
    Ink=0xFFF3F5FC, InkDim=0xADF3F5FC, Glass=0xA62F3966, Bar=0xB3343E6C, Line=0x1FFFFFFF, Rule=0x14FFFFFF,
    Field=0x1FFFFFFF, Hover=0x1AFFFFFF, Active=0xFFF3F5FC, ActiveInk=0xFF111A33, Track=0x38FFFFFF,
    Knob=0xFF8E98C4, Menu=0xFF1C2549, MenuHover=0x1FFFFFFF, Coral=0xFFE4574F, Good=0xFF6FD6B4, Focus=0xFF4C9BEA,
)
palette = dict(LIGHT)


def color(name):
    return QColor.fromRgba(palette[name])


def _css(name):
    c = color(name)
    return f"rgba({c.red()},{c.green()},{c.blue()},{c.alpha()})"


def resource(*parts):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, *parts)


def stylesheet():
    c = {name: _css(name) for name in palette}
    return f"""
    * {{ color: {c['Ink']}; font-size: 14px; }}
    QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: 0; }}
    #sheet {{ background: {c['Glass']}; border: 1px solid {c['Line']}; border-radius: 28px; }}
    #dialog {{ background: {c['Menu']}; border: 1px solid {c['Line']}; border-radius: 28px; }}
    #rule {{ background: {c['Rule']}; border: 0; }}
    #title {{ font-size: 20px; font-weight: 500; }}
    #name {{ font-size: 15px; font-weight: 500; }}
    #dim {{ font-size: 12.5px; color: {c['InkDim']}; }}

    QPushButton {{ border: 2px solid transparent; border-radius: 19px; padding: 0 16px;
                   min-height: 34px; max-height: 34px; font-weight: 500; }}
    QPushButton[kind="solid"] {{ background: {c['Active']}; color: {c['ActiveInk']}; }}
    QPushButton[kind="soft"] {{ background: {c['Field']}; }}
    QPushButton[kind="danger"] {{ background: {c['Coral']}; color: white; }}
    QPushButton:focus {{ border-color: {c['Focus']}; }}
    QPushButton:disabled {{ color: {c['InkDim']}; background: {c['Track']}; }}
    QPushButton[kind="pill"] {{ background: transparent; border-radius: 17px; padding: 0 16px;
                                min-height: 30px; max-height: 30px; }}
    QPushButton[kind="pill"]:checked {{ color: {c['ActiveInk']}; }}
    QPushButton[tall="true"] {{ min-height: 42px; max-height: 42px; border-radius: 23px; padding: 0 24px; font-size: 15px; }}

    QLineEdit {{ background: {c['Field']}; border: 1.5px solid transparent; border-radius: 14px;
                 padding: 0 12px; min-height: 38px; max-height: 38px;
                 selection-background-color: {c['Focus']}; selection-color: white; }}
    QLineEdit:focus {{ border-color: {c['Ink']}; }}

    QMenu {{ background: {c['Menu']}; border: 1px solid {c['Rule']}; border-radius: 18px; padding: 6px; }}
    QMenu::item {{ padding: 9px 22px 9px 14px; border-radius: 12px; }}
    QMenu::item:selected {{ background: {c['MenuHover']}; }}
    QToolTip {{ background: {c['Menu']}; color: {c['Ink']}; border: 1px solid {c['Rule']}; padding: 5px 8px; font-size: 12.5px; }}

    QScrollBar:vertical {{ background: transparent; width: 9px; margin: 0; }}
    QScrollBar::handle:vertical {{ background: {c['Track']}; border-radius: 2px; min-height: 36px; margin: 0 2px; }}
    QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; height: 0; }}
    """


# ───── 그림 ─────
ICONS = {
    "gear": '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-2.8 1.17V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 7.2 19.7l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06A1.65 1.65 0 0 0 3.2 14H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.3 7.2l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06A1.65 1.65 0 0 0 10 3.2V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 2.8 1.17l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06A1.65 1.65 0 0 0 20.8 10H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/>',
    "back": '<path d="M19 12H5M11 6l-6 6 6 6"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4"/>',
    "moon": '<path d="M20.5 14.2A8.5 8.5 0 1 1 9.8 3.5a7 7 0 0 0 10.7 10.7z"/>',
    "close": '<path d="M6 6l12 12M18 6L6 18"/>',
    "folder": '<path d="M3 7a2 2 0 0 1 2-2h4l2 2.5h8a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    "file": '<path d="M13.5 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8.500zM13.500 3v5.500H19"/>',
    "refresh": '<path d="M20 11a8 8 0 1 0-2.300 6.300M20 4.500V11h-6.500"/>',
    "chevron": '<path d="M7 10l5 5 5-5"/>',
}


def icon_pixmap(name, ink, size, ratio):
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke-width="1.6" '
        f'stroke-linecap="round" stroke-linejoin="round" stroke="{ink.name()}" stroke-opacity="{ink.alphaF():.3f}">'
        f"{ICONS[name]}</svg>"
    )
    pixmap = QPixmap(QSize(size, size) * ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    QSvgRenderer(QByteArray(svg.encode())).render(painter)
    painter.end()
    pixmap.setDevicePixelRatio(ratio)
    return pixmap


def app_icon():
    """작업 표시줄 아이콘: 낮 하늘 위의 내려받기 화살표."""
    icon = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.GlobalColor.transparent)
        p = QPainter(pixmap)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        fill = QLinearGradient(0, 0, 0, size)
        fill.setColorAt(0, QColor("#2F78C4"))
        fill.setColorAt(1, QColor("#A3CBEA"))
        p.setBrush(fill)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(QRectF(0, 0, size, size), size * 0.26, size * 0.26)
        pen = QPen(QColor("white"), size * 0.09)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        path = QPainterPath()
        for start, *rest in (((0.5, 0.24), (0.5, 0.6)), ((0.34, 0.46), (0.5, 0.62), (0.66, 0.46)), ((0.3, 0.77), (0.7, 0.77))):
            path.moveTo(start[0] * size, start[1] * size)
            for x, y in rest:
                path.lineTo(x * size, y * size)
        p.drawPath(path)
        p.end()
        icon.addPixmap(pixmap)
    return icon


# ───── 하늘 ─────
SKIES = [("auto", "지금 시각에 맞춰"), ("dawn", "새벽"), ("day", "낮"), ("dusk", "노을"), ("night", "밤")]
_sky_images = {}


def sky_image(name):
    if name not in _sky_images:
        _sky_images[name] = QPixmap(resource("assets", "sky", f"{name}.jpg"))
    return _sky_images[name]


def sky_mix(sky, hour=None):
    """고른 하늘 → (바탕 그림, 겹칠 그림, 겹치는 정도)."""
    if sky != "auto":
        return sky, sky, 0.0
    if hour is None:
        now = datetime.datetime.now()
        hour = now.hour + now.minute / 60
    hours = (0, 5, 6.5, 9, 16, 18.3, 20.3, 24)
    names = ("night", "night", "dawn", "day", "day", "dusk", "night", "night")
    for i in range(len(hours) - 1):
        if hour <= hours[i + 1]:
            k = (hour - hours[i]) / (hours[i + 1] - hours[i])
            return names[i], names[i + 1], k * k * (3 - 2 * k)
    return "night", "night", 0.0


def is_dark(sky, hour=None):
    first, second, k = sky_mix(sky, hour)
    return (second if k > 0.5 else first) == "night"


def cover(painter, rect, pixmap, opacity=1.0):
    """비율을 지키며 칸을 가득 채워 그린다."""
    if pixmap.isNull():
        painter.fillRect(rect, QColor("#5FA0DC"))
        return
    scale = max(rect.width() / pixmap.width(), rect.height() / pixmap.height())
    w, h = rect.width() / scale, rect.height() / scale
    painter.setOpacity(opacity)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    painter.drawPixmap(rect, pixmap, QRectF((pixmap.width() - w) / 2, (pixmap.height() - h) / 2, w, h))
    painter.setOpacity(1.0)


class SkyWidget(QWidget):
    """창 바탕. 하늘을 바꾸면 부드럽게 넘어간다."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.sky = "day"
        self._scene = None
        self._old = None
        self._fade = 1.0
        self._anim = animation(self, 420, self._step)

    def _step(self, value):
        self._fade = value
        if value >= 1:
            self._old = None
        self.update()

    def _render(self):
        ratio = self.devicePixelRatioF()
        scene = QPixmap((self.size().toSizeF() * ratio).toSize())
        scene.setDevicePixelRatio(ratio)
        painter = QPainter(scene)
        rect = QRectF(self.rect())
        first, second, k = sky_mix(self.sky)
        cover(painter, rect, sky_image(first))
        if k > 0:
            cover(painter, rect, sky_image(second), k)
        painter.end()
        return scene

    def set_sky(self, sky, fade=True):
        self._old = self._scene if fade and self.isVisible() else None
        self.sky = sky
        self._scene = None
        if self._old is not None:
            self._anim.stop()
            self._anim.setStartValue(0.0)
            self._anim.setEndValue(1.0)
            self._fade = 0.0
            self._anim.start()
        self.update()

    def top_color(self):
        first, second, k = sky_mix(self.sky)
        colors = [sky_image(n).copy(0, 0, 1920, 8).toImage().scaled(1, 1, mode=Qt.TransformationMode.SmoothTransformation).pixelColor(0, 0) for n in (first, second)]
        a, b = colors
        return QColor(*(round(x + (y - x) * k) for x, y in zip(a.getRgb()[:3], b.getRgb()[:3])))

    def resizeEvent(self, event):
        self._scene = self._old = None
        super().resizeEvent(event)

    def paintEvent(self, _event):
        if self._scene is None or self._scene.devicePixelRatio() != self.devicePixelRatioF():
            self._scene = self._render()
        painter = QPainter(self)
        if self._old is not None and self._fade < 1:
            painter.drawPixmap(0, 0, self._old)
            painter.setOpacity(self._fade)
        painter.drawPixmap(0, 0, self._scene)


def paint_title_bar(window, sky_color):
    """Windows 11: 제목 줄을 하늘 맨 위 색으로 칠한다. 지원하지 않는 버전에서는 아무 일도 없다."""
    if sys.platform != "win32":
        return
    try:
        dwm = ctypes.windll.dwmapi.DwmSetWindowAttribute
        handle = ctypes.c_void_p(int(window.winId()))
        caption = sky_color.red() | sky_color.green() << 8 | sky_color.blue() << 16
        for attribute, value in ((20, 1), (35, caption), (36, 0xFFFFFF)):
            data = ctypes.c_int(value)
            dwm(handle, attribute, ctypes.byref(data), ctypes.sizeof(data))
    except (AttributeError, OSError):
        pass


# ───── 부품 ─────
def animation(owner, ms, step, curve=QEasingCurve.Type.OutCubic):
    anim = QVariantAnimation(owner)
    anim.setDuration(ms)
    anim.setEasingCurve(curve)
    anim.valueChanged.connect(step)
    return anim


def label(text, name="", wrap=False):
    widget = QLabel(text)
    widget.setObjectName(name)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    if wrap:
        widget.setWordWrap(True)
        widget.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Minimum)
    return widget


def button(text, kind="soft", click=None, tall=False):
    widget = QPushButton(text)
    widget.setProperty("kind", kind)
    widget.setProperty("tall", tall)
    widget.setCursor(Qt.CursorShape.PointingHandCursor)
    widget.setFocusPolicy(Qt.FocusPolicy.TabFocus)
    if click:
        widget.clicked.connect(lambda _checked=False: click())
    return widget


def set_kind(widget, kind):
    widget.setProperty("kind", kind)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def set_text(entry, text):
    """긴 경로도 앞부분부터 보이게 넣는다."""
    entry.setText(text)
    entry.setCursorPosition(0)


def field(placeholder="", text=""):
    widget = QLineEdit()
    widget.setPlaceholderText(placeholder)
    set_text(widget, text)
    return widget


def rule():
    line = QFrame()
    line.setObjectName("rule")
    line.setFixedHeight(1)
    return line


class ElidedLabel(QLabel):
    """한 줄로 자르고, 전체 글은 마우스를 올리면 보인다."""

    def __init__(self, text, name="name"):
        super().__init__()
        self.setObjectName(name)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.full = ""
        self.set_full(text)

    def set_full(self, text):
        self.full = " ".join(str(text).split())
        self.setToolTip(self.full)
        self._elide()

    def _elide(self):
        self.setText(QFontMetrics(self.font()).elidedText(self.full, Qt.TextElideMode.ElideRight, max(self.width(), 20)))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._elide()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange:
            self._elide()


class Sheet(QFrame):
    """유리 카드."""

    def __init__(self, title=None, *actions):
        super().__init__()
        self.setObjectName("sheet")
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(26, 20, 26, 22)
        self.box.setSpacing(12)
        self._rows = 0
        if title:
            head = QHBoxLayout()
            head.setSpacing(8)
            head.addWidget(label(title, "title"), 1)
            for action in actions:
                head.addWidget(action)
            self.box.addLayout(head)

    def add_row(self, name, sub, *controls, stretch=False):
        """왼쪽에 이름과 설명, 오른쪽에 조작 부품. 줄 사이에는 가는 선."""
        if self._rows:
            self.box.addWidget(rule())
        self._rows += 1
        line = QHBoxLayout()
        line.setSpacing(8)
        words = QVBoxLayout()
        words.setSpacing(1)
        words.addWidget(label(name, "name"))
        if sub:
            words.addWidget(label(sub, "dim", wrap=not stretch))
        line.addLayout(words, 0 if stretch else 1)
        if stretch:
            line.addSpacing(12)
        for index, control in enumerate(controls):
            line.addWidget(control, 1 if stretch and index == 0 else 0)
        self.box.addLayout(line)


class RoundButton(QAbstractButton):
    """둥근 그림 버튼. solid 는 하늘 위에 놓는 진한 것."""

    def __init__(self, icon, tip, click=None, size=32, solid=False):
        super().__init__()
        self.icon_name = icon
        self.solid = solid
        self.setFixedSize(size, size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.set_tip(tip)
        if click:
            self.clicked.connect(lambda _checked=False: click())

    def set_tip(self, tip):
        self.setToolTip(tip)
        self.setAccessibleName(tip)

    def set_icon(self, name):
        self.icon_name = name
        self.update()

    def enterEvent(self, event):
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        hover = self.underMouse() and self.isEnabled()
        ink = color("ActiveInk" if self.solid else "Ink" if hover else "InkDim")
        if not self.isEnabled():
            p.setOpacity(0.3)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setPen(QPen(color("Focus"), 2) if self.hasFocus() else Qt.PenStyle.NoPen)
        if self.solid:
            p.setOpacity(0.86 if hover else 1)
            p.setBrush(color("Active"))
        elif hover:
            p.setBrush(color("Field"))
        p.drawEllipse(rect)
        size = 20 if self.solid else 18
        at = (self.width() - size) // 2
        p.drawPixmap(at, at, icon_pixmap(self.icon_name, ink, size, self.devicePixelRatioF()))


class Switch(QAbstractButton):
    def __init__(self, name, checked=False):
        super().__init__()
        self.setCheckable(True)
        self.setFixedSize(46, 28)
        self.setAccessibleName(name)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._at = 0.0
        self._anim = animation(self, 200, self._step)
        self.toggled.connect(self._slide)
        self.setChecked(checked)

    def _step(self, value):
        self._at = value
        self.update()

    def _slide(self, on):
        self._anim.stop()
        if not self.isVisible():
            self._step(float(on))
            return
        self._anim.setStartValue(self._at)
        self._anim.setEndValue(float(on))
        self._anim.start()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect())
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color("Track"))
        p.drawRoundedRect(rect, 14, 14)
        p.setOpacity(self._at)
        p.setBrush(color("Active"))
        p.drawRoundedRect(rect, 14, 14)
        p.setOpacity(1)
        p.setBrush(color("Knob"))
        p.drawEllipse(QRectF(3 + 18 * self._at, 3, 22, 22))
        if self.hasFocus():
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(color("Focus"), 2))
            p.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 13, 13)


class PillBar(QWidget):
    """알약 막대: 고른 항목 뒤로 진한 알약이 미끄러져 간다."""

    changed = Signal(str)

    def __init__(self, items, back="Hover", value=None):
        super().__init__()
        self.back = back
        self.setFixedHeight(42)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self.buttons = {}
        self._mark = None
        self._from = self._to = QRectF()
        self._anim = animation(self, 340, self._step, QEasingCurve.Type.OutQuint)
        row = QHBoxLayout(self)
        row.setContentsMargins(4, 4, 4, 4)
        row.setSpacing(0)
        for key, text in items:
            item = button(text, "pill")
            item.setCheckable(True)
            item.clicked.connect(lambda _checked=False, k=key: self._pick(k))
            self._group.addButton(item)
            self.buttons[key] = item
            row.addWidget(item)
        self._value = None
        first = value if value in self.buttons else next(iter(self.buttons), None)
        if first is not None:
            self.set_value(first)

    def value(self):
        return self._value

    def _pick(self, key):
        same = key == self._value
        self.set_value(key)
        if not same:
            self.changed.emit(key)

    def set_value(self, key):
        """None 이면 아무것도 고르지 않은 상태."""
        self._value = key
        if key is None:
            self._group.setExclusive(False)
            for item in self.buttons.values():
                item.setChecked(False)
            self._group.setExclusive(True)
            self._mark = None
            self.update()
            return
        self.buttons[key].setChecked(True)
        target = QRectF(self.buttons[key].geometry())
        self._anim.stop()
        if self._mark is None or not self.isVisible():
            self._mark = target
            self.update()
            return
        self._from, self._to = QRectF(self._mark), target
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.start()

    def _step(self, k):
        a, b = self._from, self._to
        self._mark = QRectF(a.x() + (b.x() - a.x()) * k, b.y(), a.width() + (b.width() - a.width()) * k, b.height())
        self.update()

    def event(self, event):
        result = super().event(event)
        if event.type() in (QEvent.Type.LayoutRequest, QEvent.Type.Resize, QEvent.Type.Show) and self._value is not None:
            self.layout().activate()
            self._anim.stop()
            self._mark = QRectF(self.buttons[self._value].geometry())
            self.update()
        return result

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color(self.back))
        p.drawRoundedRect(QRectF(self.rect()), 21, 21)
        if self._mark is not None and self._value is not None:
            p.setBrush(color("Active"))
            p.drawRoundedRect(self._mark, 17, 17)


class Dropdown(QAbstractButton):
    """눌러서 고르는 칸. 목록은 둥근 메뉴로 펼쳐진다."""

    changed = Signal(str)

    def __init__(self, name, values, value=None, width=None):
        super().__init__()
        self.setAccessibleName(name)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setFixedHeight(42)
        if width:
            self.setFixedWidth(width)
        else:
            self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.values = list(values)
        self._value = value if value in self.values else (self.values[0] if self.values else "")
        self.clicked.connect(lambda _checked=False: self._open())

    def sizeHint(self):
        return QSize(160, 42)

    def value(self):
        return self._value

    def set_value(self, value):
        self._value = value
        self.update()

    def set_values(self, values):
        self.values = list(values)

    def _open(self):
        menu = QMenu(self)
        menu.setWindowFlags(menu.windowFlags() | Qt.WindowType.FramelessWindowHint | Qt.WindowType.NoDropShadowWindowHint)
        menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        menu.setMinimumWidth(self.width())
        for value in self.values:
            action = menu.addAction(value.replace("&", "&&"))
            action.setData(value)
            if value == self._value:
                menu.setActiveAction(action)
        picked = menu.exec(self.mapToGlobal(self.rect().bottomLeft()))
        if picked and picked.data() != self._value:
            self.set_value(picked.data())
            self.changed.emit(self._value)
        menu.deleteLater()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            p.setOpacity(0.45)
        p.setBrush(color("Field"))
        p.setPen(QPen(color("Focus"), 2) if self.hasFocus() else Qt.PenStyle.NoPen)
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 14, 14)
        p.setPen(color("Ink"))
        area = self.rect().adjusted(14, 0, -36, 0)
        text = p.fontMetrics().elidedText(self._value, Qt.TextElideMode.ElideRight, area.width())
        p.drawText(area, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)
        p.drawPixmap(self.width() - 30, 12, icon_pixmap("chevron", color("InkDim"), 18, self.devicePixelRatioF()))


class Progress(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedHeight(6)
        self._value = 0.0
        self._tone = "Active"

    def value(self):
        return self._value

    def set_value(self, value):
        self._value = max(0.0, min(1.0, value))
        self.update()

    def set_tone(self, tone):
        self._tone = tone
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color("Track"))
        p.drawRoundedRect(QRectF(self.rect()), 3, 3)
        if self._value > 0:
            p.setBrush(color(self._tone))
            p.drawRoundedRect(QRectF(0, 0, max(6.0, self.width() * self._value), 6), 3, 3)


class SkyTile(QAbstractButton):
    """설정에서 하늘을 고르는 작은 그림."""

    def __init__(self, sky, text):
        super().__init__()
        self.sky = sky
        self.setText(text)
        self.setCheckable(True)
        self.setAutoExclusive(True)
        self.setFixedHeight(68)
        self.setMinimumWidth(110)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        inner = QRectF(self.rect()).adjusted(5, 5, -5, -5)
        path = QPainterPath()
        path.addRoundedRect(inner, 14, 14)
        p.save()
        p.setClipPath(path)
        if self.sky == "auto":
            day = QLinearGradient(inner.left(), 0, inner.right(), 0)
            for at, tone in ((0, "#111A40"), (0.27, "#D9BFD0"), (0.45, "#5FA0DC"), (0.58, "#5FA0DC"), (0.76, "#D79A7E"), (1, "#111A40")):
                day.setColorAt(at, QColor(tone))
            p.fillRect(inner, day)
        else:
            cover(p, inner, sky_image(self.sky))
        p.fillRect(inner, QColor(10, 16, 40, 40))
        p.restore()
        font = self.font()
        font.setPixelSize(13)
        font.setWeight(font.Weight.DemiBold)
        p.setFont(font)
        p.setPen(QColor("white"))
        p.drawText(inner.adjusted(13, 9, -8, 0), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, self.text())
        if self.isChecked() or self.hasFocus():
            p.setPen(QPen(color("Focus" if self.hasFocus() else "Ink"), 2))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 18, 18)


class Notice(QDialog):
    """안내 창. 확인만 있거나, 예/아니요를 묻는다."""

    def __init__(self, parent, title, text, yes="확인", no=None):
        super().__init__(parent, Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowTitle(title)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        card = QFrame()
        card.setObjectName("dialog")
        card.setFixedWidth(400)
        outer.addWidget(card)
        box = QVBoxLayout(card)
        box.setContentsMargins(26, 22, 26, 22)
        box.setSpacing(10)
        box.addWidget(label(title, "title"))
        words = QLabel(text)
        words.setTextFormat(Qt.TextFormat.PlainText)
        words.setWordWrap(True)
        words.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        box.addWidget(words)
        box.addSpacing(8)
        row = QHBoxLayout()
        row.addStretch(1)
        if no:
            row.addWidget(button(no, "soft", self.reject))
        accept = button(yes, "solid", self.accept)
        accept.setDefault(True)
        row.addWidget(accept)
        box.addLayout(row)
        accept.setFocus()

    def exec(self):
        """떠 있는 동안 뒤의 창을 살짝 어둡게 한다."""
        shade = QWidget(self.parentWidget())
        shade.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        shade.setStyleSheet("background: rgba(10,16,40,90);")
        shade.setGeometry(self.parentWidget().rect())
        shade.show()
        try:
            return super().exec()
        finally:
            shade.deleteLater()
