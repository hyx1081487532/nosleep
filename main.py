"""nosleep 入口。

用法：
    python main.py            正常启动
    python main.py --hidden   开机自启模式，只进托盘
    python main.py --selftest 自检（音量 / 曲库 / 时间计算）
    python main.py --playtest 放 6 秒音频验证解码与音量还原
"""
from __future__ import annotations

import argparse
import ctypes
import sys
from pathlib import Path


def _enable_dpi_awareness() -> None:
    """声明 per-monitor DPI 感知。

    不做这件事时 Windows 会把窗口整体放大一遍（200% 缩放 → 界面直接被推出屏幕外），
    做了之后 Qt 拿到的是真实 DPI，界面在该多大就多大、也不会糊。
    """
    if sys.platform != "win32":
        return
    try:  # Win10 1703+
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        return
    except Exception:
        pass
    try:  # Win8.1+
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


_enable_dpi_awareness()

sys.path.insert(0, str(Path(__file__).resolve().parent))


def selftest() -> int:
    from nosleep.config import (
        Config,
        appdata_dir,
        config_path,
        default_music_dir,
        default_video_dir,
        ensure_bundled_music,
        ensure_video_dir,
    )
    from nosleep.scheduler import AlarmScheduler
    from nosleep.sleepguard import SleepGuard
    from nosleep.sources import cache_size_mb, scan_local
    from nosleep.volume import VolumeController

    ensure_bundled_music()
    ensure_video_dir()
    lines: list[str] = []

    def log(message: str) -> None:
        lines.append(message)
        print(message)

    config = Config()
    volume = VolumeController()
    log(f"[配置] {config_path()}")
    log(f"[设置] 开始 {config.get('start_time')} 结束 {config.get('end_time')} 音量 {config.get('play_volume')}")
    log(f"[音量] 可用={volume.available} 当前={volume.get_percent()}% 错误={volume.error}")

    folder = Path(str(config.get("music_dir") or default_music_dir()))
    playlist = scan_local(folder)
    log(f"[曲库] {folder} -> {len(playlist.tracks)} 首, 在线缓存 {cache_size_mb()} MB")
    for track in playlist.tracks[:5]:
        log(f"       - {track.title} ({track.local_path.name if track.local_path else ''})")

    vdir = Path(str(config.get("video_dir") or default_video_dir()))
    videos = sorted(p.name for p in vdir.glob("*") if p.suffix.lower() in {".mp4", ".mkv", ".mov", ".webm", ".avi"})
    log(f"[视频] {vdir} -> {len(videos)} 个: {', '.join(videos) or '（空）'}")

    scheduler = AlarmScheduler(config, SleepGuard())
    start, end = scheduler.window()
    log(f"[窗口] {start.strftime('%H:%M')} -> {end.strftime('%H:%M')} 工作日={config.get('weekdays')}")
    nxt = scheduler.next_alarm()
    log(f"[下次] {nxt.strftime('%Y-%m-%d %H:%M') if nxt else '无'} 倒计时 {scheduler.countdown_seconds()}s")

    try:
        (appdata_dir() / "selftest.log").write_text("\n".join(lines), encoding="utf-8")
    except OSError:
        pass
    return 0


def playtest() -> int:
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from nosleep.config import Config, default_music_dir
    from nosleep.player import PlaybackEngine
    from nosleep.sources import scan_local
    from nosleep.volume import VolumeController

    app = QApplication(sys.argv)
    config = Config()
    volume = VolumeController()
    before = volume.get_percent()
    engine = PlaybackEngine(volume, config)
    engine.state_changed.connect(lambda s: print(f"[状态] {s}"))
    engine.track_changed.connect(lambda t, m: print(f"[曲目] {t} {m}"))
    engine.notice.connect(lambda msg: print(f"[提示] {msg}"))

    playlist = scan_local(str(config.get("music_dir") or default_music_dir()))
    if not playlist.tracks:
        print("[失败] 曲库为空")
        return 1
    engine.start(playlist, 40, 1.0)
    print(f"[音量] 播放前 {before}% -> 播放中 {volume.get_percent()}%")

    def finish() -> None:
        engine.stop(0.5)
        QTimer.singleShot(1200, lambda: (print(f"[音量] 还原后 {volume.get_percent()}%"), app.quit()))

    QTimer.singleShot(6000, finish)
    return app.exec()


def main() -> int:
    parser = argparse.ArgumentParser(prog="nosleep")
    parser.add_argument("--hidden", action="store_true", help="启动后只进托盘")
    parser.add_argument("--selftest", action="store_true")
    parser.add_argument("--playtest", action="store_true")
    args, rest = parser.parse_known_args()

    if args.selftest:
        return selftest()
    if args.playtest:
        return playtest()

    from nosleep.app import run_gui

    return run_gui([sys.argv[0], *rest], hidden=args.hidden)


if __name__ == "__main__":
    raise SystemExit(main())