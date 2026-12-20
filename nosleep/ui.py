"""主界面：无边框卡片式布局，深浅两套主题，全部样式集中在 PALETTES + QSS 里。"""
from __future__ import annotations

import re
import shutil
import threading
import time
from datetime import datetime
from pathlib import Path

from PySide6.QtGui import (
    QAction,
    QColor,
    QFont,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPixmap,
)
from PySide6.QtCore import QPoint, QRect, QRectF, Qt, QTime, QTimer, Signal, QObject
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QCheckBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QSizePolicy,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from .config import (
    AUTHOR,
    BLOG_URL,
    Config,
    appdata_dir,
    default_music_dir,
    default_video_dir,
    ensure_video_dir,
    resource_dir,
)
from .player import PlaybackEngine
from .queue import MODE_HINTS, MODE_LABELS, MODES, PlayQueue, normalize_mode, sort_by_saved
from .scheduler import AlarmScheduler
from .sources import NeteaseClient, Playlist, SourceError, cache_size_mb, scan_local
from .updater import UpdateChecker, UpdateInstaller
from .video import VideoWindow
from .volume import VolumeController, VolumeSnapshot
from . import __version__

WEEK_LABELS = ["一", "二", "三", "四", "五", "六", "日"]

# 「立即试播」这次放多久。0 = 不额外计时，交给叫醒窗口/整轮走完
MANUAL_SPANS: tuple[tuple[int, str], ...] = (
    (30, "30 秒"),
    (60, "1 分钟"),
    (180, "3 分钟"),
    (300, "5 分钟"),
    (600, "10 分钟"),
    (0, "放到结束"),
)

PALETTES: dict[str, dict[str, str]] = {
    "dark": {
        "root_bg": "#0E0E13",
        "root_border": "rgba(255,255,255,0.07)",
        "card_bg": "#16161F",
        "card_border": "rgba(255,255,255,0.05)",
        "hero_bg": "qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #221B33,stop:.55 #2B1830,stop:1 #1B1428)",
        "text": "#EDEDF2",
        "text_dim": "#9A9AA8",
        "text_faint": "#6C6C7C",
        "field_bg": "#1F1F2B",
        "field_border": "rgba(255,255,255,0.09)",
        "seg_bg": "#1A1A24",
        "seg_active": "#2C2C42",
        "day_bg": "#1C1C26",
        "day_border": "rgba(255,255,255,0.07)",
        "track_bg": "#252533",
        "ghost_border": "rgba(255,255,255,0.14)",
        "overlay": "rgba(9,9,14,0.52)",  # 背景图上这层压暗，卡片字才看得清
        "icon": "assets/icon.png",
    },
    "light": {
        "root_bg": "#F4F4F7",
        "root_border": "rgba(0,0,0,0.06)",
        "card_bg": "#FFFFFF",
        "card_border": "rgba(0,0,0,0.05)",
        "hero_bg": "qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #FFF1F7,stop:.55 #F5EDFF,stop:1 #EFF3FF)",
        "text": "#18181B",
        "text_dim": "#5C5C66",
        "text_faint": "#8E8E9A",
        "field_bg": "#F7F7FA",
        "field_border": "rgba(0,0,0,0.09)",
        "seg_bg": "#EFEFF4",
        "seg_active": "#FFFFFF",
        "day_bg": "#F7F7FA",
        "day_border": "rgba(0,0,0,0.08)",
        "track_bg": "#E7E7EE",
        "ghost_border": "rgba(0,0,0,0.12)",
        "overlay": "rgba(247,247,251,0.70)",  # 浅色主题下压一层白，字才不发灰
        "icon": "assets/icon.png",
    },
}

ACCENT = "#F0669B"
ACCENT2 = "#9E6BF5"


def _alpha(color: str, alpha: float) -> str:
    """把不透明色换成半透明，背景图才透得出来。"""
    if color.startswith("#") and len(color) == 7:
        r, g, b = (int(color[i : i + 2], 16) for i in (1, 3, 5))
        return f"rgba({r},{g},{b},{alpha})"
    if color.startswith("rgba("):
        parts = color[5:-1].split(",")
        return f"rgba({parts[0]},{parts[1]},{parts[2]},{alpha})"
    return color


def _color(value: str) -> QColor:
    """QColor 不认 CSS 的 rgba()，这里自己拆一下。"""
    if value.startswith("rgba("):
        parts = value[5:-1].split(",")
        color = QColor(int(parts[0]), int(parts[1]), int(parts[2]))
        color.setAlphaF(float(parts[3]))
        return color
    return QColor(value)


def _glass(p: dict[str, str]) -> dict[str, str]:
    """有背景图时卡片改成半透明，不然图只露在外面几条缝。"""
    q = dict(p)
    q["card_bg"] = _alpha(p["card_bg"], 0.82)
    q["field_bg"] = _alpha(p["field_bg"], 0.80)
    q["seg_bg"] = _alpha(p["seg_bg"], 0.72)
    q["seg_active"] = _alpha(p["seg_active"], 0.90)
    q["day_bg"] = _alpha(p["day_bg"], 0.78)
    q["track_bg"] = _alpha(p["track_bg"], 0.85)
    q["hero_bg"] = re.sub(r"#[0-9A-Fa-f]{6}", lambda m: _alpha(m.group(0), 0.88), p["hero_bg"])
    return q


def build_qss(p: dict[str, str], glass: bool = False) -> str:
    if glass:
        p = _glass(p)
    return f"""
    QWidget {{ font-family: "Microsoft YaHei UI", "Microsoft YaHei", sans-serif; }}
    #root {{
        background: transparent;
        border: none;
    }}
    QLabel {{ color: {p['text']}; background: transparent; }}
    #app_title {{ font-size: 15px; font-weight: 600; }}
    #app_sub {{ font-size: 11px; color: {p['text_dim']}; }}
    #card {{
        background: {p['card_bg']};
        border: 1px solid {p['card_border']};
        border-radius: 14px;
    }}
    #hero {{
        background: {p['hero_bg']};
        border: 1px solid {p['card_border']};
        border-radius: 16px;
    }}
    #countdown {{ font-size: 28px; font-weight: 700; color: {p['text']}; }}
    #hero_state {{ font-size: 11px; font-weight: 600; color: {ACCENT}; }}
    #hero_sub {{ font-size: 11px; color: {p['text_dim']}; }}
    #card_title {{ font-size: 12px; font-weight: 600; color: {p['text']}; }}
    #hint {{ font-size: 11px; color: {p['text_faint']}; }}
    #value {{ font-size: 13px; font-weight: 600; color: {ACCENT}; }}
    #mono {{ font-size: 12px; color: {p['text_dim']}; }}
    QTimeEdit {{
        background: {p['field_bg']};
        border: 1px solid {p['field_border']};
        border-radius: 9px;
        color: {p['text']};
        font-size: 18px;
        font-weight: 600;
        padding: 5px 8px;
        min-width: 84px;
    }}
    QTimeEdit::up-button, QTimeEdit::down-button {{
        width: 16px; border: none; background: transparent;
    }}
    QSlider::groove:horizontal {{
        height: 6px; background: {p['track_bg']}; border-radius: 3px;
    }}
    QSlider::sub-page:horizontal {{
        height: 6px; border-radius: 3px;
        background: qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 {ACCENT},stop:1 {ACCENT2});
    }}
    QSlider::handle:horizontal {{
        width: 16px; height: 16px; margin: -6px 0; border-radius: 8px;
        background: #FFFFFF; border: 2px solid {ACCENT};
    }}
    QPushButton {{ font-family: "Microsoft YaHei UI"; }}
    QPushButton#primary {{
        background: qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 {ACCENT},stop:1 {ACCENT2});
        color: #FFFFFF; border: none; border-radius: 11px;
        font-size: 13px; font-weight: 600; padding: 11px 0;
    }}
    QPushButton#primary:hover {{ background: #FF7FAE; }}
    QPushButton#ghost {{
        background: transparent;
        border: 1px solid {p['ghost_border']};
        border-radius: 9px;
        color: {p['text_dim']};
        font-size: 11px;
        padding: 6px 10px;
    }}
    QPushButton#ghost:hover {{ color: {p['text']}; border-color: {p['text_faint']}; }}
    QPushButton#link {{
        background: transparent; border: none; color: {ACCENT2};
        font-size: 11px; text-decoration: underline; padding: 0;
    }}
    QPushButton#winbtn {{
        background: transparent; border: none; color: {p['text_dim']};
        font-size: 14px; border-radius: 7px;
    }}
    QPushButton#winbtn:hover {{ background: {p['seg_active']}; color: {p['text']}; }}
    #seg_wrap {{ background: {p['seg_bg']}; border-radius: 10px; }}
    QPushButton#seg {{
        background: transparent; border: none; border-radius: 8px;
        color: {p['text_dim']}; font-size: 12px; padding: 6px 12px;
    }}
    QPushButton#seg:checked {{
        background: {p['seg_active']}; color: {p['text']}; font-weight: 600;
    }}
    QPushButton#day {{
        background: {p['day_bg']};
        border: 1px solid {p['day_border']};
        border-radius: 9px;
        color: {p['text_faint']};
        font-size: 11px;
        padding: 4px 0;
    }}
    QPushButton#day:checked {{
        background: qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 {ACCENT},stop:1 {ACCENT2});
        border: none; color: #FFFFFF; font-weight: 600;
    }}
    QLineEdit {{
        background: {p['field_bg']};
        border: 1px solid {p['field_border']};
        border-radius: 9px;
        color: {p['text']};
        font-size: 12px;
        padding: 7px 10px;
    }}
    QCheckBox {{ color: {p['text_dim']}; font-size: 11px; spacing: 6px; }}
    QCheckBox::indicator {{
        width: 14px; height: 14px; border-radius: 4px;
        border: 1px solid {p['field_border']}; background: {p['field_bg']};
    }}
    QCheckBox::indicator:checked {{ background: {ACCENT}; border: 1px solid {ACCENT}; }}
    QPushButton#chip {{
        background: transparent;
        border: 1px solid {p['ghost_border']};
        border-radius: 8px;
        color: {p['text_faint']};
        font-size: 11px;
        padding: 4px 9px;
    }}
    QPushButton#chip:checked {{
        border: 1px solid {ACCENT};
        color: {ACCENT};
        background: rgba(240, 102, 155, 0.10);
    }}
    QToolTip {{
        background: {p['card_bg']}; color: {p['text']};
        border: 1px solid {p['field_border']}; padding: 4px;
    }}
    QScrollArea#scroll {{ background: transparent; border: none; }}
    QScrollArea#scroll > QWidget > QWidget {{ background: transparent; }}
    QListWidget#queue {{
        background: {p['field_bg']};
        border: 1px solid {p['field_border']};
        border-radius: 10px;
        color: {p['text']};
        font-size: 12px;
        padding: 4px;
        outline: none;
    }}
    QListWidget#queue::item {{
        padding: 7px 9px;
        border-radius: 7px;
        color: {p['text_dim']};
    }}
    QListWidget#queue::item:selected {{
        background: {p['seg_active']};
        color: {p['text']};
    }}
    QDialog#sheet {{ background: {p['root_bg']}; }}
    QScrollBar:vertical {{
        width: 6px; background: transparent; margin: 2px 0;
    }}
    QScrollBar::handle:vertical {{
        background: rgba(140,140,150,0.35); border-radius: 3px; min-height: 30px;
    }}
    QScrollBar::handle:vertical:hover {{ background: rgba(140,140,150,0.55); }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
    """


