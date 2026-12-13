import sys
from pathlib import Path
sys.path.insert(0, r"D:\nosleep")
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt, QTimer
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication
from nosleep.app import NosleepApp

app = QApplication(sys.argv)
core = NosleepApp(app)
win = core.window
win.show()
out = Path(r"D:\nosleep\docs")

def press(pos):
    return QMouseEvent(QEvent.MouseButtonPress, QPointF(pos), QPointF(win.mapToGlobal(pos)),
                       Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)

def probe():
    for p in [QPoint(2, 300), QPoint(16, 300), QPoint(200, 16), QPoint(200, 300),
              QPoint(win.width() - 16, 300), QPoint(win.width() - 2, 300), QPoint(200, win.height() - 16)]:
        print(p, "->", win._edge_at(p), "cursor", win._cursor_for(win._edge_at(p)))
    ev = press(QPoint(16, 300))
    win.mousePressEvent(ev)
    print("按左边框未崩溃, _resize_edge=", win._resize_edge)
    win.mouseReleaseEvent(QMouseEvent(QEvent.MouseButtonRelease, QPointF(QPoint(16, 300)), QPointF(win.mapToGlobal(QPoint(16, 300))), Qt.LeftButton, Qt.NoButton, Qt.NoModifier))

QTimer.singleShot(700, probe)
QTimer.singleShot(900, lambda: win.resize(900, 900))
QTimer.singleShot(1300, lambda: win.grab().save(str(out / "main-900.png")))
QTimer.singleShot(1600, lambda: (print("900 ok"), app.quit()))
app.exec()
