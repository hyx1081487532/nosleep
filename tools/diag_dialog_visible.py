"""对话框打开了，但它真的在屏幕上看得见吗？

程序化点击能建出对话框，但如果它被无边框主窗口盖住、或者跑到屏幕外，
用户看到的就是「点了没反应」。这里截真桌面来判定。
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from nosleep.config import Config  # noqa: E402
from nosleep.player import PlaybackEngine  # noqa: E402
from nosleep.scheduler import AlarmScheduler  # noqa: E402
from nosleep.sleepguard import SleepGuard  # noqa: E402
from nosleep.ui import MainWindow, PlaylistDialog  # noqa: E402
from nosleep.volume import VolumeController  # noqa: E402

app = QApplication(sys.argv)
config = Config()
volume = VolumeController()
window = MainWindow(config, volume, PlaybackEngine(volume, config), AlarmScheduler(config, SleepGuard()))
window.show()
window.raise_()
window.activateWindow()


def open_it() -> None:
    window.list_btn.click()          # 阻塞在 exec，直到下面的 timer 关掉它


def check() -> None:
    screen = QGuiApplication.primaryScreen()
    dialogs = [w for w in QApplication.topLevelWidgets() if isinstance(w, PlaylistDialog)]
    print("对话框数 =", len(dialogs))
    for dialog in dialogs:
        print("  可见 =", dialog.isVisible(), " 是活动窗口 =", dialog.isActiveWindow())
        print("  几何 =", dialog.geometry())
        # 抓对话框中心的那个屏幕像素，看是不是对话框自己（粉色按钮在底下）
        pix = screen.grabWindow(0)
        center = dialog.geometry().center()
        pix.copy(center.x() - 40, center.y() - 40, 80, 80).save(str(ROOT / "build" / "pixel-at-dialog.png"))
        pix.copy(dialog.geometry()).save(str(ROOT / "build" / "screen-at-dialog.png"))
        print("  主窗口是活动窗口 =", window.isActiveWindow())
        dialog.reject()
    app.quit()


QTimer.singleShot(500, open_it)
QTimer.singleShot(2500, check)
QTimer.singleShot(8000, app.quit)
app.exec()
print("done")
