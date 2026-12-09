"""Ícones desenhados em vetor (QPainter), na cor do tema. Substituem os emojis da interface.

    icons.bind(botao, "play", on="#ffffff", active="#ffffff")   # acompanha as mudanças de tema
    icons.pixmap("lock", 64, "#8a90b0")                          # para QLabel
"""
from __future__ import annotations

import weakref

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

from ui import theme

_S = 64.0  # as formas estão desenhadas numa grelha de 64 x 64


def _poly(*pts) -> QPainterPath:
    path = QPainterPath(QPointF(*pts[0]))
    for x, y in pts[1:]:
        path.lineTo(x, y)
    path.closeSubpath()
    return path


def _line(x1, y1, x2, y2) -> QPainterPath:
    path = QPainterPath(QPointF(x1, y1))
    path.lineTo(x2, y2)
    return path


def _shapes(name: str):
    """Devolve [(caminho, preenchido)] para o ícone pedido."""
    if name == "play":
        return [(_poly((19, 10), (19, 54), (54, 32)), True)]
    if name == "stop":
        p = QPainterPath()
        p.addRoundedRect(QRectF(14, 14, 36, 36), 5, 5)
        return [(p, True)]
    if name == "rewind":
        return [(_poly((52, 12), (52, 52), (20, 32)), True),
                (_line(13, 12, 13, 52), False)]
    if name == "cursor":  # seta de seleção
        return [(_poly((17, 9), (17, 52), (28, 42), (35, 56), (43, 52), (36, 39), (50, 38)), True)]
    if name == "brush":   # pincel: cabo + ponta
        tip = QPainterPath(QPointF(27, 33))
        tip.cubicTo(18, 34, 12, 40, 12, 50)
        tip.cubicTo(22, 52, 31, 47, 31, 38)
        tip.closeSubpath()
        return [(_line(52, 10, 29, 33), False), (tip, True)]
    if name == "eraser":  # borracha: bloco inclinado com a faixa de separação
        return [(_poly((12, 40), (34, 14), (52, 30), (30, 56)), False), (_line(23, 27, 41, 43), False)]
    if name == "plus":
        return [(_line(32, 12, 32, 52), False), (_line(12, 32, 52, 32), False)]
    if name == "home":
        roof = QPainterPath(QPointF(8, 31))
        roof.lineTo(32, 10)
        roof.lineTo(56, 31)
        body = QPainterPath(QPointF(15, 27))
        body.lineTo(15, 53)
        body.lineTo(26, 53)
        body.lineTo(26, 37)
        body.lineTo(38, 37)
        body.lineTo(38, 53)
        body.lineTo(49, 53)
        body.lineTo(49, 27)
        return [(roof, False), (body, False)]
    if name in ("folder", "folder_open"):
        p = QPainterPath(QPointF(8, 50))
        p.lineTo(8, 16)
        p.lineTo(25, 16)
        p.lineTo(31, 23)
        p.lineTo(52, 23)
        p.lineTo(52, 50)
        p.closeSubpath()
        out = [(p, False)]
        if name == "folder_open":
            q = QPainterPath(QPointF(8, 50))
            q.lineTo(16, 32)
            q.lineTo(58, 32)
            q.lineTo(52, 50)
            out.append((q, False))
        return out
    if name == "mic":
        cap = QPainterPath()
        cap.addRoundedRect(QRectF(24, 8, 16, 29), 8, 8)
        arc = QPainterPath(QPointF(16, 29))
        arc.arcTo(QRectF(16, 15, 32, 28), 180, 180)
        return [(cap, False), (arc, False), (_line(32, 43, 32, 54), False),
                (_line(22, 54, 42, 54), False)]
    if name == "sliders":
        out = []
        for y, x in ((17, 40), (32, 22), (47, 36)):
            out.append((_line(8, y, 56, y), False))
            k = QPainterPath()
            k.addEllipse(QPointF(x, y), 6, 6)
            out.append((k, True))
        return out
    if name == "gift":   # caixa de presente: suplementos
        box = QPainterPath()
        box.addRoundedRect(QRectF(11, 28, 42, 24), 3, 3)
        lid = QPainterPath()
        lid.addRoundedRect(QRectF(8, 18, 48, 10), 3, 3)
        return [(box, False), (lid, False), (_line(32, 18, 32, 52), False),
                (_line(8, 23, 56, 23), False)]
    if name in ("lock", "lock_open"):
        body = QPainterPath()
        body.addRoundedRect(QRectF(14, 29, 36, 25), 5, 5)
        sh = QPainterPath(QPointF(21, 29))
        if name == "lock":
            sh.lineTo(21, 22)
            sh.arcTo(QRectF(21, 8, 22, 28), 180, -180)
            sh.lineTo(43, 29)
        else:
            sh.lineTo(21, 22)
            sh.arcTo(QRectF(21, 8, 22, 28), 180, -180)
            sh.lineTo(43, 20)
        return [(body, False), (sh, False)]
    return []


def pixmap(name: str, size: int = 32, color: str | QColor = "#ffffff") -> QPixmap:
    px = max(size, 8) * 2  # desenha a 2x para ficar nítido em ecrãs de alta densidade
    pm = QPixmap(px, px)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(px / _S, px / _S)
    c = QColor(color)
    pen = QPen(c, 5.0)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    for path, filled in _shapes(name):
        if filled:
            p.setPen(QPen(c, 2.0, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.setBrush(c)
        else:
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
        p.drawPath(path)
    p.end()
    pm.setDevicePixelRatio(2.0)
    return pm


def make(name: str, normal: str, active: str | None = None, on: str | None = None,
         disabled: str | None = None, size: int = 32) -> QIcon:
    """QIcon com cores diferentes para repouso, rato por cima (active) e ligado/marcado (on)."""
    ic = QIcon()
    ic.addPixmap(pixmap(name, size, normal), QIcon.Normal, QIcon.Off)
    ic.addPixmap(pixmap(name, size, active or normal), QIcon.Active, QIcon.Off)
    ic.addPixmap(pixmap(name, size, on or normal), QIcon.Normal, QIcon.On)
    ic.addPixmap(pixmap(name, size, on or active or normal), QIcon.Active, QIcon.On)
    ic.addPixmap(pixmap(name, size, disabled or theme.current().dim), QIcon.Disabled, QIcon.Off)
    return ic


def _theme_color(c: str | None) -> str:
    """None = cor do texto do tema; «accent»/«dim»/… = atributo do tema; outro valor = cor literal."""
    t = theme.current()
    if c is None:
        return t.text
    return getattr(t, c) if c in ("text", "dim", "accent", "accent2") else c


def bind(button, name: str, *, normal: str | None = None, active: str | None = None,
         on: str | None = None, size: int = 32):
    """Põe o ícone no botão (cor do tema) e refá-lo quando o tema muda.

    normal/active/on = cor em repouso / com o rato por cima / com o botão marcado. Aceitam uma cor
    («#ffffff») ou o nome de uma cor do tema («accent», «dim», «text»); None = cor do texto."""
    ref = weakref.ref(button)

    def update():
        b = ref()
        if b is None:
            try:
                theme.bus.changed.disconnect(update)
            except (RuntimeError, TypeError):
                pass
            return
        n = _theme_color(normal)
        b.setIcon(make(name, n, _theme_color(active) if active else None,
                       _theme_color(on) if on else None, size=size))
    update()
    theme.bus.changed.connect(update)
