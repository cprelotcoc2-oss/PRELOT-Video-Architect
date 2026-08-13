"""
PRELOT-Video-Architect - Storyboard Canvas
-----------------------------------------------
The main working surface: every ShotBlock is drawn as a card with its
thumbnail, and consecutive shots are linked left-to-right so the
sequence reads as a node graph.

Cards auto-flow into rows that wrap with the viewport width, so the
canvas fills whatever space the window gives it.

Signals:
    shot_selected(int)       - a card was clicked
    thumbnail_requested(int) - a card was double-clicked (pick an image)
"""

from __future__ import annotations

from pathlib import Path
from typing import List

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetrics,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
)
from PySide6.QtWidgets import (
    QGraphicsItem,
    QGraphicsObject,
    QGraphicsScene,
    QGraphicsView,
)

BG = QColor("#0E1116")
CARD_BG = QColor("#171B22")
CARD_BORDER = QColor("#2C3440")
ACCENT = QColor("#65D1C7")
TEXT = QColor("#E8ECF1")
MUTED = QColor("#9CA6B3")
THUMB_BG = QColor("#0E1116")


class ShotCardItem(QGraphicsObject):
    clicked = Signal(int)
    double_clicked = Signal(int)

    WIDTH = 214
    HEIGHT = 268
    THUMB_H = 116

    def __init__(self, index: int, shot, selected: bool = False):
        super().__init__()
        self.index = index
        self.shot = shot
        self.selected = selected
        self._hover = False
        self._pixmap: QPixmap | None = None

        self.setAcceptHoverEvents(True)
        self.setFlag(QGraphicsItem.ItemIsSelectable, False)

        path = getattr(shot, "thumbnail_path", "")
        if path and Path(path).exists():
            pixmap = QPixmap(path)
            if not pixmap.isNull():
                self._pixmap = pixmap

    def boundingRect(self) -> QRectF:
        return QRectF(0, 0, self.WIDTH, self.HEIGHT)

    def paint(self, painter: QPainter, option, widget=None) -> None:
        painter.setRenderHint(QPainter.Antialiasing, True)

        # Card body
        border = ACCENT if (self.selected or self._hover) else CARD_BORDER
        painter.setPen(QPen(border, 2 if self.selected else 1))
        painter.setBrush(QBrush(CARD_BG))
        painter.drawRoundedRect(QRectF(0.5, 0.5, self.WIDTH - 1, self.HEIGHT - 1), 10, 10)

        pad = 10
        y = pad

        # Header: index badge + shot_id
        badge_font = QFont()
        badge_font.setBold(True)
        badge_font.setPointSize(9)
        painter.setFont(badge_font)
        painter.setPen(QPen(ACCENT))
        badge = f"#{self.index + 1}"
        badge_w = QFontMetrics(badge_font).horizontalAdvance(badge) + 6
        painter.drawText(QRectF(pad, y, badge_w, 18), Qt.AlignLeft | Qt.AlignVCenter, badge)

        id_font = QFont()
        id_font.setBold(True)
        id_font.setPointSize(9)
        painter.setFont(id_font)
        painter.setPen(QPen(TEXT))
        id_rect = QRectF(pad + badge_w, y, self.WIDTH - 2 * pad - badge_w, 18)
        shot_id = QFontMetrics(id_font).elidedText(
            self.shot.shot_id or "shot", Qt.ElideRight, int(id_rect.width())
        )
        painter.drawText(id_rect, Qt.AlignLeft | Qt.AlignVCenter, shot_id)
        y += 24

        # Thumbnail
        thumb_rect = QRectF(pad, y, self.WIDTH - 2 * pad, self.THUMB_H)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(THUMB_BG))
        painter.drawRoundedRect(thumb_rect, 6, 6)

        if self._pixmap is not None:
            scaled = self._pixmap.scaled(
                int(thumb_rect.width()),
                int(thumb_rect.height()),
                Qt.KeepAspectRatioByExpanding,
                Qt.SmoothTransformation,
            )
            clip = QPainterPath()
            clip.addRoundedRect(thumb_rect, 6, 6)
            painter.save()
            painter.setClipPath(clip)
            offset_x = thumb_rect.x() + (thumb_rect.width() - scaled.width()) / 2
            offset_y = thumb_rect.y() + (thumb_rect.height() - scaled.height()) / 2
            painter.drawPixmap(QPointF(offset_x, offset_y), scaled)
            painter.restore()
        else:
            hint_font = QFont()
            hint_font.setPointSize(8)
            painter.setFont(hint_font)
            painter.setPen(QPen(MUTED))
            painter.drawText(thumb_rect, Qt.AlignCenter, "double-click to set\nthumbnail")
        y += self.THUMB_H + 10

        # Action snippet
        body_font = QFont()
        body_font.setPointSize(8)
        painter.setFont(body_font)
        painter.setPen(QPen(MUTED))
        action_rect = QRectF(pad, y, self.WIDTH - 2 * pad, 62)
        action = self.shot.action or self.shot.subject or "No action set"
        painter.drawText(action_rect, Qt.AlignLeft | Qt.TextWordWrap, action)
        y += 66

        # Footer: camera / duration / ratio
        footer_font = QFont()
        footer_font.setPointSize(8)
        painter.setFont(footer_font)
        painter.setPen(QPen(ACCENT))
        footer_rect = QRectF(pad, self.HEIGHT - pad - 16, self.WIDTH - 2 * pad, 16)
        bits = [b for b in (self.shot.camera, f"{self.shot.duration}s", self.shot.aspect_ratio) if b]
        footer = QFontMetrics(footer_font).elidedText(
            "  ".join(bits), Qt.ElideRight, int(footer_rect.width())
        )
        painter.drawText(footer_rect, Qt.AlignLeft | Qt.AlignVCenter, footer)

    def hoverEnterEvent(self, event) -> None:
        self._hover = True
        self.update()
        super().hoverEnterEvent(event)

    def hoverLeaveEvent(self, event) -> None:
        self._hover = False
        self.update()
        super().hoverLeaveEvent(event)

    def mousePressEvent(self, event) -> None:
        self.clicked.emit(self.index)
        event.accept()

    def mouseDoubleClickEvent(self, event) -> None:
        self.double_clicked.emit(self.index)
        event.accept()


