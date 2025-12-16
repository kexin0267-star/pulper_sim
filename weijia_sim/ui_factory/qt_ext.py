from PyQt6.QtCore import Qt, QSize
from PyQt6.QtGui import QPainter, QPen, QBrush
from PyQt6.QtWidgets import QWidget

class RackSlotsWidget(QWidget):
    """
    显示外纸架离散槽位：两行圆点
    - 上行：upper（纸）
    - 下行：lower（空位循环）
    """
    def __init__(self, total_slots: int = 10, parent=None):
        super().__init__(parent)
        self.total_slots = int(total_slots)
        self.upper_level = 0
        self.lower_level = self.total_slots

        # 画面参数
        self.margin = 20
        self.gap = 14      # 圆与圆之间间距
        self.radius = 10   # 圆半径
        self.row_gap = 35  # 两行之间距离

        self.setMinimumHeight(2 * (2 * self.radius) + self.row_gap + 2 * self.margin)

    def sizeHint(self) -> QSize:
        w = self.margin * 2 + self.total_slots * (2 * self.radius) + (self.total_slots - 1) * self.gap
        h = self.minimumHeight()
        return QSize(w, h)

    def set_total_slots(self, total_slots: int):
        self.total_slots = int(total_slots)
        self.lower_level = max(0, self.total_slots - self.upper_level)
        self.updateGeometry()
        self.update()

    def set_state(self, upper_level: int, lower_level: int | None = None):
        self.upper_level = int(upper_level)
        if lower_level is None:
            self.lower_level = max(0, self.total_slots - self.upper_level)
        else:
            self.lower_level = int(lower_level)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.fillRect(self.rect(), self.palette().window())

        y_upper = self.margin + self.radius
        y_lower = self.margin + self.radius + self.row_gap + 2 * self.radius

        p.setPen(QPen(Qt.GlobalColor.black))
        p.drawText(5, y_upper + 5, "upper")
        p.drawText(5, y_lower + 5, "lower")

        x0 = self.margin + 40
        step = 2 * self.radius + self.gap

        # ---- upper: 只画 upper_level 个实心圆 ----
        p.setPen(QPen(Qt.GlobalColor.black, 2))
        p.setBrush(QBrush(Qt.GlobalColor.black))
        for i in range(max(0, self.upper_level)):
            cx = x0 + i * step
            cy = y_upper
            p.drawEllipse(cx - self.radius, cy - self.radius, 2 * self.radius, 2 * self.radius)

        # ---- lower: 只画 lower_level 个灰色实心圆 ----
        p.setPen(QPen(Qt.GlobalColor.black, 2))
        p.setBrush(QBrush(Qt.GlobalColor.lightGray))
        for i in range(max(0, self.lower_level)):
            cx = x0 + i * step
            cy = y_lower
            p.drawEllipse(cx - self.radius, cy - self.radius, 2 * self.radius, 2 * self.radius)

        p.end()