class _NoWheelSlider(QSlider):
    """滑块不吃滚轮：不然鼠标滚一下就悄悄把音量改了。"""

    def wheelEvent(self, event) -> None:
        event.ignore()


class _NoWheelTimeEdit(QTimeEdit):
    """时间框同理，滚轮改时间太容易误触。"""

    def wheelEvent(self, event) -> None:
        event.ignore()


class _FetchWorker(QObject):
    done = Signal(object)
    failed = Signal(str)

    def fetch(self, playlist_id: str) -> None:
        try:
            self.done.emit(NeteaseClient().fetch(playlist_id))
        except SourceError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:  # pragma: no cover
            self.failed.emit(str(exc)[:80])


class ClickableLabel(QLabel):
    """可以点的文字。

    音乐来源卡片里「本地文件夹 3 首 · 默认顺序」这行灰字，看着像入口却点不动，
    用户十有八九就去点它而不是右边那个按钮。做成可点，两条路都能进播放列表。
    """

    clicked = Signal()

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setCursor(Qt.PointingHandCursor)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)


class PlaylistDialog(QDialog):
    """拖拽排序的播放列表。顺序存在 config 里，下次照样生效。"""

    def __init__(
        self,
        parent: QWidget,
        title: str,
        rows: list[tuple[str, str]],
        qss: str,
        hint: str = "拖动调整顺序，从上往下播",
    ) -> None:
        super().__init__(parent)
        self.setObjectName("sheet")
        self.setWindowTitle(title)
        # 主窗口是无边框窗，个别机器上对话框会被压在它下面，看着就像「点了没反应」
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.setStyleSheet(qss)
        self.resize(560, 460)
        self.setMinimumSize(420, 320)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 16, 18, 16)
        outer.setSpacing(10)

        head = QLabel(title)
        head.setObjectName("app_title")
        outer.addWidget(head)
        sub = QLabel(hint)
        sub.setObjectName("hint")
        outer.addWidget(sub)

        self.list = QListWidget()
        self.list.setObjectName("queue")
        self.list.setDragDropMode(QAbstractItemView.InternalMove)
        self.list.setDefaultDropAction(Qt.MoveAction)
        self.list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.list.setAlternatingRowColors(False)
        for key, text in rows:
            item = QListWidgetItem(text)
            item.setData(Qt.UserRole, key)
            item.setFlags(item.flags() | Qt.ItemIsDragEnabled)
            self.list.addItem(item)
        outer.addWidget(self.list, 1)

        tools = QHBoxLayout()
        tools.setSpacing(6)
        for text, func in (
            ("↑ 上移", lambda: self._move(-1)),
            ("↓ 下移", lambda: self._move(1)),
            ("置顶", lambda: self._to_edge(0)),
            ("置底", lambda: self._to_edge(-1)),
        ):
            btn = QPushButton(text)
            btn.setObjectName("ghost")
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(func)
            tools.addWidget(btn)
        tools.addStretch(1)
        reset = QPushButton("恢复默认")
        reset.setObjectName("ghost")
        reset.setCursor(Qt.PointingHandCursor)
        reset.setToolTip("按文件名 A→Z 重新排")
        reset.clicked.connect(self._reset)
        tools.addWidget(reset)
        outer.addLayout(tools)

        foot = QHBoxLayout()
        foot.setSpacing(8)
        self.count_label = QLabel(f"共 {len(rows)} 项")
        self.count_label.setObjectName("hint")
        foot.addWidget(self.count_label)
        foot.addStretch(1)
        cancel = QPushButton("取消")
        cancel.setObjectName("ghost")
        cancel.setCursor(Qt.PointingHandCursor)
        cancel.clicked.connect(self.reject)
        foot.addWidget(cancel)
        ok = QPushButton("保存顺序")
        ok.setObjectName("primary")
        ok.setCursor(Qt.PointingHandCursor)
        ok.setMinimumWidth(120)
        ok.clicked.connect(self.accept)
        foot.addWidget(ok)
        outer.addLayout(foot)

        self._natural = [key for key, _ in rows]
        self._texts = {key: text for key, text in rows}

    # ---------- 排序 ----------
    def _move(self, delta: int) -> None:
        if self.list.count() == 0:
            return
        # 没点选任何一行时按第一行算：以前直接 return，按钮看起来就是失灵
        row = self.list.currentRow()
        if row < 0:
            row = 0
        target = row + delta
        if not 0 <= target < self.list.count():
            return
        item = self.list.takeItem(row)
        self.list.insertItem(target, item)
        self.list.setCurrentRow(target)

    def _to_edge(self, which: int) -> None:
        if self.list.count() == 0:
            return
        # 同上：没选中行时把第一行当作操作对象
        row = self.list.currentRow()
        if row < 0:
            row = 0
        if which == -1:
            target = self.list.count() - 1
        else:
            target = 0
        if target == row:
            return
        item = self.list.takeItem(row)
        self.list.insertItem(target, item)
        self.list.setCurrentRow(target)

    def _reset(self) -> None:
        self.list.clear()
        # _natural 就是扫描出来的默认顺序（文件名 A→Z，在线歌单按歌单原序）
        for key in self._natural:
            item = QListWidgetItem(self._texts.get(key, key))
            item.setData(Qt.UserRole, key)
            item.setFlags(item.flags() | Qt.ItemIsDragEnabled)
            self.list.addItem(item)

    def order(self) -> list[str]:
        return [str(self.list.item(i).data(Qt.UserRole)) for i in range(self.list.count())]


