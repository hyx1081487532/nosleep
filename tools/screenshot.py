"""把主界面渲染成 PNG，方便离线检查排版（深浅各一张）。"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from nosleep.config import Config  # noqa: E402
from nosleep.player import PlaybackEngine  # noqa: E402
from nosleep.scheduler import AlarmScheduler  # noqa: E402
from nosleep.sleepguard import SleepGuard  # noqa: E402
from nosleep.ui import MainWindow  # noqa: E402
from nosleep.volume import VolumeController  # noqa: E402


def main() -> None:
    app = QApplication(sys.argv)
    config = Config()
    volume = VolumeController()
    engine = PlaybackEngine(volume, config)
    scheduler = AlarmScheduler(config, SleepGuard())
    window = MainWindow(config, volume, engine, scheduler)
    # 预览图要一张看全，所以试出「刚好不用滚动」的高度（程序本身仍是可滚动的小窗）
    from PySide6.QtWidgets import QScrollArea

    area = window.findChild(QScrollArea)
    window.show()
    app.processEvents()
    if area is not None:
        bar = area.verticalScrollBar()
        for height in range(700, 1100, 4):
            window.setFixedSize(window.width(), height)
            app.processEvents()
            if not bar.isVisible() or bar.maximum() == 0:
                break

    out = ROOT / "docs"
    out.mkdir(exist_ok=True)

    def shoot() -> None:
        original = str(config.get("theme", "dark"))
        window.apply_theme("dark")
        window._refresh_status()
        app.processEvents()
        window.grab().save(str(out / "preview-dark.png"))
        window.apply_theme("light")
        window._refresh_status()
        app.processEvents()
        window.grab().save(str(out / "preview-light.png"))
        window.apply_theme(original)
        print("saved", out)
        app.quit()

    QTimer.singleShot(900, shoot)
    app.exec()


if __name__ == "__main__":
    main()