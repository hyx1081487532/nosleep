"""界面上的两个「播放列表…」按钮自测：能不能打开、保存后有没有写进配置。

上一版这里出过问题——按钮槽函数里抛异常，窗口版没有控制台，表现就是「点了没反应」。
跑法：.venv\\Scripts\\python.exe -u tools\\test_ui_playlist.py
"""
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
from nosleep.sources import Playlist, Track  # noqa: E402
from nosleep.ui import MainWindow, PlaylistDialog  # noqa: E402
from nosleep.volume import VolumeController  # noqa: E402

FAILS: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"{'✓' if ok else '✗'} {name}{('  ' + detail) if detail else ''}")
    if not ok:
        FAILS.append(name)


def find_dialog() -> PlaylistDialog | None:
    for widget in QApplication.topLevelWidgets():
        if isinstance(widget, PlaylistDialog) and widget.isVisible():
            return widget
    return None


def main() -> int:
    app = QApplication(sys.argv)
    config = Config()
    # 这是真配置（%APPDATA%\nosleep），先存原值再清空，测完必须还原，
    # 否则假文件名会留在 music_order 里影响用户真实曲库的顺序
    old_music = list(config.get("music_order") or [])
    old_video = list(config.get("video_order") or [])
    config.set("music_order", [])
    config.set("video_order", [])
    config.save()
    volume = VolumeController()
    engine = PlaybackEngine(volume, config)
    scheduler = AlarmScheduler(config, SleepGuard())
    window = MainWindow(config, volume, engine, scheduler)
    window.show()

    fake = Playlist(
        name="假曲库",
        tracks=[Track(title=f"曲目{i}", local_path=Path(f"c{i}.mp3")) for i in range(1, 4)],
        source="local",
    )
    window._raw_playlist = lambda: fake          # 不依赖真实文件夹
    window._video_files = lambda: [Path("x.mp4"), Path("y.mp4")]
    saved: dict[str, object] = {}

    def step_music() -> None:
        try:
            window.list_btn.click()
        except Exception as exc:  # noqa: BLE001
            check("音乐播放列表按钮不抛异常", False, repr(exc))
            app.quit()

    def after_music() -> None:
        dialog = find_dialog()
        check("音乐：对话框打开了", dialog is not None)
        if dialog is None:
            app.quit()
            return
        check("音乐：条目数 3", dialog.list.count() == 3, str(dialog.list.count()))
        dialog.list.setCurrentRow(2)
        dialog._to_edge(0)                        # 第三首置顶
        saved["order"] = dialog.order()
        dialog.accept()

    def step_video() -> None:
        saved["music_order"] = list(config.get("music_order") or [])
        try:
            window.video_list_btn.click()
        except Exception as exc:  # noqa: BLE001
            check("视频播放列表按钮不抛异常", False, repr(exc))
            app.quit()
    def after_video() -> None:
        dialog = find_dialog()
        check("视频：对话框打开了", dialog is not None)
        if dialog is None:
            app.quit()
            return
        check("视频：条目数 2", dialog.list.count() == 2, str(dialog.list.count()))
        dialog.list.setCurrentRow(1)              # 用户先点第二项，再按上移
        dialog._move(-1)
        saved["video_order"] = dialog.order()
        dialog.accept()

        # 另一处坑：不点选任何一行就按「置底」，以前完全没反应
        probe = PlaylistDialog(
            window, "未选中测试", [("a", "A"), ("b", "B"), ("c", "C")], "", ""
        )
        probe._to_edge(-1)
        saved["no_pick"] = probe.order()
        probe.close()

    def finish() -> None:
        check(
            "音乐：保存的顺序写进配置且第三首在最前",
            saved.get("music_order") == ["c3.mp3", "c1.mp3", "c2.mp3"],
            str(saved.get("music_order")),
        )
        check(
            "视频：保存的顺序写进配置",
            saved.get("video_order") == ["y.mp4", "x.mp4"],
            str(saved.get("video_order")),
        )
        check(
            "未点选任何一行时按钮仍然生效",
            saved.get("no_pick") == ["b", "c", "a"],
            str(saved.get("no_pick")),
        )
        # 播放时确实按这个顺序拿歌
        config.set("music_order", ["c3.mp3", "c1.mp3", "c2.mp3"])
        order = [t.key for t in window._ordered(fake).tracks]
        check("播放时按保存的顺序取曲目", order == ["c3.mp3", "c1.mp3", "c2.mp3"], str(order))
        # 还原用户原本的顺序
        config.set("music_order", old_music)
        config.set("video_order", old_video)
        config.save()
        app.quit()

    QTimer.singleShot(200, step_music)
    QTimer.singleShot(600, after_music)
    QTimer.singleShot(900, step_video)
    QTimer.singleShot(1300, after_video)
    QTimer.singleShot(1700, finish)
    QTimer.singleShot(6000, app.quit)
    app.exec()

    print()
    if FAILS:
        print(f"FAILED {len(FAILS)}: {', '.join(FAILS)}")
        return 1
    print("RESULT OK 两个播放列表入口都正常")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
