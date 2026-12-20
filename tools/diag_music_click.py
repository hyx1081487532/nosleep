"""用真实鼠标事件（不是 click()）点「播放列表…」，模拟人手操作。

click() 是程序化触发，绕过了坐标命中；真实点击要经过窗口的
mousePressEvent 和按钮命中测试，两条路可能不一样。
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QPoint, Qt, QTimer  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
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


def step1() -> None:
    btn = window.list_btn
    center = btn.mapTo(window, btn.rect().center())
    print("按钮在窗口内的中心 =", center, " 全局 =", btn.mapToGlobal(btn.rect().center()))
    print("该点上最上层的控件 =", type(window.childAt(center)).__name__ if window.childAt(center) else None)
    # 真实鼠标事件打在主窗口上，走完整的命中测试
    QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, center)


def step2() -> None:
    dialogs = [w for w in QApplication.topLevelWidgets() if isinstance(w, PlaylistDialog)]
    print("真实点击后对话框数 =", len(dialogs))
    for dialog in dialogs:
        print("  可见 =", dialog.isVisible(), " 几何 =", dialog.geometry(), " 条目 =", dialog.list.count())
        dialog.reject()
    app.quit()


QTimer.singleShot(600, step1)
QTimer.singleShot(1600, step2)
QTimer.singleShot(6000, app.quit)
app.exec()
print("done")
