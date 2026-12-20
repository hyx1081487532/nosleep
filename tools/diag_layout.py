"""量 960×540 下内容到底超出多少：本地模式 vs 在线歌单模式。

在线模式多一行歌单输入框和提示，右列会被撑高，底部星期那一排就被挤出去了。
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


def measure(source: str) -> None:
    config = Config()
    backup = config.get("source")
    config.set("source", source)
    volume = VolumeController()
    window = MainWindow(config, volume, PlaybackEngine(volume, config), AlarmScheduler(config, SleepGuard()))
    window.resize(960, 540)
    window.show()
    app.processEvents()
    content = window._content
    print(
        f"[{source}] content 需要 {content.sizeHint().height()}px  "
        f"实际 {content.height()}px  溢出 {content.sizeHint().height() - content.height()}px"
    )
    window.close()
    config.set("source", backup)


measure("local")
measure("online")
print("done")
