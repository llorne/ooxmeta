from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap


def draw_vector_icon(painter: QPainter, name: str, rect: QRectF, color: QColor, stroke: float = 1.6) -> None:
    """Paint crisp geometric vector iconography directly onto any QPainter."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    pen = QPen(color, stroke, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
    cx, cy = x + w * 0.5, y + h * 0.5

    if name == "plus":
        m = w * 0.22
        painter.drawLine(QPointF(cx, y + m), QPointF(cx, y + h - m))
        painter.drawLine(QPointF(x + m, cy), QPointF(x + w - m, cy))

    elif name == "close":
        m = w * 0.26
        painter.drawLine(QPointF(x + m, y + m), QPointF(x + w - m, y + h - m))
        painter.drawLine(QPointF(x + w - m, y + m), QPointF(x + m, y + h - m))

    elif name == "min":
        m = w * 0.24
        painter.drawLine(QPointF(x + m, cy + h * 0.04), QPointF(x + w - m, cy + h * 0.04))

    elif name == "max":
        m = w * 0.24
        painter.drawRoundedRect(QRectF(x + m, y + m, w - 2 * m, h - 2 * m), 1.8, 1.8)

    elif name == "restore":
        m = w * 0.22
        s = w * 0.44
        back = QPainterPath()
        back.moveTo(x + m + w * 0.14, y + m + h * 0.12)
        back.lineTo(x + m + w * 0.14, y + m)
        back.lineTo(x + w - m, y + m)
        back.lineTo(x + w - m, y + m + s)
        back.lineTo(x + w - m - w * 0.12, y + m + s)
        painter.drawPath(back)
        painter.drawRoundedRect(QRectF(x + m, y + h - m - s, s, s), 1.5, 1.5)

    elif name == "trash":
        painter.drawLine(QPointF(x + w * 0.20, y + h * 0.28), QPointF(x + w * 0.80, y + h * 0.28))
        painter.drawLine(QPointF(x + w * 0.38, y + h * 0.16), QPointF(x + w * 0.62, y + h * 0.16))
        body = QPainterPath()
        body.moveTo(x + w * 0.28, y + h * 0.28)
        body.lineTo(x + w * 0.32, y + h * 0.82)
        body.lineTo(x + w * 0.68, y + h * 0.82)
        body.lineTo(x + w * 0.72, y + h * 0.28)
        painter.drawPath(body)

    elif name == "folder":
        path = QPainterPath()
        path.moveTo(x + w * 0.14, y + h * 0.30)
        path.lineTo(x + w * 0.14, y + h * 0.78)
        path.lineTo(x + w * 0.86, y + h * 0.78)
        path.lineTo(x + w * 0.86, y + h * 0.34)
        path.lineTo(x + w * 0.48, y + h * 0.34)
        path.lineTo(x + w * 0.38, y + h * 0.22)
        path.lineTo(x + w * 0.14, y + h * 0.22)
        path.closeSubpath()
        painter.drawPath(path)

    elif name == "reveal":
        # External-link / reveal-in-folder arrow
        box = QPainterPath()
        box.moveTo(x + w * 0.52, y + h * 0.22)
        box.lineTo(x + w * 0.20, y + h * 0.22)
        box.lineTo(x + w * 0.20, y + h * 0.80)
        box.lineTo(x + w * 0.78, y + h * 0.80)
        box.lineTo(x + w * 0.78, y + h * 0.48)
        painter.drawPath(box)
        painter.drawLine(QPointF(x + w * 0.46, y + h * 0.54), QPointF(x + w * 0.82, y + h * 0.18))
        painter.drawLine(QPointF(x + w * 0.62, y + h * 0.18), QPointF(x + w * 0.82, y + h * 0.18))
        painter.drawLine(QPointF(x + w * 0.82, y + h * 0.18), QPointF(x + w * 0.82, y + h * 0.38))

    elif name == "calendar":
        painter.drawRoundedRect(QRectF(x + w * 0.14, y + h * 0.24, w * 0.72, h * 0.62), 2.2, 2.2)
        painter.drawLine(QPointF(x + w * 0.14, y + h * 0.44), QPointF(x + w * 0.86, y + h * 0.44))
        painter.drawLine(QPointF(x + w * 0.34, y + h * 0.14), QPointF(x + w * 0.34, y + h * 0.30))
        painter.drawLine(QPointF(x + w * 0.66, y + h * 0.14), QPointF(x + w * 0.66, y + h * 0.30))

    elif name == "check":
        path = QPainterPath()
        path.moveTo(x + w * 0.20, y + h * 0.54)
        path.lineTo(x + w * 0.42, y + h * 0.76)
        path.lineTo(x + w * 0.82, y + h * 0.28)
        painter.drawPath(path)

    elif name == "alert":
        painter.drawLine(QPointF(cx, y + h * 0.24), QPointF(cx, y + h * 0.56))
        painter.setBrush(color)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QPointF(cx, y + h * 0.74), stroke * 0.65, stroke * 0.65)

    elif name == "chevron" or name == "chevron_down":
        path = QPainterPath()
        path.moveTo(x + w * 0.24, y + h * 0.38)
        path.lineTo(cx, y + h * 0.65)
        path.lineTo(x + w * 0.76, y + h * 0.38)
        painter.drawPath(path)

    elif name == "chevron_up":
        path = QPainterPath()
        path.moveTo(x + w * 0.24, y + h * 0.64)
        path.lineTo(cx, y + h * 0.37)
        path.lineTo(x + w * 0.76, y + h * 0.64)
        painter.drawPath(path)

    elif name == "shield":
        path = QPainterPath()
        path.moveTo(cx, y + h * 0.12)
        path.lineTo(x + w * 0.82, y + h * 0.24)
        path.lineTo(x + w * 0.82, y + h * 0.50)
        path.cubicTo(
            x + w * 0.82, y + h * 0.72,
            x + w * 0.64, y + h * 0.84,
            cx, y + h * 0.90,
        )
        path.cubicTo(
            x + w * 0.36, y + h * 0.84,
            x + w * 0.18, y + h * 0.72,
            x + w * 0.18, y + h * 0.50,
        )
        path.lineTo(x + w * 0.18, y + h * 0.24)
        path.closeSubpath()
        painter.drawPath(path)
        chk = QPainterPath()
        chk.moveTo(x + w * 0.36, y + h * 0.52)
        chk.lineTo(x + w * 0.47, y + h * 0.63)
        chk.lineTo(x + w * 0.66, y + h * 0.40)
        painter.drawPath(chk)

    elif name == "app_mark":
        bg_grad = QLinearGradient(x, y, x + w, y + h)
        bg_grad.setColorAt(0.0, QColor("#18223A"))
        bg_grad.setColorAt(1.0, QColor("#0E121D"))
        painter.setBrush(bg_grad)
        painter.setPen(QPen(QColor("#3B82F6"), max(1.0, w * 0.06)))
        painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), w * 0.24, h * 0.24)

        ring_grad = QLinearGradient(x, y, x + w, y + h)
        ring_grad.setColorAt(0.0, QColor("#60A5FA"))
        ring_grad.setColorAt(1.0, QColor("#2563EB"))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(
            QPen(ring_grad, max(2.2, w * 0.14), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        )
        inset = w * 0.26
        painter.drawRoundedRect(rect.adjusted(inset, inset, -inset, -inset), w * 0.12, h * 0.12)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#F3F4F6"))
        bar_h = max(1.6, h * 0.08)
        painter.drawRoundedRect(QRectF(x + w * 0.40, y + h * 0.43, w * 0.20, bar_h), bar_h * 0.5, bar_h * 0.5)
        painter.setBrush(QColor("#93C5FD"))
        painter.drawRoundedRect(QRectF(x + w * 0.40, y + h * 0.54, w * 0.14, bar_h), bar_h * 0.5, bar_h * 0.5)

    painter.restore()


def render_pixmap(name: str, size: int = 16, color: str = "#E5E7EB", stroke: float = 1.6) -> QPixmap:
    dpr = 2
    pm = QPixmap(size * dpr, size * dpr)
    pm.fill(Qt.GlobalColor.transparent)
    pm.setDevicePixelRatio(dpr)
    painter = QPainter(pm)
    draw_vector_icon(painter, name, QRectF(0, 0, size, size), QColor(color), stroke=stroke)
    painter.end()
    return pm


def render_icon(name: str, size: int = 16, color: str = "#E5E7EB", stroke: float = 1.6) -> QIcon:
    return QIcon(render_pixmap(name, size=size, color=color, stroke=stroke))