class StoryboardCanvas(QGraphicsView):
    shot_selected = Signal(int)
    thumbnail_requested = Signal(int)

    H_GAP = 48   # horizontal room between cards (holds the connector arrow)
    V_GAP = 34
    MARGIN = 18

    MIN_ZOOM = 0.3
    MAX_ZOOM = 3.0

    def __init__(self, parent=None):
        super().__init__(parent)
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self.setRenderHint(QPainter.Antialiasing, True)
        self.setBackgroundBrush(QBrush(BG))
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setFrameShape(QGraphicsView.NoFrame)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)

        self._shots: List = []
        self._selected_index: int | None = None
        self._cards: List[ShotCardItem] = []

        self._panning = False
        self._pan_start = QPointF()

    def set_shots(self, shots: List, selected_index: int | None) -> None:
        self._shots = shots
        self._selected_index = selected_index
        self._rebuild()

    def refresh(self) -> None:
        """Repaint cards in place (cheap: used while typing in the inspector)."""
        for card in self._cards:
            card.update()

    def _rebuild(self) -> None:
        self._scene.clear()
        self._cards = []

        for i, shot in enumerate(self._shots):
            card = ShotCardItem(i, shot, selected=(i == self._selected_index))
            card.clicked.connect(self.shot_selected)
            card.double_clicked.connect(self.thumbnail_requested)
            self._scene.addItem(card)
            self._cards.append(card)

        self._relayout()

    def _relayout(self) -> None:
        if not self._cards:
            self._scene.setSceneRect(QRectF(0, 0, max(1, self.viewport().width()), 1))
            return

        available = max(ShotCardItem.WIDTH, self.viewport().width() - 2 * self.MARGIN)
        step = ShotCardItem.WIDTH + self.H_GAP
        per_row = max(1, int((available + self.H_GAP) // step))

        for i, card in enumerate(self._cards):
            row, col = divmod(i, per_row)
            x = self.MARGIN + col * step
            y = self.MARGIN + row * (ShotCardItem.HEIGHT + self.V_GAP)
            card.setPos(x, y)

        self._draw_connectors(per_row)

        rows = (len(self._cards) + per_row - 1) // per_row
        height = self.MARGIN * 2 + rows * ShotCardItem.HEIGHT + max(0, rows - 1) * self.V_GAP
        width = max(self.viewport().width(), self.MARGIN * 2 + per_row * step - self.H_GAP)
        self._scene.setSceneRect(QRectF(0, 0, width, height))

    def _draw_connectors(self, per_row: int) -> None:
        pen = QPen(CARD_BORDER, 2)
        pen.setCapStyle(Qt.RoundCap)

        for i in range(len(self._cards) - 1):
            # Only link cards sitting on the same row; a row break reads as
            # "continue on the next line" without a connector crossing the canvas.
            if (i + 1) % per_row == 0:
                continue

            start = self._cards[i].pos()
            end = self._cards[i + 1].pos()
            y = start.y() + ShotCardItem.HEIGHT / 2
            x1 = start.x() + ShotCardItem.WIDTH
            x2 = end.x()

            line = self._scene.addLine(x1 + 6, y, x2 - 10, y, pen)
            line.setZValue(-1)

            head = QPolygonF(
                [
                    QPointF(x2 - 10, y - 5),
                    QPointF(x2 - 10, y + 5),
                    QPointF(x2 - 1, y),
                ]
            )
            arrow = self._scene.addPolygon(head, QPen(Qt.NoPen), QBrush(CARD_BORDER))
            arrow.setZValue(-1)

    # ------------------------------------------------------------------
    # Zoom / pan - the layout itself doesn't change, only the view's
    # transform, so this works fine alongside the auto-flow relayout above.
    # ------------------------------------------------------------------
    def wheelEvent(self, event) -> None:
        factor = 1.15 if event.angleDelta().y() > 0 else 1 / 1.15
        new_scale = self.transform().m11() * factor
        if self.MIN_ZOOM <= new_scale <= self.MAX_ZOOM:
            self.scale(factor, factor)
        event.accept()

    def mousePressEvent(self, event) -> None:
        empty_click = event.button() == Qt.LeftButton and self.itemAt(event.pos()) is None
        if event.button() == Qt.MiddleButton or empty_click:
            self._panning = True
            self._pan_start = event.position()
            self.setCursor(Qt.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._panning:
            pos = event.position()
            delta = pos - self._pan_start
            self._pan_start = pos
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - int(delta.x()))
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - int(delta.y()))
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._panning and event.button() in (Qt.MiddleButton, Qt.LeftButton):
            self._panning = False
            self.setCursor(Qt.ArrowCursor)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._relayout()
