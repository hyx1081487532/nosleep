"""主界面：无边框卡片式布局，深浅两套主题，全部样式集中在 PALETTES + QSS 里。"""
from __future__ import annotations

import re
import shutil
import threading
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
    QApplication,
    QButtonGroup,
    QCheckBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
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
from .scheduler import AlarmScheduler
from .sources import NeteaseClient, Playlist, SourceError, cache_size_mb, scan_local
from .updater import UpdateChecker
from .video import VideoWindow
from .volume import VolumeController, VolumeSnapshot
from . import __version__

WEEK_LABELS = ["一", "二", "三", "四", "五", "六", "日"]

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
    #countdown {{ font-size: 32px; font-weight: 700; color: {p['text']}; }}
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
        font-size: 12px;
        padding: 7px 0;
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
        self._session_volume: VolumeSnapshot | None = None
        self._cancel_wake = False
        self._update_url = ""
        self._checker = UpdateChecker(self)
        self._checker.result.connect(self._on_update_result)

        self.setWindowTitle("nosleep")
        self.setWindowFlags(Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        # 窗口能拖大拖小，内容跟着变；400 是内容+滚动条真正需要的最小宽度，再窄右边会被切掉
        self.setMinimumSize(400, 480)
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

    # ---------------- UI 构建 ----------------
    @staticmethod
    def _window_size() -> tuple[int, int]:
        """屏幕小就跟着缩，内容放不下时靠滚动，不会被切掉。"""
        screen = QApplication.primaryScreen()
        width, height = 420, 790
        if screen is not None:
            area = screen.availableGeometry()
            width = min(width, max(320, area.width() - 40))
            height = min(height, max(460, area.height() - 70))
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
        # 窗口拉得很宽时卡片别一直摊开，到 720 就停住居中，看着更稳
        content.setMaximumWidth(720)
        body = QVBoxLayout(content)
        body.setContentsMargins(16, 8, 16, 18)
        body.setSpacing(10)

        holder = QWidget()
        holder_layout = QHBoxLayout(holder)
        holder_layout.setContentsMargins(0, 0, 0, 0)
        holder_layout.setSpacing(0)
        holder_layout.addStretch(1)
        holder_layout.addWidget(content, 10)
        holder_layout.addStretch(1)

        scroll = QScrollArea()
        scroll.setObjectName("scroll")
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(holder)
        scroll.viewport().setAutoFillBackground(False)
        root_layout.addWidget(scroll, 1)

        body.addWidget(self._build_hero())
        body.addWidget(self._build_time_card())
        body.addWidget(self._build_volume_card())
        body.addWidget(self._build_source_card())
        body.addWidget(self._build_mode_card())
        body.addWidget(self._build_week_card())
        body.addStretch(1)
        body.addLayout(self._build_footer())

    def _build_titlebar(self) -> QWidget:
        bar = QWidget()
        bar.setFixedHeight(46)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(16, 8, 10, 0)
        layout.setSpacing(8)

        icon_label = QLabel()
        icon_label.setPixmap(self._icon_pixmap(20))
        layout.addWidget(icon_label)

        title_box = QVBoxLayout()
        title_box.setSpacing(0)
        self.title_label = QLabel("nosleep")
        self.title_label.setObjectName("app_title")
        self.sub_label = QLabel(f"午休结束，把大家叫醒 · {AUTHOR}")
        self.sub_label.setObjectName("app_sub")
        title_box.addWidget(self.title_label)
        title_box.addWidget(self.sub_label)
        layout.addLayout(title_box)
        layout.addStretch(1)

        self.bg_btn = QPushButton("▤")
        self.bg_btn.setObjectName("winbtn")
        self.bg_btn.setFixedSize(26, 26)
        self.bg_btn.setCursor(Qt.PointingHandCursor)
        self.bg_btn.setToolTip("界面背景：换图 / 恢复默认")
        self.bg_btn.setFont(QFont("Segoe UI Symbol", 11))
        self.bg_btn.clicked.connect(self._show_bg_menu)
        layout.addWidget(self.bg_btn)

        self.theme_btn = QPushButton("☾")
        self.theme_btn.setObjectName("winbtn")
        self.theme_btn.setFixedSize(26, 26)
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
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(2)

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
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)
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
        self.local_count = QLabel("")
        self.local_count.setObjectName("hint")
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
        online_layout.addWidget(self.online_status)
        layout.addWidget(self.online_box)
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
        self.video_pick_btn = QPushButton("选视频")
        self.video_pick_btn.setObjectName("ghost")
        self.video_pick_btn.setCursor(Qt.PointingHandCursor)
        self.video_pick_btn.clicked.connect(self._pick_video)
        video_layout.addWidget(self.video_label, 1)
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
        footer.addWidget(self.action_btn)

        row = QHBoxLayout()
        self.autostart_check = QPushButton("开机自启")
        self.autostart_check.setObjectName("chip")
        self.autostart_check.setCheckable(True)
        self.autostart_check.setCursor(Qt.PointingHandCursor)
        self.autostart_check.setToolTip("登录 Windows 后自动在托盘里待命")
        self.autostart_check.toggled.connect(self._on_autostart_toggled)
        row.addWidget(self.autostart_check)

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
            # 竖长的窗口塞横图，硬裁只会剩中间一条，所以整张按宽度铺在上半部分，
            # 底边渐隐回主题底色，看着像“图在往上飘”而不是被切了一刀
            pic = self._bg.scaledToWidth(box.width(), Qt.SmoothTransformation)
            limit = int(box.height() * 0.62)
            if pic.height() > limit:
                pic = self._bg.scaledToHeight(limit, Qt.SmoothTransformation)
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

        self.playlist_edit.setText(str(self.config_.get("playlist_id", "")))
        self._set_source(str(self.config_.get("source", "local")), persist=False)
        self._refresh_local_info()
        self._update_duration()

        self._set_mode(str(self.config_.get("wake_mode", "music")), persist=False)
        self._refresh_mode_texts()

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

    def _set_source(self, source: str, persist: bool = True) -> None:
        source = "online" if source == "online" else "local"
        if persist:
            self.config_.set("source", source)
            self.config_.save()
        self.local_btn.setChecked(source == "local")
        self.online_btn.setChecked(source == "online")
        self.local_box.setVisible(source == "local")
        self.online_box.setVisible(source == "online")

    def _pick_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "选择音乐文件夹", str(self.config_.get("music_dir")))
        if folder:
            self.config_.set("music_dir", folder)
            self.config_.save()
            self._refresh_local_info()

    def _refresh_local_info(self) -> None:
        folder = Path(str(self.config_.get("music_dir") or default_music_dir()))
        playlist = scan_local(folder)
        self.path_label.setText(folder.name or str(folder))
        self.path_label.setToolTip(str(folder))
        self.local_count.setText(f"{len(playlist.tracks)} 首可播放 · {cache_size_mb()} MB 在线缓存")

    def _save_playlist_id(self) -> None:
        text = "".join(ch for ch in self.playlist_edit.text() if ch.isdigit())
        self.playlist_edit.setText(text)
        self.config_.set("playlist_id", text)
        self.config_.save()

    def _load_playlist(self) -> None:
        self._save_playlist_id()
        pid = self.playlist_edit.text()
        if not pid:
            self.online_status.setText("先填一个歌单 ID")
            return
        self.fetch_btn.setEnabled(False)
        self.online_status.setText("正在读取歌单…")
        threading.Thread(target=self._fetch_worker.fetch, args=(pid,), daemon=True).start()

    def _on_playlist_ready(self, playlist: Playlist) -> None:
        self._online_playlist = playlist
        self.fetch_btn.setEnabled(True)
        self.online_status.setText(f"已读取《{playlist.name}》共 {len(playlist.tracks)} 首")

    def _on_playlist_failed(self, message: str) -> None:
        self.fetch_btn.setEnabled(True)
        self.online_status.setText(f"读取失败：{message}（会自动用本地文件夹）")

    # ---------------- 行为 ----------------
    def _playlist(self) -> Playlist:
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

    def _on_action(self) -> None:
        if self.engine.running or self._video_win is not None:
            self.stop_wake(manual=True)
            return
        self.start_wake()

    # ---------------- 叫醒流程（视频 / 音乐） ----------------
    def start_wake(self, manual: bool = True) -> None:
        if self.engine.running or self._video_win is not None:
            return
        self._cancel_wake = False
        mode = str(self.config_.get("wake_mode", "music"))
        video_path = self._resolve_video() if mode == "video" else None
        from .video import log as video_log

        video_log(f"触发叫醒 mode={mode} video={video_path}")
        if mode == "video" and video_path is None:
            self._on_notice("没找到视频，这次放音乐")
        playlist = None if video_path is not None else self._playlist()
        if video_path is None and (playlist is None or not playlist.tracks):
            self._toast("音乐文件夹是空的，先放几首歌进去")
            return

        self._session_volume = self.engine.prepare_volume(int(self.config_.get("play_volume", 100)))

        if video_path is not None:
            self._start_video(video_path)
        elif playlist is not None:
            self._start_music(playlist)

    def _start_video(self, video_path: Path) -> None:
        from .video import log as video_log

        video_log(f"开始叫醒（视频）{video_path.name}")
        self._video_win = VideoWindow(video_path)
        self._video_win.finished.connect(self._after_video)
        self._video_win.failed.connect(self._on_video_failed)
        self._video_win.start()
        self.state_label.setText("正在叫醒 · 视频")
        self.action_btn.setText("停止")
        self.hero_sub.setText(f"正在放 {video_path.name}")

    def _on_video_failed(self, reason: str) -> None:
        """视频放不出来就退回放音乐，总比到点一片安静强。"""
        from .video import log as video_log

        video_log(f"视频失败，回退音乐：{reason}")
        if self._video_win is not None:
            try:
                self._video_win.deleteLater()
            except RuntimeError:
                pass
            self._video_win = None
        playlist = self._playlist()
        if playlist.tracks:
            self._on_notice(f"视频放不出来（{reason}），改放音乐")
            self._start_music(playlist)
        else:
            self._toast("视频放不出来，音乐文件夹也是空的")
            self._restore_session()

    def _after_video(self) -> None:
        """视频放完（或被跳过）就结束这次叫醒，只放视频不放音乐。"""
        if self._video_win is not None:
            try:
                self._video_win.deleteLater()
            except RuntimeError:
                pass
            self._video_win = None
        self._cancel_wake = False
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

    def _refresh_mode_texts(self) -> None:
        video = self._resolve_video()
        if video is None:
            self.video_label.setText("未选视频（会自动用文件夹里第一个视频）")
        else:
            self.video_label.setText(video.name)
        self.video_label.setToolTip(str(video) if video else "")
        if str(self.config_.get("wake_mode", "music")) == "video":
            self.mode_hint.setText("只放视频")
        else:
            self.mode_hint.setText("只放歌")

    def _video_dir(self) -> Path:
        folder = str(self.config_.get("video_dir") or "")
        return Path(folder) if folder else default_video_dir()

    def _resolve_video(self) -> Path | None:
        chosen = str(self.config_.get("video_path", ""))
        if chosen and Path(chosen).exists():
            return Path(chosen)
        exts = (".mp4", ".mkv", ".webm", ".mov", ".avi")
        # 视频文件夹优先；老版本把视频丢在 music 里，仍然认
        for folder in (self._video_dir(), Path(str(self.config_.get("music_dir") or default_music_dir()))):
            if not folder.exists():
                continue
            for ext in exts:
                found = sorted(folder.glob(f"*{ext}"))
                if found:
                    return found[0]
        return None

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
            self._on_notice(f"发现新版本 {version}，点右下角就能下载")
        elif status == "latest":
            self.update_btn.setText(f"v{__version__}")
            self._on_notice("已经是最新版本")
        else:
            self.update_btn.setText(f"v{__version__}")
            self._on_notice("检查更新失败，可能没联网")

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

        if self.engine.running or self._video_win is not None:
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