"""应用装配：托盘、单实例、定时调度、退出时还原音量。"""
from __future__ import annotations

import ctypes
import sys
from datetime import date

from PySide6.QtCore import QTimer
from PySide6.QtGui import QAction, QIcon
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from . import autostart
from .config import AUTHOR, BLOG_URL, Config, ensure_bundled_music, ensure_video_dir, resource_dir
from .player import PlaybackEngine
from .scheduler import AlarmScheduler
from .sleepguard import SleepGuard
from .ui import MainWindow
from .volume import VolumeController
from .wake import WakeTimer
from .waketask import WakeTask

APP_ID = "xiaoqueqiao.nosleep"
SERVER_NAME = "nosleep-single-instance"


def _set_app_id() -> None:
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    except Exception:
        pass


class NosleepApp:
    def __init__(self, argv: list[str], hidden: bool = False) -> None:
        self.qi = QApplication.instance() or QApplication(argv)
        self.qi.setApplicationName("nosleep")
        self.qi.setQuitOnLastWindowClosed(False)

        self.config = Config()
        ensure_bundled_music()
        ensure_video_dir()
        self.volume = VolumeController()
        self.guard = SleepGuard()
        self.engine = PlaybackEngine(self.volume, self.config)
        self.wake_timer = WakeTimer()
        self.wake_task = WakeTask()
        self.scheduler = AlarmScheduler(self.config, self.guard, self.wake_timer, self.wake_task)
        self.window = MainWindow(self.config, self.volume, self.engine, self.scheduler)

        if bool(self.config.get("autostart", True)):
            # 每次启动都重写一遍，万一 exe 被挪了位置，自启路径也跟着更新
            autostart.set_enabled(True)

        self.icon = QIcon(str(resource_dir() / "assets" / "icon.ico"))
        self._build_tray()
        self._wire()

        self.ticker = QTimer()
        self.ticker.setInterval(500)
        self.ticker.timeout.connect(self.scheduler.tick)
        self.ticker.start()

        if bool(self.config.get("auto_check_update", True)):
            self._maybe_auto_update()

        if not hidden:
            self.show_window()
        else:
            self.tray.showMessage(
                "nosleep", "我在托盘里待命，到点自己响。", QSystemTrayIcon.Information, 3000
            )

    # ---------- 托盘 ----------
    def _build_tray(self) -> None:
        self.tray = QSystemTrayIcon(self.icon, self.qi)
        self.tray.setToolTip(f"nosleep · {AUTHOR}")
        menu = QMenu()

        self.act_show = QAction("打开面板", self.qi)
        self.act_show.triggered.connect(self.show_window)
        menu.addAction(self.act_show)

        self.act_play = QAction("立即叫醒", self.qi)
        self.act_play.triggered.connect(self.manual_play)
        menu.addAction(self.act_play)

        self.act_skip = QAction("今天不响", self.qi)
        self.act_skip.setCheckable(True)
        self.act_skip.setChecked(self.scheduler.skipped_today())
        self.act_skip.triggered.connect(self.toggle_skip)
        menu.addAction(self.act_skip)

        menu.addSeparator()

        self.act_startup = QAction("开机自启", self.qi)
        self.act_startup.setCheckable(True)
        self.act_startup.setChecked(autostart.is_enabled())
        self.act_startup.triggered.connect(self.toggle_autostart)
        menu.addAction(self.act_startup)

        self.act_update = QAction("检查更新", self.qi)
        self.act_update.triggered.connect(self.check_update)
        menu.addAction(self.act_update)

        menu.addSeparator()
        act_blog = QAction(f"博客 · {BLOG_URL}", self.qi)
        act_blog.triggered.connect(self.open_blog)
        menu.addAction(act_blog)

        act_quit = QAction("退出", self.qi)
        act_quit.triggered.connect(self.quit)
        menu.addAction(act_quit)

        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.show_window()

    # ---------- 接线 ----------
    def _wire(self) -> None:
        self.scheduler.wake.connect(self.auto_play)
        self.scheduler.finish.connect(self.auto_stop)
        self.engine.state_changed.connect(self._on_state)

    def _on_state(self, state: str) -> None:
        playing = state in ("playing", "loading")
        self.act_play.setText("停止播放" if playing else "立即叫醒")
        self.window.action_btn.setText("停止" if playing else "立即试播")

    def auto_play(self) -> None:
        self.window.start_wake(manual=False)
        self.tray.showMessage("nosleep", "到点啦，开始叫醒", QSystemTrayIcon.Information, 4000)

    def auto_stop(self) -> None:
        self.window.stop_wake()

    def manual_play(self) -> None:
        if self.engine.running or self.window._video_win is not None:
            self.window.stop_wake(manual=True)
            return
        self.window.start_wake()

    def toggle_skip(self, checked: bool) -> None:
        self.scheduler.skip_today(checked)

    def toggle_autostart(self, checked: bool) -> None:
        autostart.set_enabled(checked)
        self.config.set("autostart", bool(checked))
        self.config.save()
        self.window.autostart_check.blockSignals(True)
        self.window.autostart_check.setChecked(bool(checked))
        self.window.autostart_check.blockSignals(False)

    def open_blog(self) -> None:
        self.window._open_blog()

    def check_update(self) -> None:
        self.show_window()
        self.window.check_update(manual=True)

    def _maybe_auto_update(self) -> None:
        """一天只查一次，免得每次开机都往 GitHub 打请求。"""
        today = date.today().isoformat()
        if str(self.config.get("last_update_check", "")) == today:
            return
        self.config.set("last_update_check", today)
        self.config.save()
        QTimer.singleShot(5000, lambda: self.window.check_update())

    def show_window(self) -> None:
        self.window.show()
        self._center()
        QTimer.singleShot(60, self._center)
        QTimer.singleShot(260, self._log_geometry)
        self.window.raise_()
        self.window.activateWindow()
        self.act_skip.setChecked(self.scheduler.skipped_today())
        self.act_startup.setChecked(autostart.is_enabled())

    def _center(self) -> None:
        screen = self.window.screen() or QApplication.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry()
        self.window.move(
            area.center().x() - self.window.width() // 2,
            area.center().y() - self.window.height() // 2,
        )

    def _log_geometry(self) -> None:
        try:
            from .config import appdata_dir

            screen = self.window.screen() or QApplication.primaryScreen()
            area = screen.availableGeometry() if screen else None
            line = (
                f"pos=({self.window.x()},{self.window.y()}) size={self.window.width()}x{self.window.height()} "
                f"screen_area={area} dpr={screen.devicePixelRatio() if screen else '?'}\n"
            )
            with (appdata_dir() / "gui.log").open("a", encoding="utf-8") as handle:
                handle.write(line)
        except OSError:
            pass

    def quit(self) -> None:
        try:
            self.window.stop_wake()
            self.guard.release()
            self.wake_timer.close()
            if self.engine._snapshot is not None:  # 兜底：再还一次音量
                self.volume.restore(self.engine._snapshot)
        finally:
            self.tray.hide()
            self.qi.quit()

    def run(self) -> int:
        return self.qi.exec()


def _already_running() -> bool:
    """已经有实例在跑就把它叫出来，然后自己退出。"""
    socket = QLocalSocket()
    socket.connectToServer(SERVER_NAME)
    if socket.waitForConnected(300):
        socket.write(b"show\n")
        socket.waitForBytesWritten(300)
        socket.disconnectFromServer()
        return True
    return False


def run_gui(argv: list[str], hidden: bool = False) -> int:
    _set_app_id()
    if _already_running():
        return 0
    app = NosleepApp(argv, hidden=hidden)
    server = QLocalServer()
    QLocalServer.removeServer(SERVER_NAME)
    server.listen(SERVER_NAME)
    server.newConnection.connect(lambda: app.show_window())
    return app.run()