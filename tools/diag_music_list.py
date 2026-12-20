"""诊断：真实配置下点「播放列表…」到底发生了什么。

不替换任何东西，用真实曲库、真实窗口，把控件位置、对话框几何、屏幕范围全打出来。
跑法：.venv\\Scripts\\python.exe -u tools\\diag_music_list.py
"""
from __future__ import annotations

import sys
import traceback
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
window = MainWindow(config, VolumeController(), PlaybackEngine(VolumeController(), config), AlarmScheduler(config, SleepGuard()))
window.show()

screen = QGuiApplication.primaryScreen()
print("屏幕可用区域 =", screen.availableGeometry())
print("窗口几何 =", window.geometry())


def step1() -> None:
    btn = window.list_btn
    print("按钮文字 =", repr(btn.text()), " 可见 =", btn.isVisible(), " 尺寸 =", btn.size())
    print("按钮在屏幕上的位置 =", btn.mapToGlobal(btn.rect().topLeft()))
    print("按钮 enabled =", btn.isEnabled())
    try:
        playlist = window._raw_playlist()
        print("曲库 =", playlist.name, " 曲目数 =", len(playlist.tracks))
        for track in playlist.tracks[:3]:
            print("   ", track.key, "|", track.display)
    except Exception:
        print("!! _raw_playlist 抛异常:")
        traceback.print_exc()
    try:
        print("_ordered 前 3 =", [t.key for t in window._ordered(window._raw_playlist()).tracks[:3]])
    except Exception:
        print("!! _ordered 抛异常:")
        traceback.print_exc()
    try:
        btn.click()
        print("click() 正常返回")
    except Exception:
        print("!! click 抛异常:")
        traceback.print_exc()


def step2() -> None:
    dialogs = [w for w in QApplication.topLevelWidgets() if isinstance(w, PlaylistDialog)]
    print("对话框实例 =", len(dialogs))
    for dialog in dialogs:
        geo = dialog.geometry()
        print("  可见 =", dialog.isVisible(), " 几何 =", geo, " 条目 =", dialog.list.count())
        on_screen = screen.availableGeometry().intersects(geo)
        print("  和屏幕有交集 =", on_screen)
        path = ROOT / "build" / "diag-dialog.png"
        dialog.grab().save(str(path))
        print("  截图 =", path)
        dialog.reject()
    app.quit()


QTimer.singleShot(400, step1)
QTimer.singleShot(1400, step2)
QTimer.singleShot(6000, app.quit)
app.exec()
