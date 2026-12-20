"""用 Windows 真实鼠标点击（SetCursorPos + mouse_event）去点「播放列表…」。

QTest.mouseClick 是往指定控件塞事件，绕过了屏幕命中；这里走的是
操作系统 → 窗口 → 命中测试 的完整路径，和用户真正点一下完全一致。
"""
from __future__ import annotations

import ctypes
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import Qt, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from nosleep.config import Config  # noqa: E402
from nosleep.player import PlaybackEngine  # noqa: E402
from nosleep.scheduler import AlarmScheduler  # noqa: E402
from nosleep.sleepguard import SleepGuard  # noqa: E402
from nosleep.ui import MainWindow, PlaylistDialog  # noqa: E402
from nosleep.volume import VolumeController  # noqa: E402

user32 = ctypes.windll.user32

app = QApplication(sys.argv)
config = Config()
volume = VolumeController()
window = MainWindow(config, volume, PlaybackEngine(volume, config), AlarmScheduler(config, SleepGuard()))
window.setWindowFlag(Qt.WindowStaysOnTopHint, True)
window.move(200, 160)
window.show()
window.raise_()
window.activateWindow()

state = {}


def real_click() -> None:
    target = sys.argv[1] if len(sys.argv) > 1 else "btn"
    widget = window.list_summary if target == "summary" else window.list_btn
    window._refresh_list_summary()
    local = widget.mapToGlobal(widget.rect().center())
    dpr = window.devicePixelRatioF()
    phys_x, phys_y = int(local.x() * dpr), int(local.y() * dpr)
    print(f"点的是 {target}  逻辑坐标 = ({local.x()}, {local.y()})  dpr = {dpr}  物理 = ({phys_x}, {phys_y})")
    print("窗口是活动窗口 =", window.isActiveWindow())
    user32.SetCursorPos(phys_x, phys_y)
    user32.mouse_event(0x0002, 0, 0, 0, 0)   # LEFTDOWN
    user32.mouse_event(0x0004, 0, 0, 0, 0)   # LEFTUP
    state["clicked"] = True


def check() -> None:
    dialogs = [w for w in QApplication.topLevelWidgets() if isinstance(w, PlaylistDialog)]
    print("真实鼠标点击后对话框数 =", len(dialogs))
    for dialog in dialogs:
        print("  可见 =", dialog.isVisible(), " 是活动窗口 =", dialog.isActiveWindow(), " 几何 =", dialog.geometry())
        dialog.reject()
    app.quit()


QTimer.singleShot(700, real_click)
QTimer.singleShot(2400, check)
QTimer.singleShot(9000, app.quit)
app.exec()
print("done")
