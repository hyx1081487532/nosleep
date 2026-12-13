"""自测：主窗口可拖拽缩放，内容自适应（小尺寸出滚动条，大尺寸卡片撑开）。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt, QTimer
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication

from nosleep.app import NosleepApp  # noqa: E402

app = QApplication(sys.argv)
core = NosleepApp(app)
win = core.window
win.show()
out = Path(r"D:\nosleep\docs")
out.mkdir(exist_ok=True)

print("最小尺寸:", win.minimumSize().width(), win.minimumSize().height())
print("初始:", win.width(), win.height())


def press(pos, kind=QEvent.MouseButtonPress, button=Qt.LeftButton):
    return QMouseEvent(kind, QPointF(pos), QPointF(win.mapToGlobal(pos)), button,
                       button if kind == QEvent.MouseButtonPress else Qt.NoButton, Qt.NoModifier)


def move_to(pos):
    return QMouseEvent(QEvent.MouseMove, QPointF(pos), QPointF(win.mapToGlobal(pos)),
                       Qt.NoButton, Qt.LeftButton, Qt.NoModifier)


steps = []


def grab(name):
    win.grab().save(str(out / name))
    steps.append(name)


def drag_bottom_right():
    w, h = win.width(), win.height()
    win.mousePressEvent(press(QPoint(w - 2, h - 2)))
    print("按下边角 edge=", win._resize_edge)
    win.mouseMoveEvent(move_to(QPoint(w + 160, h + 40)))
    win.mouseReleaseEvent(press(QPoint(w + 160, h + 40), QEvent.MouseButtonRelease))
    print("放大后:", win.width(), win.height())


def shrink_to_min():
    win.resize(win.minimumWidth(), win.minimumHeight())
    print("缩到最小:", win.width(), win.height())


QTimer.singleShot(800, lambda: grab("main-default.png"))
QTimer.singleShot(1100, drag_bottom_right)
QTimer.singleShot(1500, lambda: grab("main-large.png"))
QTimer.singleShot(1800, shrink_to_min)
QTimer.singleShot(2200, lambda: grab("main-small.png"))
QTimer.singleShot(2500, lambda: (print("完成:", steps), app.quit()))

app.exec()