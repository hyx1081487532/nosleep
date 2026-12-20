"""全屏视频唤醒：黑底铺满、置顶，放完（或按 ESC）结束。

视频放不出来（没有画面 / 解码失败）时发 failed，让界面回退去放音乐，
免得「到点了却什么都没响」。
"""
from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QEvent, QPoint, QRect, Qt, QTimer, QUrl, Signal
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget


def log(message: str) -> None:
    """视频最容易在别人的电脑上出岔子，留个日志方便照着排查。"""
    try:
        base = os.environ.get("APPDATA") or str(Path.home())
        path = Path(base) / "nosleep" / "wake.log"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {message}\n")
    except OSError:
        pass


class VideoWindow(QWidget):
    finished = Signal(bool)  # True=自然放完（可以让列表接着放下一个），False=被跳过
    failed = Signal(str)  # 放不出来，附原因

    def __init__(self, path: str | Path, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._path = Path(path)
        self._done = False
        self._picture_ok = False
        self._fullscreen = True
        self._edge = 0
        self._press_pos = None
        self._press_geom = None
        self._moved = False
        self._started_fullscreen = False
        self._win_box: QRect | None = None

        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setWindowTitle("nosleep")
        self.setStyleSheet("background: #000000;")
        self.setMouseTracking(True)
        self.setMinimumSize(320, 180)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.video = QVideoWidget()
        self.video.setStyleSheet("background: #000000;")
        self.video.setAttribute(Qt.WA_TransparentForMouseEvents, True)  # 点击交给外层窗口
        layout.addWidget(self.video)

        self.hint = QLabel("点一下变成小窗 · ESC 结束", self)
        self.hint.setStyleSheet(
            "color: rgba(255,255,255,0.55); background: rgba(0,0,0,0.35);"
            "border-radius: 8px; padding: 6px 12px; font-size: 12px;"
        )
        self.hint.adjustSize()
        self.hint.setAttribute(Qt.WA_TransparentForMouseEvents, True)

        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.audio.setVolume(1.0)
        self.player.setAudioOutput(self.audio)
        self.player.setVideoOutput(self.video)
        self.player.mediaStatusChanged.connect(self._on_status)
        self.player.errorOccurred.connect(self._on_error)

        # 兜底：万一视频卡住不结束，也不至于一直黑屏挡着
        self._watchdog = QTimer(self)
        self._watchdog.setSingleShot(True)
        self._watchdog.timeout.connect(self.skip)
        self._watchdog.start(15 * 60 * 1000)

    # ---------- 控制 ----------
    def start(self) -> None:
        screen = self.screen()
        if screen is not None:
            self.setGeometry(screen.geometry())
        self.showFullScreen()
        self.raise_()
        self.activateWindow()
        self.setFocus(Qt.OtherFocusReason)
        self.setCursor(Qt.BlankCursor)
        log(f"打开视频 {self._path}")
        self.player.setSource(QUrl.fromLocalFile(str(self._path)))
        self.player.play()
        self._place_hint()

    def skip(self) -> None:
        log("跳过视频")
        self._close_once(natural=False)

    # ---------- 事件 ----------
    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if not self._fullscreen:
            self._win_box = self.geometry()  # 拖过的尺寸记下来，切回小窗时沿用
        self._place_hint()

    def moveEvent(self, event) -> None:
        super().moveEvent(event)
        if not self._fullscreen:
            self._win_box = self.geometry()

    def _place_hint(self) -> None:
        self.hint.adjustSize()
        self.hint.move(28, self.height() - self.hint.height() - 28)

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key_Escape, Qt.Key_Space, Qt.Key_Return):
            self.skip()
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event) -> None:
        # 手一抖点在屏幕上不该把叫醒掐掉：全屏 <-> 小窗来回切，视频照放。
        # 切换放在「松开」时做，否则按下切小窗、松开又按小窗规则切回全屏，一次点击会闪两下。
        if event.button() != Qt.LeftButton:
            super().mousePressEvent(event)
            return
        if self._fullscreen:
            self._started_fullscreen = True
            return
        self._edge = self._edge_at(event.position().toPoint())
        self._press_pos = event.globalPosition().toPoint()
        self._press_geom = self.geometry()
        self._moved = False

    def mouseMoveEvent(self, event) -> None:
        if self._fullscreen or self._press_pos is None:
            if not self._fullscreen:
                self.setCursor(self._cursor_for(self._edge_at(event.position().toPoint())))
            return
        pos = event.globalPosition().toPoint()
        dx = pos.x() - self._press_pos.x()
        dy = pos.y() - self._press_pos.y()
        if not self._moved and abs(dx) < 3 and abs(dy) < 3:
            return
        self._moved = True
        box = QRect(self._press_geom)
        if self._edge & 1:
            box.setLeft(box.left() + dx)
        if self._edge & 2:
            box.setRight(box.right() + dx)
        if self._edge & 4:
            box.setTop(box.top() + dy)
        if self._edge & 8:
            box.setBottom(box.bottom() + dy)
        if self._edge == 0:
            box.moveTo(self._press_geom.topLeft() + QPoint(dx, dy))
        self.setGeometry(box)

    def mouseReleaseEvent(self, event) -> None:
        if self._started_fullscreen:
            # 全屏时按下、松开才算一次点击，避免一次点击闪两下
            self._started_fullscreen = False
            self.toggle_size()
            return
        if self._fullscreen:
            super().mouseReleaseEvent(event)
            return
        # 只是点了一下（没拖没缩放）就回全屏
        if not self._moved and self._edge == 0:
            self.toggle_size()
        self._press_pos = None
        self._edge = 0
        self.setCursor(self._cursor_for(self._edge_at(event.position().toPoint())))

    def leaveEvent(self, event) -> None:
        if not self._fullscreen:
            self.setCursor(Qt.ArrowCursor)
        super().leaveEvent(event)

    # ---------- 拉伸边角 ----------
    EDGE = 8

    def _edge_at(self, pos) -> int:
        box = self.rect()
        flags = 0
        if pos.x() <= self.EDGE:
            flags |= 1
        elif pos.x() >= box.width() - self.EDGE:
            flags |= 2
        if pos.y() <= self.EDGE:
            flags |= 4
        elif pos.y() >= box.height() - self.EDGE:
            flags |= 8
        return flags

    @staticmethod
    def _cursor_for(flags: int):
        if flags in (1, 2):
            return Qt.SizeHorCursor
        if flags in (4, 8):
            return Qt.SizeVerCursor
        if flags in (1 | 4, 2 | 8):
            return Qt.SizeFDiagCursor
        if flags in (2 | 4, 1 | 8):
            return Qt.SizeBDiagCursor
        return Qt.ArrowCursor

    def toggle_size(self) -> None:
        if self._fullscreen:
            self._enter_windowed()
        else:
            self._enter_fullscreen()

    def _enter_windowed(self) -> None:
        self._fullscreen = False
        log("切换成小窗继续播放")
        screen = self.screen() or QApplication.primaryScreen()
        area = screen.availableGeometry() if screen else self.geometry()
        if self._win_box is not None and self._win_box.width() >= 320:
            box = self._win_box  # 记住上次拖出来的大小和位置
        else:
            width = min(560, int(area.width() * 0.42))
            height = max(200, int(width * 9 / 16))
            box = QRect(area.right() - width - 24, area.bottom() - height - 24, width, height)
        self.showNormal()
        self.setGeometry(box)
        self.setCursor(Qt.ArrowCursor)
        self.hint.setText("拖边角缩放 · 点一下回全屏 · ESC 结束")
        self.raise_()
        self.activateWindow()
        self._place_hint()

    def _enter_fullscreen(self) -> None:
        self._fullscreen = True
        log("切换回全屏")
        screen = self.screen() or QApplication.primaryScreen()
        if screen is not None:
            self.setGeometry(screen.geometry())
        self.showFullScreen()
        self.setCursor(Qt.BlankCursor)
        self.hint.setText("点一下变成小窗 · ESC 结束")
        self.raise_()
        self.activateWindow()
        self.setFocus(Qt.OtherFocusReason)
        self._place_hint()

    def changeEvent(self, event) -> None:
        # 从任务栏恢复回来后重新置顶，别被别的窗口压住
        if event.type() == QEvent.WindowStateChange and not self.isMinimized():
            self.raise_()
            self.activateWindow()
        super().changeEvent(event)

    def closeEvent(self, event) -> None:
        self.player.stop()
        self.unsetCursor()
        super().closeEvent(event)

    def _on_status(self, status: QMediaPlayer.MediaStatus) -> None:
        if status == QMediaPlayer.LoadedMedia:
            # 有些 mp4 只有音轨（比如默认那首开场曲），全屏黑着很难看，
            # 等解码信息到位后再确认一次到底有没有画面。
            QTimer.singleShot(600, self._check_picture)
        elif status == QMediaPlayer.EndOfMedia:
            log("视频放完")
            self._close_once(natural=True)

    def _check_picture(self) -> None:
        if self._done:
            return
        self._arm_watchdog()
        if self.player.hasVideo():
            self._picture_ok = True
            log("画面正常")
        else:
            log("这个文件没有画面")
            self._fail("这个文件只有声音没有画面")

    def _arm_watchdog(self) -> None:
        """卡住兜底按片长算：短片子卡 15 分钟太憨，长片子 15 分钟又不够。"""
        duration = int(self.player.duration())
        limit = max(15 * 60 * 1000, duration + 60_000)
        self._watchdog.start(limit)

    def _on_error(self, error: QMediaPlayer.Error, message: str) -> None:
        if error == QMediaPlayer.NoError or self._done:
            return
        log(f"播放出错 {error} {message}")
        if self._picture_ok:
            self._close_once(natural=True)  # 放到一半出错，就当这首放完了，接着放下一个
        else:
            self._fail(message or "视频打不开")

    def _fail(self, reason: str) -> None:
        if self._done:
            return
        self._done = True
        self._watchdog.stop()
        self.player.stop()
        self.hide()
        self.close()
        self.failed.emit(reason)

    def _close_once(self, natural: bool = True) -> None:
        if self._done:
            return
        self._done = True
        self._watchdog.stop()
        self.player.stop()
        self.hide()
        self.close()
        self.finished.emit(natural)