class MainWindow(QWidget):
    def __init__(
        self,
        config: Config,
        volume: VolumeController,
        engine: PlaybackEngine,
        scheduler: AlarmScheduler,
    ) -> None:
        super().__init__()
        self.config_ = config
        self.volume = volume
        self.engine = engine
        self.scheduler = scheduler
        self._drag_offset: QPoint | None = None
        self._resize_edge = 0
        self._press_global: QPoint | None = None
        self._press_geom: QRect | None = None
        self._centered = False
        self._online_playlist: Playlist | None = None
        self._fetch_worker = _FetchWorker()
        self._fetch_worker.done.connect(self._on_playlist_ready)
        self._fetch_worker.failed.connect(self._on_playlist_failed)
        self._theme = str(config.get("theme", "dark"))
        self._bg_path = ""  # 实际用到的背景图，空就是内置那张
        self._bg = QPixmap()
        self._video_win: VideoWindow | None = None
        self._video_queue: PlayQueue | None = None  # 视频也走列表：播完一个接下一个
        self._session_volume: VolumeSnapshot | None = None
        self._cancel_wake = False
        # 手动试播的倒计时：到点自己收，不必盯着
        self._manual_end = 0.0
        self._manual_timer = QTimer(self)
        self._manual_timer.setSingleShot(True)
        self._manual_timer.timeout.connect(lambda: self.stop_wake(manual=True))
        self._manual_tick = QTimer(self)
        self._manual_tick.setInterval(1000)
        self._manual_tick.timeout.connect(self._tick_span)
        # 「测一下睡眠唤醒」用：睡过去时这个 timer 不走，醒来第一次跳秒数就能看出来
        self._sleep_probe_at: datetime | None = None
        self._last_tick_at: datetime | None = None
        self._probe_tick = QTimer(self)
        self._probe_tick.setInterval(1000)
        self._probe_tick.timeout.connect(self._watch_sleep_probe)
        self._probe_tick.start()
        self._update_url = ""
        self._checker = UpdateChecker(self)
        self._checker.result.connect(self._on_update_result)
        self._installer = UpdateInstaller(self)
        self._installer.progress.connect(self._on_update_progress)
        self._installer.stage.connect(self._on_update_stage)

        self.setWindowTitle("nosleep")
        self.setWindowFlags(Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        # 窗口能拖大拖小；最小尺寸按 16:9 思路定，再窄右边内容会被切掉
        self.setMinimumSize(480, 330)
        self.resize(*self._window_size())
        self.setMouseTracking(True)
        self._load_bg()
        self._build()
        self.apply_theme(self._theme)
        self._sync_from_config()

        self.engine.track_changed.connect(self._on_track_changed)
        self.engine.state_changed.connect(self._on_state_changed)
        self.engine.notice.connect(self._on_notice)

        self._clock = QTimer(self)
        self._clock.setInterval(500)
        self._clock.timeout.connect(self._refresh_status)
        self._clock.start()
        self._refresh_status()
        self.span_btn.setText(self._span_label(self._manual_span()))

    # ---------------- UI 构建 ----------------
    @staticmethod
    def _window_size() -> tuple[int, int]:
        """默认 16:9。屏幕装不下就整体缩小，比例不动。

        投影仪和白板基本是 16:9，默认就按这个开，省得每次都手动拉。
        """
        width, height = 1024, 576
        screen = QApplication.primaryScreen()
        if screen is not None:
            area = screen.availableGeometry()
            limit_w = max(420, area.width() - 40)
            limit_h = max(340, area.height() - 70)
            width = min(width, limit_w)
            height = min(int(round(width * 9 / 16)), limit_h)
            width = min(int(round(height * 16 / 9)), limit_w)
        return width, height

    def _build(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 14, 14, 14)
        outer.setSpacing(0)

        self.root = QWidget()
        self.root.setObjectName("root")
        outer.addWidget(self.root)

        root_layout = QVBoxLayout(self.root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)
        root_layout.addWidget(self._build_titlebar())

        content = QWidget()
        content.setObjectName("content")
        # 16:9 横屏时两列摆，到 1100 就停住居中，再宽会显得空
        content.setMaximumWidth(1100)
        self._content = content

        self._card_hero = self._build_hero()
        self._card_time = self._build_time_card()
        self._card_volume = self._build_volume_card()
        self._card_source = self._build_source_card()
        self._card_mode = self._build_mode_card()
        self._card_week = self._build_week_card()

        self._board = QHBoxLayout(content)
        self._board.setContentsMargins(16, 8, 16, 12)
        self._board.setSpacing(12)
        self._col_left = QVBoxLayout()
        self._col_left.setSpacing(8)
        self._col_right = QVBoxLayout()
        self._col_right.setSpacing(8)
        self._wide = None  # 还没摆过，第一次 resize 时按实际宽度决定
        self._relayout(False)

        holder = QWidget()
        holder_layout = QVBoxLayout(holder)
        holder_layout.setContentsMargins(0, 0, 0, 0)
        holder_layout.setSpacing(0)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addStretch(1)
        row.addWidget(content, 10)
        row.addStretch(1)
        # 上下也留松紧：内容比窗口矮时居中，比窗口高时正常滚动
        holder_layout.addStretch(1)
        holder_layout.addLayout(row)
        holder_layout.addStretch(1)

        scroll = QScrollArea()
        scroll.setObjectName("scroll")
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(holder)
        scroll.viewport().setAutoFillBackground(False)
        root_layout.addWidget(scroll, 1)

        # 主按钮固定在底部：16:9 的窗口矮，卡片可以滚，「立即试播」不能滚出去
        root_layout.addWidget(self._build_footer_strip())

    def _relayout(self, wide: bool) -> None:
        """宽屏两列（左：状态/时间/音量，右：曲库/方式/星期），窄屏一列。"""
        if wide == self._wide:
            return
        self._wide = wide
        while self._board.count():
            self._board.takeAt(0)
        for column in (self._col_left, self._col_right):
            while column.count():
                column.takeAt(0)

        left = [self._card_hero, self._card_time, self._card_volume]
        right = [self._card_source, self._card_mode, self._card_week]
        if wide:
            self._board.addLayout(self._col_left, 1)
            self._board.addLayout(self._col_right, 1)
            for widget in left:
                self._col_left.addWidget(widget)
            for widget in right:
                self._col_right.addWidget(widget)
            self._col_left.addStretch(1)
            self._col_right.addStretch(1)
        else:
            self._board.addLayout(self._col_left, 1)
            for widget in left + right:
                self._col_left.addWidget(widget)
            self._col_left.addStretch(1)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        # 布局还没搭好时（构造阶段 resize 就会发事件）先跳过
        if getattr(self, "_board", None) is None:
            return
        # 820 是两列能放下内容的下限，跨过去就换排版
        self._relayout(self.width() >= 820)
        # 太窄时不硬塞：副标题和博客链接先让位，窗口按钮才不会被挤叠
        narrow = self.width() < 560
        self.sub_label.setVisible(not narrow)
        self.blog_btn.setVisible(not narrow)

    def _build_footer_strip(self) -> QWidget:
        strip = QWidget()
        strip_layout = QHBoxLayout(strip)
        strip_layout.setContentsMargins(16, 6, 16, 14)
        strip_layout.setSpacing(0)
        foot = QWidget()
        foot.setMaximumWidth(720)
        foot.setLayout(self._build_footer())
        strip_layout.addStretch(1)
        strip_layout.addWidget(foot, 10)
        strip_layout.addStretch(1)
        return strip

    def _build_titlebar(self) -> QWidget:
        bar = QWidget()
        bar.setFixedHeight(46)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(16, 8, 10, 0)
        layout.setSpacing(6)

        icon_label = QLabel()
        icon_label.setPixmap(self._icon_pixmap(20))
        layout.addWidget(icon_label)

        title_box = QVBoxLayout()
        title_box.setSpacing(0)
        self.title_label = QLabel("nosleep")
        self.title_label.setObjectName("app_title")
        self.sub_label = QLabel(f"午休结束，把大家叫醒 · {AUTHOR}")
        self.sub_label.setObjectName("app_sub")
        # 窄窗时整条藏起来（见 resizeEvent），不靠压缩，否则宽窗会被挤成一截
        self.sub_label.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        title_box.addWidget(self.title_label)
        title_box.addWidget(self.sub_label)
        layout.addLayout(title_box)
        layout.addStretch(1)

        self.bg_btn = QPushButton("▤")
        self.bg_btn.setObjectName("winbtn")
        self.bg_btn.setFixedSize(24, 24)
        self.bg_btn.setCursor(Qt.PointingHandCursor)
        self.bg_btn.setToolTip("界面背景：换图 / 恢复默认")
        self.bg_btn.setFont(QFont("Segoe UI Symbol", 11))
        self.bg_btn.clicked.connect(self._show_bg_menu)
        layout.addWidget(self.bg_btn)

        self.theme_btn = QPushButton("☾")
        self.theme_btn.setObjectName("winbtn")
        self.theme_btn.setFixedSize(24, 24)
        self.theme_btn.setCursor(Qt.PointingHandCursor)
        self.theme_btn.setToolTip("切换深色 / 浅色")
        self.theme_btn.setFont(QFont("Segoe UI Symbol", 11))
        self.theme_btn.clicked.connect(self._toggle_theme)
        layout.addWidget(self.theme_btn)

        self.min_btn = QPushButton("—")
        self.min_btn.setObjectName("winbtn")
        self.min_btn.setFixedSize(26, 26)
        self.min_btn.setCursor(Qt.PointingHandCursor)
        self.min_btn.setToolTip("最小化到托盘")
        self.min_btn.clicked.connect(self.hide)
        layout.addWidget(self.min_btn)

        self.close_btn = QPushButton("✕")
        self.close_btn.setObjectName("winbtn")
        self.close_btn.setFixedSize(26, 26)
        self.close_btn.setCursor(Qt.PointingHandCursor)
        self.close_btn.setToolTip("收进托盘（在托盘菜单里可以退出）")
        self.close_btn.clicked.connect(self.hide)
        layout.addWidget(self.close_btn)

        self._titlebar = bar
        return bar

    def _icon_pixmap(self, size: int) -> QPixmap:
        path = resource_dir() / "assets" / "icon.png"
        pix = QPixmap(str(path))
        if pix.isNull():
            pix = QPixmap(size, size)
            pix.fill(QColor(ACCENT))
        return pix.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)

    def _build_hero(self) -> QWidget:
        hero = QFrame()
        hero.setObjectName("hero")
        layout = QVBoxLayout(hero)
        layout.setContentsMargins(14, 11, 14, 11)
        layout.setSpacing(1)

        top = QHBoxLayout()
        self.state_label = QLabel("已武装")
        self.state_label.setObjectName("hero_state")
        self.now_label = QLabel("")
        self.now_label.setObjectName("hero_sub")
        top.addWidget(self.state_label)
        top.addStretch(1)
        top.addWidget(self.now_label)
        layout.addLayout(top)

        self.countdown_label = QLabel("--:--:--")
        self.countdown_label.setObjectName("countdown")
        layout.addWidget(self.countdown_label)

        self.hero_sub = QLabel("")
        self.hero_sub.setObjectName("hero_sub")
        layout.addWidget(self.hero_sub)
        return hero

    def _card(self, title: str) -> tuple[QFrame, QVBoxLayout]:
        card = QFrame()
        card.setObjectName("card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 9, 12, 9)
        layout.setSpacing(5)
        if title:
            label = QLabel(title)
            label.setObjectName("card_title")
            layout.addWidget(label)
        return card, layout

    def _build_time_card(self) -> QWidget:
        card, layout = self._card("叫醒时间")
        row = QHBoxLayout()
        row.setSpacing(10)

        start_box = QVBoxLayout()
        start_box.setSpacing(2)
        start_hint = QLabel("开始")
        start_hint.setObjectName("hint")
        self.start_edit = _NoWheelTimeEdit()
        self.start_edit.setDisplayFormat("HH:mm")
        self.start_edit.setButtonSymbols(QTimeEdit.NoButtons)
        self.start_edit.setAlignment(Qt.AlignCenter)
        self.start_edit.timeChanged.connect(self._on_time_changed)
        start_box.addWidget(start_hint)
        start_box.addWidget(self.start_edit)

        end_box = QVBoxLayout()
        end_box.setSpacing(2)
        end_hint = QLabel("结束")
        end_hint.setObjectName("hint")
        self.end_edit = _NoWheelTimeEdit()
        self.end_edit.setDisplayFormat("HH:mm")
        self.end_edit.setButtonSymbols(QTimeEdit.NoButtons)
        self.end_edit.setAlignment(Qt.AlignCenter)
        self.end_edit.timeChanged.connect(self._on_time_changed)
        end_box.addWidget(end_hint)
        end_box.addWidget(self.end_edit)

        row.addLayout(start_box)
        arrow = QLabel("→")
        arrow.setObjectName("mono")
        row.addWidget(arrow, 0, Qt.AlignBottom)
        row.addLayout(end_box)
        row.addStretch(1)

        self.duration_label = QLabel("共 7 分钟")
        self.duration_label.setObjectName("hint")
        row.addWidget(self.duration_label, 0, Qt.AlignBottom)
        layout.addLayout(row)
        return card

    def _build_volume_card(self) -> QWidget:
        card, layout = self._card("")
        head = QHBoxLayout()
        title = QLabel("播放音量")
        title.setObjectName("card_title")
        self.volume_value = QLabel("100%")
        self.volume_value.setObjectName("value")
        head.addWidget(title)
        head.addStretch(1)
        head.addWidget(self.volume_value)
        layout.addLayout(head)

        self.volume_slider = _NoWheelSlider(Qt.Horizontal)
        self.volume_slider.setRange(10, 100)
        self.volume_slider.setSingleStep(1)
        self.volume_slider.setCursor(Qt.PointingHandCursor)
        self.volume_slider.valueChanged.connect(self._on_volume_changed)
        layout.addWidget(self.volume_slider)

        self.volume_hint = QLabel("")
        self.volume_hint.setObjectName("hint")
        layout.addWidget(self.volume_hint)
        return card

    def _build_source_card(self) -> QWidget:
        card, layout = self._card("")
        head = QHBoxLayout()
        title = QLabel("音乐来源")
        title.setObjectName("card_title")
        head.addWidget(title)
        head.addStretch(1)

        wrap = QWidget()
        wrap.setObjectName("seg_wrap")
        seg_layout = QHBoxLayout(wrap)
        seg_layout.setContentsMargins(3, 3, 3, 3)
        seg_layout.setSpacing(2)
        self.seg_group = QButtonGroup(self)
        self.seg_group.setExclusive(True)
        self.local_btn = QPushButton("本地文件夹")
        self.online_btn = QPushButton("网易云歌单")
        for btn in (self.local_btn, self.online_btn):
            btn.setObjectName("seg")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            self.seg_group.addButton(btn)
            seg_layout.addWidget(btn)
        self.local_btn.clicked.connect(lambda: self._set_source("local"))
        self.online_btn.clicked.connect(lambda: self._set_source("online"))
        head.addWidget(wrap)
        layout.addLayout(head)

        # 本地
        self.local_box = QWidget()
        local_layout = QVBoxLayout(self.local_box)
        local_layout.setContentsMargins(0, 0, 0, 0)
        local_layout.setSpacing(6)
        path_row = QHBoxLayout()
        self.path_label = QLabel("—")
        self.path_label.setObjectName("mono")
        self.pick_btn = QPushButton("选择文件夹")
        self.pick_btn.setObjectName("ghost")
        self.pick_btn.setCursor(Qt.PointingHandCursor)
        self.pick_btn.clicked.connect(self._pick_folder)
        path_row.addWidget(self.path_label, 1)
        path_row.addWidget(self.pick_btn)
        local_layout.addLayout(path_row)
        # 曲目数并进上面那行，省一行高度（16:9 的窗口矮，一行就是几十像素）
        self.local_count = QLabel("")
        self.local_count.setObjectName("hint")
        self.local_count.hide()
        local_layout.addWidget(self.local_count)
        layout.addWidget(self.local_box)

        # 在线
        self.online_box = QWidget()
        online_layout = QVBoxLayout(self.online_box)
        online_layout.setContentsMargins(0, 0, 0, 0)
        online_layout.setSpacing(6)
        id_row = QHBoxLayout()
        self.playlist_edit = QLineEdit()
        self.playlist_edit.setPlaceholderText("粘贴歌单 ID，纯数字，如 3778678")
        self.playlist_edit.editingFinished.connect(self._save_playlist_id)
        self.fetch_btn = QPushButton("读取")
        self.fetch_btn.setObjectName("ghost")
        self.fetch_btn.setCursor(Qt.PointingHandCursor)
        self.fetch_btn.clicked.connect(self._load_playlist)
        id_row.addWidget(self.playlist_edit, 1)
        id_row.addWidget(self.fetch_btn)
        online_layout.addLayout(id_row)
        self.online_status = QLabel("接口拿不到时会自动回退本地文件夹")
        self.online_status.setObjectName("hint")
        self.online_status.setWordWrap(True)
        # 平时不占行高（1024×576 下在线模式右列本来就比左边高一行），
        # 只有读取中/读取结果这种临时消息才展开，看完不影响布局
        self.online_status.hide()
        self.playlist_edit.setToolTip("接口拿不到时会自动回退本地文件夹")
        online_layout.addWidget(self.online_status)
        layout.addWidget(self.online_box)

        # 两个来源共用一个播放列表入口：顺序拖出来就按这个播放
        list_row = QHBoxLayout()
        list_row.setSpacing(6)
        self.list_summary = ClickableLabel("")
        self.list_summary.setObjectName("hint")
        self.list_summary.setWordWrap(True)
        self.list_summary.clicked.connect(self._open_music_list)
        self.list_btn = QPushButton("播放列表…")
        self.list_btn.setObjectName("ghost")
        self.list_btn.setCursor(Qt.PointingHandCursor)
        self.list_btn.setToolTip("拖拽调整播放顺序，保存后下次照样生效")
        self.list_btn.clicked.connect(self._open_music_list)
        list_row.addWidget(self.list_summary, 1)
        list_row.addWidget(self.list_btn)
        layout.addLayout(list_row)
        return card

    def _build_mode_card(self) -> QWidget:
        card, layout = self._card("")
        head = QHBoxLayout()
        title = QLabel("叫醒方式")
        title.setObjectName("card_title")
        self.mode_hint = QLabel("")
        self.mode_hint.setObjectName("hint")
        head.addWidget(title)
        head.addStretch(1)
        head.addWidget(self.mode_hint)
        layout.addLayout(head)

        wrap = QWidget()
        wrap.setObjectName("seg_wrap")
        seg = QHBoxLayout(wrap)
        seg.setContentsMargins(3, 3, 3, 3)
        seg.setSpacing(2)
        self.mode_group = QButtonGroup(self)
        self.mode_group.setExclusive(True)
        self.music_btn = QPushButton("只放音乐")
        self.video_btn = QPushButton("只放视频")
        for btn in (self.music_btn, self.video_btn):
            btn.setObjectName("seg")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            self.mode_group.addButton(btn)
            seg.addWidget(btn)
        self.music_btn.clicked.connect(lambda: self._set_mode("music"))
        self.video_btn.clicked.connect(lambda: self._set_mode("video"))
        layout.addWidget(wrap)

        play_row = QHBoxLayout()
        play_row.setSpacing(8)
        play_title = QLabel("播法")
        play_title.setObjectName("hint")
        play_row.addWidget(play_title)
        play_wrap = QWidget()
        play_wrap.setObjectName("seg_wrap")
        play_layout = QHBoxLayout(play_wrap)
        play_layout.setContentsMargins(3, 3, 3, 3)
        play_layout.setSpacing(2)
        self.play_group = QButtonGroup(self)
        self.play_group.setExclusive(True)
        self.play_btns: dict[str, QPushButton] = {}
        for mode in MODES:
            btn = QPushButton(MODE_LABELS[mode])
            btn.setObjectName("seg")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setToolTip(MODE_HINTS[mode])
            btn.clicked.connect(lambda _=False, m=mode: self._set_play_mode(m))
            self.play_group.addButton(btn)
            play_layout.addWidget(btn)
            self.play_btns[mode] = btn
        play_row.addWidget(play_wrap)
        play_row.addStretch(1)
        layout.addLayout(play_row)

        self.video_row = QWidget()
        video_layout = QHBoxLayout(self.video_row)
        video_layout.setContentsMargins(0, 0, 0, 0)
        video_layout.setSpacing(6)
        self.video_label = QLabel("未选视频")
        self.video_label.setObjectName("mono")
        self.video_folder_btn = QPushButton("文件夹")
        self.video_folder_btn.setObjectName("ghost")
        self.video_folder_btn.setCursor(Qt.PointingHandCursor)
        self.video_folder_btn.setToolTip("打开视频文件夹")
        self.video_folder_btn.clicked.connect(self._open_video_folder)
        self.video_list_btn = QPushButton("列表…")
        self.video_list_btn.setObjectName("ghost")
        self.video_list_btn.setCursor(Qt.PointingHandCursor)
        self.video_list_btn.setToolTip("调整视频播放顺序")
        self.video_list_btn.clicked.connect(self._open_video_list)
        self.video_pick_btn = QPushButton("选视频")
        self.video_pick_btn.setObjectName("ghost")
        self.video_pick_btn.setCursor(Qt.PointingHandCursor)
        self.video_pick_btn.clicked.connect(self._pick_video)
        video_layout.addWidget(self.video_label, 1)
        video_layout.addWidget(self.video_list_btn)
        video_layout.addWidget(self.video_folder_btn)
        video_layout.addWidget(self.video_pick_btn)
        layout.addWidget(self.video_row)
        return card

    def _build_week_card(self) -> QWidget:
        card, layout = self._card("")
        head = QHBoxLayout()
        title = QLabel("哪几天响")
        title.setObjectName("card_title")
        self.skip_label = QLabel("")
        self.skip_label.setObjectName("hint")
        head.addWidget(title)
        head.addStretch(1)
        head.addWidget(self.skip_label)
        layout.addLayout(head)

        row = QHBoxLayout()
        row.setSpacing(6)
        self.day_buttons: list[QPushButton] = []
        for index, label in enumerate(WEEK_LABELS):
            btn = QPushButton(label)
            btn.setObjectName("day")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(self._on_day_toggled)
            row.addWidget(btn)
            self.day_buttons.append(btn)
        layout.addLayout(row)
        return card

    def _build_footer(self) -> QVBoxLayout:
        footer = QVBoxLayout()
        footer.setSpacing(8)

        self.action_btn = QPushButton("立即试播")
        self.action_btn.setObjectName("primary")
        self.action_btn.setCursor(Qt.PointingHandCursor)
        self.action_btn.clicked.connect(self._on_action)

        # 「这次放多久」：放左边一个短按钮，点开选时长，选择会记住
        self.span_btn = QPushButton("1 分钟")
        self.span_btn.setObjectName("ghost")
        self.span_btn.setCursor(Qt.PointingHandCursor)
        self.span_btn.setFixedWidth(78)
        self.span_btn.setToolTip("点这里改「立即试播」放多久，选一次会记住")
        self.span_btn.clicked.connect(self._pick_span)

        play_row = QHBoxLayout()
        play_row.setSpacing(8)
        play_row.addWidget(self.span_btn)
        play_row.addWidget(self.action_btn, 1)
        footer.addLayout(play_row)

        row = QHBoxLayout()
        self.autostart_check = QPushButton("开机自启")
        self.autostart_check.setObjectName("chip")
        self.autostart_check.setCheckable(True)
        self.autostart_check.setCursor(Qt.PointingHandCursor)
        self.autostart_check.setToolTip("登录 Windows 后自动在托盘里待命")
        self.autostart_check.toggled.connect(self._on_autostart_toggled)
        row.addWidget(self.autostart_check)

        self.sleep_wake_check = QPushButton("睡眠也响")
        self.sleep_wake_check.setObjectName("chip")
        self.sleep_wake_check.setCheckable(True)
        self.sleep_wake_check.setCursor(Qt.PointingHandCursor)
        self.sleep_wake_check.setToolTip("允许电脑中午照常休眠，到点由系统自己醒来（提前 2 分钟醒，留给声卡恢复）")
        self.sleep_wake_check.toggled.connect(self._on_sleep_wake_toggled)
        row.addWidget(self.sleep_wake_check)

        # 「睡眠也响」到底有没有用，光看开关看不出来，给一个当场能验的按钮
        self.wake_test_btn = QPushButton("测一下")
        self.wake_test_btn.setObjectName("ghost")
        self.wake_test_btn.setCursor(Qt.PointingHandCursor)
        self.wake_test_btn.setToolTip("让电脑当场睡 20 秒，看它能不能自己醒过来（会先弹确认）")
        self.wake_test_btn.clicked.connect(self._test_sleep_wake)
        row.addWidget(self.wake_test_btn)

        self.guard_label = QLabel("")
        self.guard_label.setObjectName("hint")
        row.addWidget(self.guard_label)
        row.addStretch(1)

        self.update_btn = QPushButton(f"v{__version__}")
        self.update_btn.setObjectName("link")
        self.update_btn.setCursor(Qt.PointingHandCursor)
        self.update_btn.setToolTip("检查更新")
        self.update_btn.clicked.connect(self._on_update_clicked)
        row.addWidget(self.update_btn)
        row.addSpacing(6)

        self.blog_btn = QPushButton("博客 ↗")
        self.blog_btn.setObjectName("link")
        self.blog_btn.setCursor(Qt.PointingHandCursor)
        self.blog_btn.setToolTip(BLOG_URL)
        self.blog_btn.clicked.connect(self._open_blog)
        row.addWidget(self.blog_btn)

        self.folder_btn = QPushButton("音乐文件夹")
        self.folder_btn.setObjectName("link")
        self.folder_btn.setCursor(Qt.PointingHandCursor)
        self.folder_btn.clicked.connect(self._open_music_folder)
        row.addWidget(self.folder_btn)
        footer.addLayout(row)
        return footer

    # ---------------- 主题 ----------------
    def apply_theme(self, name: str) -> None:
        self._theme = "light" if name == "light" else "dark"
        self.config_.set("theme", self._theme)
        self.config_.save()
        self.setStyleSheet(build_qss(PALETTES[self._theme], glass=not self._bg.isNull()))
        self.theme_btn.setText("☀" if self._theme == "dark" else "☾")
        self.update()

    # ---------------- 背景图 ----------------
    def _load_bg(self) -> None:
        raw = str(self.config_.get("bg_image") or "").strip()
        candidate = Path(raw) if raw else None
        # 注意空字符串会变成 "." 这个存在的目录，必须先判断非空
        if candidate is None or not candidate.exists():
            candidate = resource_dir() / "assets" / "bg-default.jpg"
        self._bg = QPixmap(str(candidate)) if candidate.exists() else QPixmap()
        self._bg_path = str(candidate) if not self._bg.isNull() else ""
        self.update()

    def _show_bg_menu(self) -> None:
        menu = QMenu(self)
        menu.addAction("换一张背景图…", self._pick_bg)
        menu.addAction("恢复默认背景", self._reset_bg)
        target = self.bg_btn.mapToGlobal(self.bg_btn.rect().bottomLeft())
        menu.exec(target)

    def _pick_bg(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "选择背景图片", str(Path.home()), "图片 (*.png *.jpg *.jpeg *.webp *.bmp)"
        )
        if not path:
            return
        # 复制一份到自己的目录，原图被挪走也不会变成白板
        target = appdata_dir() / f"bg{Path(path).suffix.lower()}"
        try:
            shutil.copyfile(path, target)
        except OSError:
            target = Path(path)
        self.config_.set("bg_image", str(target))
        self.config_.save()
        self._load_bg()
        if self._bg.isNull():
            # 有些图（比如 AVIF 改后缀）Qt 根本解不出来，别让人以为换成功了
            self.config_.set("bg_image", "")
            self.config_.save()
            self._load_bg()
            QMessageBox.warning(self, "这张图读不了", "换 png / jpg 试试，这个格式 Qt 解不出来。")
        self.apply_theme(self._theme)

    def _reset_bg(self) -> None:
        self.config_.set("bg_image", "")
        self.config_.save()
        self._load_bg()
        self.apply_theme(self._theme)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        box = self.root.geometry()
        path = QPainterPath()
        path.addRoundedRect(box, 20, 20)
        painter.setClipPath(path)
        p = PALETTES[self._theme]
        painter.fillRect(box, QColor(p["root_bg"]))
        if not self._bg.isNull():
            # 竖长窗口塞横图，硬裁只会剩中间一条，所以压到 62% 高度、底边渐隐；
            # 16:9 横窗口本来就吃得下整张，直接按宽度铺满，别糟蹋图
            pic = self._bg.scaledToWidth(box.width(), Qt.SmoothTransformation)
            tall = box.width() < box.height() * 1.3
            limit = int(box.height() * 0.62)
            if tall and pic.height() > limit:
                pic = pic.scaledToHeight(limit, Qt.SmoothTransformation)
            x = box.left() + (box.width() - pic.width()) // 2
            y = box.top()
            painter.drawPixmap(x, y, pic)
            # 标题压在图上会看不清，顶部压一层同色渐变当“字幕底”
            scrim = QLinearGradient(0, box.top(), 0, box.top() + 120)
            scrim.setColorAt(0.0, _color(_alpha(p["root_bg"], 0.88)))
            scrim.setColorAt(1.0, _color(_alpha(p["root_bg"], 0.0)))
            painter.fillRect(QRectF(box.left(), box.top(), box.width(), 120), scrim)
            fade_from = y + int(pic.height() * 0.12)
            fade = QLinearGradient(0, fade_from, 0, y + pic.height())
            fade.setColorAt(0.0, _color(_alpha(p["root_bg"], 0.0)))
            fade.setColorAt(1.0, _color(_alpha(p["root_bg"], 1.0)))
            painter.fillRect(
                QRectF(box.left(), fade_from, box.width(), y + pic.height() - fade_from), fade
            )
            # 底部压一层，footer 的小字和版本号压在图上才看得清
            foot_from = box.bottom() - 90
            foot = QLinearGradient(0, foot_from, 0, box.bottom())
            foot.setColorAt(0.0, _color(_alpha(p["root_bg"], 0.0)))
            foot.setColorAt(1.0, _color(_alpha(p["root_bg"], 0.94)))
            painter.fillRect(QRectF(box.left(), foot_from, box.width(), 90), foot)
        painter.setClipping(False)
        painter.setPen(_color(p["root_border"]))
        painter.drawRoundedRect(box.adjusted(1, 1, -1, -1), 20, 20)

    def _toggle_theme(self) -> None:
        self.apply_theme("light" if self._theme == "dark" else "dark")
        self._refresh_status()

    # ---------------- 配置同步 ----------------
    def _sync_from_config(self) -> None:
        sh, sm = str(self.config_.get("start_time")).split(":")[:2]
        eh, em = str(self.config_.get("end_time")).split(":")[:2]
        self.start_edit.blockSignals(True)
        self.end_edit.blockSignals(True)
        self.start_edit.setTime(QTime(int(sh), int(sm)))
        self.end_edit.setTime(QTime(int(eh), int(em)))
        self.start_edit.blockSignals(False)
        self.end_edit.blockSignals(False)

        self.volume_slider.blockSignals(True)
        self.volume_slider.setValue(int(self.config_.get("play_volume", 100)))
        self.volume_slider.blockSignals(False)
        self.volume_value.setText(f"{self.volume_slider.value()}%")

        weekdays = set(int(d) for d in self.config_.get("weekdays", [0, 1, 2, 3, 4]))
        for index, btn in enumerate(self.day_buttons):
            btn.blockSignals(True)
            btn.setChecked(index in weekdays)
            btn.blockSignals(False)

        self.autostart_check.blockSignals(True)
        self.autostart_check.setChecked(bool(self.config_.get("autostart", True)))
        self.autostart_check.blockSignals(False)
        self._update_autostart_text()

        self.sleep_wake_check.blockSignals(True)
        self.sleep_wake_check.setChecked(bool(self.config_.get("wake_from_sleep", True)))
        self.sleep_wake_check.blockSignals(False)
        self._update_sleep_wake_text()

        self.playlist_edit.setText(str(self.config_.get("playlist_id", "")))
        self._set_source(str(self.config_.get("source", "local")), persist=False)
        self._refresh_local_info()
        self._update_duration()

        self._set_mode(str(self.config_.get("wake_mode", "music")), persist=False)
        self._refresh_mode_texts()
        self._set_play_mode(str(self.config_.get("play_mode", "sequence")), persist=False)

    def _update_duration(self) -> None:
        start = self.start_edit.time()
        end = self.end_edit.time()
        start_min = start.hour() * 60 + start.minute()
        end_min = end.hour() * 60 + end.minute()
        if end_min <= start_min:
            end_min += 24 * 60
        self.duration_label.setText(f"共 {end_min - start_min} 分钟")

    def _on_time_changed(self) -> None:
        self.config_.set("start_time", self.start_edit.time().toString("HH:mm"))
        self.config_.set("end_time", self.end_edit.time().toString("HH:mm"))
        self.config_.save()
        self._update_duration()
        self._refresh_status()

    def _on_volume_changed(self, value: int) -> None:
        self.config_.set("play_volume", int(value))
        self.config_.save()
        self.volume_value.setText(f"{value}%")

    def _on_day_toggled(self) -> None:
        days = [i for i, btn in enumerate(self.day_buttons) if btn.isChecked()]
        self.config_.set("weekdays", days)
        self.config_.save()
        self._refresh_status()

    def _on_autostart_toggled(self, checked: bool) -> None:
        from . import autostart

        self._update_autostart_text()
        self.config_.set("autostart", bool(checked))
        self.config_.save()
        ok = autostart.set_enabled(checked)
        if checked and not ok:
            self._toast("开机自启设置失败，可能被安全软件拦了")

    def _update_autostart_text(self) -> None:
        self.autostart_check.setText("开机自启 ✓" if self.autostart_check.isChecked() else "开机自启")

    def _on_sleep_wake_toggled(self, checked: bool) -> None:
        self._update_sleep_wake_text()
        self.config_.set("wake_from_sleep", bool(checked))
        self.config_.save()
        # 定时器由 scheduler 每 500ms 对一次，这里只给用户一个即时反馈
        if checked:
            self._toast("到点会自己醒：提前 2 分钟唤醒，再响")
        else:
            self._toast("已关闭：电脑睡着后不会自己醒")

    def _update_sleep_wake_text(self) -> None:
        self.sleep_wake_check.setText("睡眠也响 ✓" if self.sleep_wake_check.isChecked() else "睡眠也响")

    def _test_sleep_wake(self) -> None:
        """当场验一次：排一个 25 秒后的唤醒任务，然后让电脑真睡下去。

        睡眠期间这个进程是挂起的，QTimer 也不走；醒来后定时器继续，第一次
        timeout 会发现「距上次 tick 过了好几秒」，这就是真睡过的证据。
        """
        if not bool(self.config_.get("wake_from_sleep", True)):
            self._toast("先把「睡眠也响」打开再测")
            return
        task = getattr(self.scheduler, "_task", None)
        if task is None or not getattr(task, "available", False):
            self._toast("这台电脑没有可用的计划任务接口，测不了")
            return
        answer = QMessageBox.question(
            self,
            "测一下睡眠唤醒",
            "屏幕会马上黑掉，电脑睡 20 秒后自己醒过来。\n\n"
            "这 20 秒里别动鼠标、别按键（按键也算唤醒，就看不出是不是自己醒的了）。\n"
            "万一没醒，按一下空格或电源键就回来，不会有损失。\n\n现在开始？",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        )
        if answer != QMessageBox.Yes:
            return
        ok, error = task.probe(26)
        if not ok:
            self._toast(f"唤醒任务没排上：{error}")
            return
        self._toast("3 秒后进入睡眠…")
        QTimer.singleShot(3000, self._fall_asleep)

    def _fall_asleep(self) -> None:
        from .wake import suspend_system

        self._sleep_probe_at = datetime.now()
        self._last_tick_at = datetime.now()
        if suspend_system():
            self._toast("睡了，等着自己醒…")
            return
        # S0 待机的机器常不让程序主动睡（SetSuspendState 返回「不支持」），
        # 那就把验证窗口拉长，让用户自己合盖 / 开始菜单 → 睡眠，我这边盯着
        task = getattr(self.scheduler, "_task", None)
        if task is not None:
            task.probe(150)
        self._toast("系统不让程序主动睡：请合盖或点开始菜单→睡眠，我在这儿等你 2 分钟")

    def _watch_sleep_probe(self) -> None:
        """每秒看一眼：如果两次 tick 之间跳了好几秒，说明机器真的睡过又醒了。"""
        now = datetime.now()
        gap = (now - self._last_tick_at).total_seconds() if self._last_tick_at else 0.0
        self._last_tick_at = now
        if self._sleep_probe_at is None:
            return
        if gap > 3:
            slept = int((now - self._sleep_probe_at).total_seconds())
            self._sleep_probe_at = None
            self._toast(f"自己醒了 ✓（睡了 {slept} 秒，定时器生效）")
        elif (now - self._sleep_probe_at).total_seconds() > 180:
            self._sleep_probe_at = None
            self._toast("一直没等到睡眠，这次测试作废（我没收到睡觉的消息）")

    def _set_source(self, source: str, persist: bool = True) -> None:
        source = "online" if source == "online" else "local"
        if persist:
            self.config_.set("source", source)
            self.config_.save()
        self.local_btn.setChecked(source == "local")
        self.online_btn.setChecked(source == "online")
        self.local_box.setVisible(source == "local")
        self.online_box.setVisible(source == "online")
        self._refresh_list_summary()

    def _pick_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "选择音乐文件夹", str(self.config_.get("music_dir")))
        if folder:
            self.config_.set("music_dir", folder)
            self.config_.save()
            self._refresh_local_info()

    def _refresh_local_info(self) -> None:
        folder = Path(str(self.config_.get("music_dir") or default_music_dir()))
        playlist = scan_local(folder)
        cache = cache_size_mb()
        self.path_label.setText(f"{folder.name or folder} · {len(playlist.tracks)} 首")
        self.path_label.setToolTip(f"{folder}\n在线缓存 {cache} MB")
        self.local_count.setText(f"{len(playlist.tracks)} 首可播放 · {cache} MB 在线缓存")
        self._refresh_list_summary()

    def _save_playlist_id(self) -> None:
        text = "".join(ch for ch in self.playlist_edit.text() if ch.isdigit())
        self.playlist_edit.setText(text)
        self.config_.set("playlist_id", text)
        self.config_.save()

    def _load_playlist(self) -> None:
        self._save_playlist_id()
        pid = self.playlist_edit.text()
        if not pid:
            self._set_online_status("先填一个歌单 ID")
            return
        self.fetch_btn.setEnabled(False)
        self._set_online_status("正在读取歌单…")
        threading.Thread(target=self._fetch_worker.fetch, args=(pid,), daemon=True).start()

    def _set_online_status(self, text: str) -> None:
        """在线来源的临时状态：平时这行是藏起来的，有话说才展开。"""
        self.online_status.setText(text)
        self.online_status.show()

    def _on_playlist_ready(self, playlist: Playlist) -> None:
        self._online_playlist = playlist
        self.fetch_btn.setEnabled(True)
        self._set_online_status(f"已读取《{playlist.name}》共 {len(playlist.tracks)} 首")
        self._refresh_list_summary()

    def _on_playlist_failed(self, message: str) -> None:
        self.fetch_btn.setEnabled(True)
        self._set_online_status(f"读取失败：{message}（会自动用本地文件夹）")

    # ---------------- 行为 ----------------
    def _playlist(self) -> Playlist:
        """当前音源 + 用户拖出来的顺序。"""
        return self._ordered(self._raw_playlist())

    def _raw_playlist(self) -> Playlist:
        if str(self.config_.get("source")) == "online":
            pid = str(self.config_.get("playlist_id", ""))
            if self._online_playlist and pid and self._online_playlist.name:
                return self._online_playlist
            if pid:
                try:
                    self._online_playlist = NeteaseClient().fetch(pid)
                    return self._online_playlist
                except SourceError:
                    pass
        return scan_local(str(self.config_.get("music_dir") or default_music_dir()))

    def _ordered(self, playlist: Playlist) -> Playlist:
        """把保存的顺序套到刚扫出来的曲目上；没排过的排后面。"""
        order = list(self.config_.get("music_order") or [])
        if not order:
            return playlist
        tracks = sort_by_saved(playlist.tracks, order, key=lambda t: t.key)
        return Playlist(name=playlist.name, tracks=tracks, source=playlist.source)

    def _refresh_list_summary(self) -> None:
        name = "在线歌单" if str(self.config_.get("source")) == "online" else "本地文件夹"
        order = list(self.config_.get("music_order") or [])
        total = len(self._raw_playlist().tracks)
        if order:
            self.list_summary.setText(f"{name} {total} 首 · 已自定义顺序 ▸")
        else:
            self.list_summary.setText(f"{name} {total} 首 · 默认顺序 ▸")
        self.list_summary.setToolTip("点这行或右边的「播放列表…」都能打开排序窗口")

    def _open_music_list(self) -> None:
        from .video import log as trace

        playlist = self._raw_playlist()
        trace(f"打开音乐播放列表：来源={playlist.name} 曲目={len(playlist.tracks)}")
        if not playlist.tracks:
            self._toast("这个来源里还没有能播的曲目")
            return
        ordered = self._ordered(playlist)
        rows = [(track.key, track.display) for track in ordered.tracks]
        if len(rows) < 2:
            self._toast("曲库只有 1 首，先往 music 文件夹多放几首再排序")
        dialog = PlaylistDialog(
            self,
            f"音乐播放列表 · {playlist.name}",
            rows,
            build_qss(PALETTES[self._theme]),
            "拖动调整顺序，叫醒时从上往下放",
        )
        result = dialog.exec()
        trace(f"音乐播放列表关闭：accepted={result == QDialog.Accepted} 条目={len(rows)}")
        if result == QDialog.Accepted:
            self.config_.set("music_order", dialog.order())
            self.config_.save()
            self._refresh_list_summary()
            self._toast("音乐播放顺序已保存")

    def _open_video_list(self) -> None:
        from .video import log as trace

        files = self._video_files()
        trace(f"打开视频播放列表：{len(files)} 个")
        if not files:
            self._toast("视频文件夹里还没有视频")
            return
        rows = [(path.name, path.name) for path in files]
        dialog = PlaylistDialog(
            self,
            "视频播放列表",
            rows,
            build_qss(PALETTES[self._theme]),
            "拖动调整顺序，一个放完接着下一个",
        )
        result = dialog.exec()
        trace(f"视频播放列表关闭：accepted={result == QDialog.Accepted} 条目={len(rows)}")
        if result == QDialog.Accepted:
            self.config_.set("video_order", dialog.order())
            self.config_.save()
            self._refresh_mode_texts()
            self._toast("视频播放顺序已保存")

    # ---------------- 试播时长 ----------------
    def _manual_span(self) -> int:
        return max(0, int(self.config_.get("manual_seconds", 0) or 0))

    @staticmethod
    def _span_label(seconds: int) -> str:
        for value, text in MANUAL_SPANS:
            if value == seconds:
                return text
        return f"{seconds} 秒"

    def _pick_span(self) -> None:
        if self.engine.running or self._video_win is not None:
            self._toast("正在放，等这次结束再改")
            return
        menu = QMenu(self)
        current = self._manual_span()
        for value, text in MANUAL_SPANS:
            action = menu.addAction(text)
            action.setCheckable(True)
            action.setChecked(value == current)
            action.triggered.connect(lambda _=False, v=value: self._set_span(v))
        # 往上弹：按钮贴着窗口底边，往下弹会被屏幕或任务栏切掉
        menu.exec(self.span_btn.mapToGlobal(QPoint(0, -menu.sizeHint().height() - 6)))

    def _set_span(self, seconds: int) -> None:
        self.config_.set("manual_seconds", seconds)
        self.config_.save()
        self.span_btn.setText(self._span_label(seconds))
        if seconds:
            self._toast(f"「立即试播」将放 {self._span_label(seconds)}，到点自己停")
        else:
            self._toast("「立即试播」不再单独计时，按叫醒窗口或整轮走完")

    def _tick_span(self) -> None:
        left = max(0, int(self._manual_end - time.monotonic()))
        self.span_btn.setText(f"剩 {left}s")

    def _on_action(self) -> None:
        if self.engine.running or self._video_win is not None or self._video_queue is not None:
            self.stop_wake(manual=True)
            return
        self.start_wake()

    # ---------------- 叫醒流程（视频 / 音乐） ----------------
    def start_wake(self, manual: bool = True) -> None:
        if self.engine.running or self._video_win is not None or self._video_queue is not None:
            return
        self._cancel_wake = False
        if manual:
            span = self._manual_span()
            if span > 0:
                # 手动试播自己计时；到点由 _manual_timer 收，不必盯屏幕
                self._manual_end = time.monotonic() + span
                self._manual_timer.start(span * 1000)
                self._manual_tick.start()
        mode = str(self.config_.get("wake_mode", "music"))
        videos = self._video_files() if mode == "video" else []
        from .video import log as video_log

        video_log(f"触发叫醒 mode={mode} videos={[v.name for v in videos]}")
        if mode == "video" and not videos:
            self._on_notice("没找到视频，这次放音乐")
        playlist = None if videos else self._playlist()
        if not videos and (playlist is None or not playlist.tracks):
            self._toast("音乐文件夹是空的，先放几首歌进去")
            return

        self._session_volume = self.engine.prepare_volume(int(self.config_.get("play_volume", 100)))

        if videos:
            self._start_video_session(videos)
        elif playlist is not None:
            self._start_music(playlist)

    def _start_video_session(self, videos: list[Path]) -> None:
        """视频也按列表走：一个放完接下一个，直到叫醒时间结束。"""
        self._video_queue = PlayQueue(videos, normalize_mode(self.config_.get("play_mode")))
        self._play_next_video()

    def _play_next_video(self) -> None:
        path = self._video_queue.next() if self._video_queue is not None else None
        if path is None:
            self._video_queue = None
            self._restore_session()
            return
        self._start_video(path)

    def _start_video(self, video_path: Path) -> None:
        from .video import log as video_log

        label = self._video_queue.label() if self._video_queue is not None else ""
        video_log(f"开始叫醒（视频）{video_path.name} {label}")
        self._video_win = VideoWindow(video_path)
        self._video_win.finished.connect(self._after_video)
        self._video_win.failed.connect(self._on_video_failed)
        self._video_win.start()
        self.state_label.setText("正在叫醒 · 视频")
        self.action_btn.setText("停止")
        self.hero_sub.setText(f"正在放 {video_path.name}  {label}")

    def _drop_video_win(self) -> None:
        if self._video_win is not None:
            try:
                self._video_win.deleteLater()
            except RuntimeError:
                pass
            self._video_win = None

    def _on_video_failed(self, reason: str) -> None:
        """视频放不出来就退回放音乐，总比到点一片安静强。"""
        from .video import log as video_log

        video_log(f"视频失败，回退音乐：{reason}")
        self._drop_video_win()
        self._video_queue = None
        playlist = self._playlist()
        if playlist.tracks:
            self._on_notice(f"视频放不出来（{reason}），改放音乐")
            self._start_music(playlist)
        else:
            self._toast("视频放不出来，音乐文件夹也是空的")
            self._restore_session()

    def _after_video(self, natural: bool) -> None:
        """一个视频结束了：自然放完就接下一个（叫醒还没到时），被跳过就收工。"""
        from .video import log as video_log

        self._drop_video_win()
        if self._cancel_wake or not natural:
            self._video_queue = None
            self._restore_session()
            return
        if self._video_queue is None:
            self._restore_session()
            return

        started, end = self.scheduler.window()
        in_window = started <= datetime.now() < end
        last_one = self._video_queue.at_round_end
        # 自动叫醒时窗口有几分钟，一直播到点；手动试播看倒计时还没到就继续轮，
        # 倒计时走完（或没设时长）就播完这一轮收手
        if in_window or self._manual_timer.isActive() or not last_one:
            video_log(f"接下一个视频（窗口内={in_window} 本轮最后一项={last_one}）")
            self._play_next_video()
            return
        video_log("视频列表播完一轮，结束")
        self._video_queue = None
        self._restore_session()

    def _start_music(self, playlist: Playlist) -> None:
        from .video import log as video_log

        video_log(f"开始叫醒（音乐）{len(playlist.tracks)} 首")
        if not playlist.tracks:
            self._restore_session()
            return
        snapshot = self._session_volume
        self._session_volume = None  # 交给播放引擎还原
        self.engine.start(
            playlist,
            int(self.config_.get("play_volume", 100)),
            float(self.config_.get("fade_seconds", 2.0)),
            snapshot=snapshot,
        )

    def stop_wake(self, manual: bool = False) -> None:
        from .video import log as video_log

        video_log(f"结束叫醒 manual={manual}")
        self._cancel_wake = True
        self._manual_timer.stop()
        self._manual_tick.stop()
        self.span_btn.setText(self._span_label(self._manual_span()))
        self._video_queue = None
        if self._video_win is not None:
            self._video_win.skip()
        if self.engine.running:
            self.engine.stop(float(self.config_.get("fade_seconds", 1.5)))
        else:
            self._restore_session()
        if manual:
            self.scheduler.mark_manual_stop()

    def _restore_session(self) -> None:
        if self._session_volume is not None:
            self.volume.restore(self._session_volume)
            self._session_volume = None
        self._refresh_status()

    # ---------------- 视频设置 ----------------
    def _set_mode(self, mode: str, persist: bool = True) -> None:
        mode = "video" if mode == "video" else "music"
        if persist:
            self.config_.set("wake_mode", mode)
            self.config_.save()
        self.music_btn.setChecked(mode == "music")
        self.video_btn.setChecked(mode == "video")
        self.video_row.setVisible(mode == "video")

    def _set_play_mode(self, mode: str, persist: bool = True) -> None:
        """顺序 / 随机 / 单曲。正在放的时候改也立刻生效，只影响后面怎么走。"""
        mode = normalize_mode(mode)
        if persist:
            self.config_.set("play_mode", mode)
            self.config_.save()
        for key, btn in self.play_btns.items():
            btn.setChecked(key == mode)
        if persist:
            self.engine.set_mode(mode)
            if self._video_queue is not None:
                self._video_queue.set_mode(mode)
            self._toast(f"播法：{MODE_LABELS[mode]}（{MODE_HINTS[mode]}）")

    def _refresh_mode_texts(self) -> None:
        files = self._video_files()
        if not files:
            self.video_label.setText("视频文件夹里还没有视频")
            self.video_label.setToolTip("")
        else:
            first = files[0].name
            if len(files) > 1:
                self.video_label.setText(f"{len(files)} 个视频 · {first}")
                self.video_label.setToolTip("\n".join(str(p) for p in files))
            else:
                self.video_label.setText(first)
                self.video_label.setToolTip(str(files[0]))
        if str(self.config_.get("wake_mode", "music")) == "video":
            self.mode_hint.setText("只放视频")
        else:
            self.mode_hint.setText("只放歌")

    def _video_dir(self) -> Path:
        folder = str(self.config_.get("video_dir") or "")
        return Path(folder) if folder else default_video_dir()

    VIDEO_EXTS = (".mp4", ".mkv", ".webm", ".mov", ".avi")

    def _video_files(self) -> list[Path]:
        """视频列表：视频文件夹里的全部，外加手动选过的那个（排第一）。

        music 文件夹只在 video 为空时才看——老版本把视频丢在 music 里，得能认出来；
        但里面通常还有纯音频的 mp4（比如内置开场曲），不能当视频排进列表。
        """
        found: list[Path] = []
        seen: set[str] = set()

        def collect(folder: Path) -> None:
            if not folder.exists():
                return
            try:
                entries = sorted(folder.iterdir(), key=lambda p: p.name.lower())
            except OSError:
                return
            for path in entries:
                if path.is_file() and path.suffix.lower() in self.VIDEO_EXTS:
                    key = str(path.resolve()).lower()
                    if key not in seen:
                        seen.add(key)
                        found.append(path)

        collect(self._video_dir())
        if not found:
            collect(Path(str(self.config_.get("music_dir") or default_music_dir())))
        chosen = str(self.config_.get("video_path", ""))
        if chosen and Path(chosen).exists():
            picked = Path(chosen)
            key = str(picked.resolve()).lower()
            if key not in seen:
                found.insert(0, picked)
            else:
                found.sort(key=lambda p: 0 if str(p.resolve()).lower() == key else 1)
        return sort_by_saved(found, self.config_.get("video_order") or [], key=lambda p: p.name)

    def _pick_video(self) -> None:
        ensure_video_dir()
        path, _ = QFileDialog.getOpenFileName(
            self, "选择叫醒视频", str(self._video_dir()), "视频 (*.mp4 *.mkv *.webm *.mov *.avi)"
        )
        if path:
            self.config_.set("video_path", path)
            self.config_.save()
            self._refresh_mode_texts()

    def _open_video_folder(self) -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        ensure_video_dir()
        folder = self._video_dir()
        folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    # ---------------- 更新检查 ----------------
    def _on_update_clicked(self) -> None:
        if self._update_url:
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices

            QDesktopServices.openUrl(QUrl(self._update_url))
            return
        self.check_update(manual=True)

    def check_update(self, manual: bool = False) -> None:
        if self._checker.busy:
            return
        self.update_btn.setText("检查中…")
        if manual:
            self._on_notice("正在检查新版本…")
        self._checker.check_async()

    def _on_update_result(self, status: str, version: str, url: str) -> None:
        if status == "newer":
            self._update_url = url
            self.update_btn.setText(f"新版本 {version} ↗")
            self.update_btn.setStyleSheet("color: #F0669B; font-weight: 600;")
            self.update_btn.setToolTip(f"打开 {version} 的下载页")
            if bool(self.config_.get("auto_install_update", True)):
                self._start_auto_install()
            else:
                self._on_notice(f"发现新版本 {version}，点右下角就能下载")
        elif status == "latest":
            self.update_btn.setText(f"v{__version__}")
            self._on_notice("已经是最新版本")
        else:
            self.update_btn.setText(f"v{__version__}")
            self._on_notice("检查更新失败，可能没联网")

    def _start_auto_install(self) -> None:
        if self._installer.busy:
            return
        raw = str(self.config_.get("update_mirror") or "").strip()
        # 配置里可以写「直链 zip 地址」（老用法），也可以写「加速前缀，逗号分隔」多个
        direct = raw if raw.lower().endswith((".zip", ".exe")) else ""
        prefixes = tuple(p for p in re.split(r"[,;\s]+", "" if direct else raw) if p)
        target = direct or self._checker.asset_url
        if not target:
            self._on_notice("有新版本，但没找到安装包地址，点版本号打开发布页")
            return
        self.update_btn.setText("下载中 0%")
        self._on_notice("发现新版本，正在后台下载…")
        self._installer.start(target, mirrors=prefixes)

    def _on_update_progress(self, done: int, total: int) -> None:
        if not total:
            self.update_btn.setText(f"下载中 {done // 1048576}MB")
            return
        self.update_btn.setText(f"下载中 {min(100, done * 100 // total)}%")

    def _on_update_stage(self, stage: str, message: str) -> None:
        if stage == "failed":
            # 网络或权限不给面子时，退回「点开下载页手动换」
            self.update_btn.setText("新版本 ↗" if self._update_url else f"v{__version__}")
            self._on_notice(message)
            return
        self._on_notice(message)
        if stage == "ready":
            if self._session_volume is not None:
                # 正在叫醒时别把程序关了，文件会等这次运行结束后由脚本替换
                self._on_notice("更新已下载，本次叫醒结束后重启生效")
                return
            from PySide6.QtCore import QTimer
            from PySide6.QtWidgets import QApplication

            QTimer.singleShot(1200, QApplication.instance().quit)

    def _open_blog(self) -> None:
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtCore import QUrl

        QDesktopServices.openUrl(QUrl(BLOG_URL))

    def _open_music_folder(self) -> None:
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtCore import QUrl

        folder = Path(str(self.config_.get("music_dir") or default_music_dir()))
        folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def _toast(self, message: str) -> None:
        self._on_notice(message)

    def _on_notice(self, message: str) -> None:
        self.hero_sub.setText(message)

    def _on_track_changed(self, title: str, meta: str) -> None:
        if title and self.engine.running:
            self.hero_sub.setText(f"正在放：{title}  {meta}")

    def _on_state_changed(self, state: str) -> None:
        if state == "playing":
            self.action_btn.setText("停止")
        elif state == "idle":
            self.action_btn.setText("立即试播")
        elif state == "loading":
            self.action_btn.setText("停止")
        self._refresh_status()

    def _refresh_status(self) -> None:
        now = datetime.now()
        weekday_name = "一二三四五六日"[now.weekday()]
        self.now_label.setText(f"现在 {now.strftime('%H:%M:%S')}")
        self.volume_hint.setText(
            f"结束后自动还原为电脑原本的 {self.volume.get_percent()}%（当前实测音量）"
        )
        self.guard_label.setText("防休眠已开启" if self.scheduler._guard.active else "")
        self.skip_label.setText("今天已跳过" if self.scheduler.skipped_today() else "")

        if self.engine.running or self._video_win is not None or self._video_queue is not None:
            self.state_label.setText("正在叫醒")
            start, end = self.scheduler.window(now)
            remain = max(0, int((end - now).total_seconds()))
            self.countdown_label.setText(self._fmt(remain))
            if not self.hero_sub.text().startswith(("正在放", "放着")):
                self.hero_sub.setText(f"放歌到 {end.strftime('%H:%M')} 结束")
            return

        if not self.config_.get("weekdays"):
            self.state_label.setText("未选日期")
            self.countdown_label.setText("--:--:--")
            self.hero_sub.setText("至少勾选一天，才会自动叫醒")
            return

        if self.scheduler.skipped_today():
            self.state_label.setText("今天休息")
            self.countdown_label.setText("--:--:--")
            self.hero_sub.setText("今天被你跳过了，明天照常")
            return

        target = self.scheduler.next_alarm(now)
        if target is None:
            self.state_label.setText("待命中")
            self.countdown_label.setText("--:--:--")
            self.hero_sub.setText("没有可用的下一次时间")
            return

        self.state_label.setText("已武装 · 待命中")
        self.countdown_label.setText(self._fmt(self.scheduler.countdown_seconds(now)))
        day_map = {0: "周一", 1: "周二", 2: "周三", 3: "周四", 4: "周五", 5: "周六", 6: "周日"}
        prefix = "今天" if target.date() == now.date() else f"下次 {day_map[target.weekday()]}"
        self.hero_sub.setText(
            f"{prefix} {target.strftime('%H:%M')} 叫醒 · "
            f"{self.config_.get('end_time')} 结束"
        )

    @staticmethod
    def _fmt(seconds: int) -> str:
        hours, rem = divmod(max(0, seconds), 3600)
        minutes, secs = divmod(rem, 60)
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"

    # ---------------- 拖动 ----------------
    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._centered:
            self._centered = True
            screen = self.screen()
            if screen is None:
                from PySide6.QtWidgets import QApplication

                screen = QApplication.primaryScreen()
            if screen is not None:
                area = screen.availableGeometry()
                self.move(
                    area.center().x() - self.width() // 2,
                    area.center().y() - self.height() // 2,
                )

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            pos = event.position().toPoint()
            edge = self._edge_at(pos)
            if edge:
                self._resize_edge = edge
                self._press_global = event.globalPosition().toPoint()
                self._press_geom = self.geometry()
                super().mousePressEvent(event)
                return
            if pos.y() < 60:
                self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._resize_edge and event.buttons() & Qt.LeftButton and self._press_global is not None:
            pos = event.globalPosition().toPoint()
            dx = pos.x() - self._press_global.x()
            dy = pos.y() - self._press_global.y()
            box = QRect(self._press_geom)
            if self._resize_edge & 1:
                box.setLeft(box.left() + dx)
            if self._resize_edge & 2:
                box.setRight(box.right() + dx)
            if self._resize_edge & 4:
                box.setTop(box.top() + dy)
            if self._resize_edge & 8:
                box.setBottom(box.bottom() + dy)
            self.setGeometry(box)  # 最小尺寸由 setMinimumSize 兜住
            super().mouseMoveEvent(event)
            return
        if self._drag_offset is not None and event.buttons() & Qt.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
        elif not (event.buttons() & Qt.LeftButton):
            self.setCursor(self._cursor_for(self._edge_at(event.position().toPoint())))
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_offset = None
        self._resize_edge = 0
        self._press_global = None
        self.setCursor(self._cursor_for(self._edge_at(event.position().toPoint())))
        super().mouseReleaseEvent(event)

    # 窗口最外层留了 14px 放阴影，拉伸热点贴在这圈可见边框上，
    # 不然得往透明区域里摸，手感很怪
    MARGIN = 14
    GRAB = 8

    def _edge_at(self, pos) -> int:
        box = self.rect()
        flags = 0
        if pos.x() <= self.MARGIN + self.GRAB:
            flags |= 1
        elif pos.x() >= box.width() - self.MARGIN - self.GRAB:
            flags |= 2
        if pos.y() <= self.MARGIN + self.GRAB:
            flags |= 4
        elif pos.y() >= box.height() - self.MARGIN - self.GRAB:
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

    def closeEvent(self, event) -> None:
        event.ignore()
        self.hide()