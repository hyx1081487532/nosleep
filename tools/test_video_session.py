"""视频列表的会话流程自测：用假窗口顶替全屏视频，验证「放完接下一个」。

跑法：.venv\\Scripts\\python.exe -u tools\\test_video_session.py
"""
from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QObject, QTimer, Signal  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import nosleep.ui as ui  # noqa: E402
from nosleep.config import Config  # noqa: E402
from nosleep.player import PlaybackEngine  # noqa: E402
from nosleep.queue import MODE_SEQUENCE, MODE_SINGLE  # noqa: E402
from nosleep.scheduler import AlarmScheduler  # noqa: E402
from nosleep.sleepguard import SleepGuard  # noqa: E402
from nosleep.volume import VolumeController  # noqa: E402

FAILS: list[str] = []
PLAYS: list[str] = []


class FakeVideo(QObject):
    """不真的开窗口，start() 之后 60ms 就当这段视频自然放完了。"""

    finished = Signal(bool)
    failed = Signal(str)

    def __init__(self, path, parent=None) -> None:
        super().__init__()
        self.path = Path(path)
        self._done = False
        PLAYS.append(self.path.name)

    def start(self) -> None:
        QTimer.singleShot(60, lambda: self._finish(True))

    def skip(self) -> None:
        if not self._done:
            self._finish(False)

    def _finish(self, natural: bool) -> None:
        if self._done:
            return
        self._done = True
        self.finished.emit(natural)

    def deleteLater(self) -> None:  # 假窗口没有真资源
        pass


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"{'✓' if ok else '✗'} {name}{('  ' + detail) if detail else ''}")
    if not ok:
        FAILS.append(name)


def wait(app: QApplication, done, limit_ms: int = 4000) -> bool:
    """跑事件循环直到 done() 为真或超时。"""
    start = datetime.now()
    while (datetime.now() - start).total_seconds() * 1000 < limit_ms:
        app.processEvents()
        if done():
            return True
        QTimer.singleShot(10, lambda: None)
        app.thread().msleep(10)
    return done()


def make_window(app: QApplication, mode: str, files: list[Path]):
    config = Config()
    config.set("wake_mode", "video")
    config.set("play_mode", mode)
    volume = VolumeController()
    engine = PlaybackEngine(volume, config)
    scheduler = AlarmScheduler(config, SleepGuard())
    window = ui.MainWindow(config, volume, engine, scheduler)
    window._video_files = lambda: list(files)  # 列表里放假的三个视频
    return window, config, scheduler


def case_manual_one_round(app: QApplication) -> None:
    """不在叫醒时间点「立即试播」：顺序播完一轮就该收。"""
    PLAYS.clear()
    files = [Path("a.mp4"), Path("b.mp4"), Path("c.mp4")]
    window, config, scheduler = make_window(app, MODE_SEQUENCE, files)
    window.start_wake()
    finished = wait(
        app, lambda: window._video_queue is None and window._video_win is None
    )
    check("手动试播：顺序播完三个", PLAYS == ["a.mp4", "b.mp4", "c.mp4"], str(PLAYS))
    check("手动试播：一轮后自己收工", finished and window._session_volume is None)
    check("手动试播：只放视频不混音乐", not window.engine.running)
    window.deleteLater()


def case_in_window_loops(app: QApplication) -> None:
    """在叫醒时间窗内：放完继续下一个，直到窗口结束都不停。"""
    PLAYS.clear()
    files = [Path("a.mp4"), Path("b.mp4")]
    window, config, scheduler = make_window(app, MODE_SEQUENCE, files)
    now = datetime.now()
    scheduler.window = lambda _now=None: (now - timedelta(minutes=1), now + timedelta(minutes=5))
    window.start_wake()
    wait(app, lambda: len(PLAYS) >= 5, 4000)
    check("叫醒窗口内：一直循环放（>=5 段）", len(PLAYS) >= 5, str(PLAYS[:8]))
    check("叫醒窗口内：顺序 a,b,a,b", PLAYS[:4] == ["a.mp4", "b.mp4", "a.mp4", "b.mp4"], str(PLAYS[:4]))
    window.stop_wake(manual=False)
    stopped = wait(app, lambda: window._video_queue is None and window._video_win is None)
    check("叫醒窗口内：到点停止", stopped)
    window.deleteLater()


def case_single_mode(app: QApplication) -> None:
    PLAYS.clear()
    files = [Path("a.mp4"), Path("b.mp4")]
    window, config, scheduler = make_window(app, MODE_SINGLE, files)
    now = datetime.now()
    scheduler.window = lambda _now=None: (now - timedelta(minutes=1), now + timedelta(minutes=5))
    window.start_wake()
    wait(app, lambda: len(PLAYS) >= 4, 3000)
    check("单曲：一直重复第一个视频", PLAYS[:4] == ["a.mp4"] * 4, str(PLAYS[:6]))
    window.stop_wake()
    window.deleteLater()


def case_skip_stops(app: QApplication) -> None:
    PLAYS.clear()
    files = [Path("a.mp4"), Path("b.mp4")]
    window, config, scheduler = make_window(app, MODE_SEQUENCE, files)
    now = datetime.now()
    scheduler.window = lambda _now=None: (now - timedelta(minutes=1), now + timedelta(minutes=5))
    window.start_wake()
    wait(app, lambda: bool(PLAYS), 1000)
    window.stop_wake(manual=True)
    wait(app, lambda: window._video_queue is None, 1000)
    before = list(PLAYS)
    wait(app, lambda: False, 400)
    check("按停止后不再开新视频", PLAYS == before, f"{before} -> {PLAYS}")
    window.deleteLater()


def main() -> int:
    app = QApplication(sys.argv)
    ui.VideoWindow = FakeVideo  # 顶替真窗口，只测流程
    case_manual_one_round(app)
    case_in_window_loops(app)
    case_single_mode(app)
    case_skip_stops(app)
    print()
    if FAILS:
        print(f"FAILED {len(FAILS)}: {', '.join(FAILS)}")
        return 1
    print("RESULT OK 视频会话流程通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
