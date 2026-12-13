"""临时自测：小窗拖边角缩放、点击回全屏、播放不中断。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt, QTimer
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication

from nosleep.video import VideoWindow

VIDEO = Path(r"C:\Users\Lenovo\Desktop\nosleep-portable\music\朋友的popi.mp4")
if not VIDEO.exists():
    VIDEO = Path(r"D:\Steam\steamapps\workshop\content\431960\3797932877\朋友的popi.mp4")

app = QApplication(sys.argv)
win = VideoWindow(VIDEO)
win.start()
print("初始:", win._fullscreen, win.geometry().getRect(), win.player.playbackState())

results = []


def press(win, pos: QPoint, button=Qt.LeftButton, kind=QEvent.MouseButtonPress):
    return QMouseEvent(kind, QPointF(pos), QPointF(win.mapToGlobal(pos)), button,
                       button if kind == QEvent.MouseButtonPress else Qt.NoButton, Qt.NoModifier)


def move_to(win, pos: QPoint, buttons=Qt.LeftButton):
    return QMouseEvent(QEvent.MouseMove, QPointF(pos), QPointF(win.mapToGlobal(pos)),
                       Qt.NoButton, buttons, Qt.NoModifier)


def release(win, pos: QPoint):
    return press(win, pos, Qt.LeftButton, QEvent.MouseButtonRelease)


# 1. 点一下全屏 -> 小窗（按下 + 松开算一次点击）
QTimer.singleShot(1200, lambda: [
    win.mousePressEvent(press(win, QPoint(400, 300))),
    win.mouseReleaseEvent(release(win, QPoint(400, 300))),
])
QTimer.singleShot(1700, lambda: [
    print("点一下后:", win._fullscreen, win.geometry().getRect(), win.player.playbackState(),
          "finished=", win._done),
    results.append(("小窗", not win._fullscreen, win.geometry().size().width())),
])

# 2. 抓住右下角往外拖
def drag_corner():
    w, h = win.width(), win.height()
    start = QPoint(w - 3, h - 3)
    win.mousePressEvent(press(win, start))
    print("按下边角:", start, "edge=", win._edge)
    win.mouseMoveEvent(move_to(win, QPoint(w + 97, h + 53)))
    win.mouseReleaseEvent(release(win, QPoint(w + 97, h + 53)))


QTimer.singleShot(2000, drag_corner)
QTimer.singleShot(2400, lambda: [
    print("拖完:", win.geometry().getRect(), "state=", win.player.playbackState()),
    results.append(("缩放", win.width() > 600, win.width(), win.height())),
])

# 3. 再点一下 -> 回全屏，仍在播
QTimer.singleShot(2700, lambda: [
    win.mousePressEvent(press(win, QPoint(200, 200))),
    win.mouseReleaseEvent(release(win, QPoint(200, 200))),
])
QTimer.singleShot(3200, lambda: [
    print("点回全屏:", win._fullscreen, win.geometry().getRect(), win.player.playbackState(),
          "done=", win._done),
    results.append(("回全屏", win._fullscreen, win.player.playbackState())),
])

# 4. ESC 结束
QTimer.singleShot(3500, lambda: win.skip())
QTimer.singleShot(3900, lambda: [
    print("ESC 后 done=", win._done),
    print("汇总:", results),
    app.quit(),
])

app.exec()