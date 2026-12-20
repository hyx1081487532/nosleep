"""「立即试播」时长自测：设了秒数到点自己停，选 0 就回到原来的一轮行为。

跑法：.venv\\Scripts\\python.exe -u tools\\test_manual_span.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QObject, QTimer, Signal  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import nosleep.ui as ui  # noqa: E402
from nosleep.config import Config  # noqa: E402
from nosleep.player import PlaybackEngine  # noqa: E402
from nosleep.scheduler import AlarmScheduler  # noqa: E402
from nosleep.sleepguard import SleepGuard  # noqa: E402
from nosleep.volume import VolumeController  # noqa: E402

FAILS: list[str] = []
PLAYS: list[str] = []


class FakeVideo(QObject):
    finished = Signal(bool)
    failed = Signal(str)

    def __init__(self, path, parent=None) -> None:
        super().__init__()
        self.path = Path(path)
        PLAYS.append(self.path.name)

    def start(self) -> None:
        QTimer.singleShot(120, lambda: self.finished.emit(True))

    def skip(self) -> None:
        pass

    def deleteLater(self) -> None:
        pass


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"{'✓' if ok else '✗'} {name}{('  ' + detail) if detail else ''}")
    if not ok:
        FAILS.append(name)


def wait(app: QApplication, done, limit_ms: int = 5000) -> bool:
    from datetime import datetime

    start = datetime.now()
    while (datetime.now() - start).total_seconds() * 1000 < limit_ms:
        app.processEvents()
        if done():
            return True
        QTimer.singleShot(10, lambda: None)
        app.thread().msleep(10)
    return done()


def main() -> int:
    app = QApplication(sys.argv)
    ui.VideoWindow = FakeVideo
    config = Config()
    backup = config.get("manual_seconds", None)
    try:
        files = [Path("a.mp4"), Path("b.mp4")]
        config.set("play_mode", "sequence")
        config.set("wake_mode", "video")
        volume = VolumeController()
        engine = PlaybackEngine(volume, config)
        window = ui.MainWindow(config, volume, engine, AlarmScheduler(config, SleepGuard()))
        window._video_files = lambda: list(files)

        # 选时长：写进配置、按钮文字跟着变
        window._set_span(30)
        check("选 30 秒后按钮显示 30 秒", window.span_btn.text() == "30 秒", window.span_btn.text())
        check("选完写进配置", config.get("manual_seconds") == 30, str(config.get("manual_seconds")))

        # 设 1 秒，到点必须自己停
        PLAYS.clear()
        config.set("manual_seconds", 1)
        window.start_wake()
        check("一开始是「停止」", window.action_btn.text() == "停止", window.action_btn.text())
        wait(app, lambda: window._video_queue is None and window._video_win is None, 4000)
        check("到点自己收了", window._video_queue is None and window._video_win is None)
        check("确实放了东西", len(PLAYS) >= 1, str(len(PLAYS)))
        check("1 秒内没放成一大串", len(PLAYS) < 40, str(len(PLAYS)))
        check("停了以后按钮变回时长", window.span_btn.text() == "1 秒", window.span_btn.text())

        # 选 0：不额外计时，回到「播完一轮就收」
        window._set_span(0)
        PLAYS.clear()
        window.start_wake()
        wait(app, lambda: window._video_queue is None and window._video_win is None, 4000)
        check("选 0 时播完一轮就收", PLAYS == ["a.mp4", "b.mp4"], str(PLAYS))
        check("按钮显示「放到结束」", window.span_btn.text() == "放到结束", window.span_btn.text())

        window.deleteLater()
    finally:
        config.set("manual_seconds", backup if backup is not None else 0)
        config.save()

    print()
    if FAILS:
        print(f"FAILED {len(FAILS)}: {', '.join(FAILS)}")
        return 1
    print("RESULT OK 试播时长可调")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
