"""按钮在窗口各种宽度下还看得见、点得到吗？

用户可能把窗口拉小过，卡片里的行会被压缩或隐藏——那就成了「看得见卡片、
按钮却不在原位」。这里逐个尺寸量按钮的实际矩形。
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication  # noqa: E402

from nosleep.config import Config  # noqa: E402
from nosleep.player import PlaybackEngine  # noqa: E402
from nosleep.scheduler import AlarmScheduler  # noqa: E402
from nosleep.sleepguard import SleepGuard  # noqa: E402
from nosleep.ui import MainWindow  # noqa: E402
from nosleep.volume import VolumeController  # noqa: E402

app = QApplication(sys.argv)
config = Config()
volume = VolumeController()
window = MainWindow(config, volume, PlaybackEngine(volume, config), AlarmScheduler(config, SleepGuard()))
window.show()
app.processEvents()

for width in (480, 560, 640, 760, 820, 960, 1100):
    height = int(width * 9 / 16)
    window.resize(width, height)
    app.processEvents()
    btn = window.list_btn
    rect = btn.geometry()
    inside = window.rect().contains(btn.mapTo(window, rect.center()))
    print(
        f"窗口 {width}x{height}: 按钮可见={btn.isVisible()} 尺寸={rect.width()}x{rect.height()} "
        f"在窗口内={inside} 文字={btn.text()!r}"
    )

window.resize(960, 540)
app.processEvents()
print("\n最终 960x540 按钮矩形 =", window.list_btn.mapTo(window, window.list_btn.rect().topLeft()))
