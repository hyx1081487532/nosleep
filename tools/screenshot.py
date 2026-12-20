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
    # 就是默认 16:9 的那块窗口，所见即所得
    window.show()
    out = ROOT / "docs"
    out.mkdir(exist_ok=True)

    def shoot() -> None:
        original = str(config.get("theme", "dark"))
        window.apply_theme("dark")
        window._refresh_status()
        app.processEvents()
        window.grab().save(str(out / "preview-dark.png"))
        app.processEvents()
        window.apply_theme("light")
        window._refresh_status()
        app.processEvents()
        window.grab().save(str(out / "preview-light.png"))
        window.apply_theme(original)
        print("saved", out, f"{window.width()}x{window.height()}")
        app.quit()

    QTimer.singleShot(900, shoot)
    app.exec()


if __name__ == "__main__":
    main()