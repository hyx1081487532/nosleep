"""配置读写：全部落在 %APPDATA%\\nosleep\\config.json，方便同学改。"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

APP_NAME = "nosleep"
AUTHOR = "小雀巧"
BLOG_URL = "https://xiaoqueqiao.dpdns.org"

AUDIO_EXT = {".mp3", ".wav", ".flac", ".m4a", ".aac", ".ogg", ".wma", ".mp4", ".mkv", ".webm"}

DEFAULTS: dict[str, Any] = {
    "start_time": "13:50",
    "end_time": "13:57",
    "play_volume": 100,
    "weekdays": [0, 1, 2, 3, 4, 5],  # 0=周一，默认周一到周六
    "source": "local",
    "music_dir": "",
    "playlist_id": "",
    "theme": "dark",
    "bg_image": "",  # 界面背景图，留空就用内置那张
    "autostart": True,
    "shuffle": True,  # 老版本的随机开关，留着只为兼容旧配置
    # 播放列表：顺序 / 随机 / 单曲
    "play_mode": "sequence",
    "music_order": [],  # 用户拖出来的歌曲顺序（文件名或 id123）
    "video_order": [],  # 视频顺序（文件名）
    "fade_seconds": 2.0,
    "skip_date": "",
    "first_run_done": False,
    # 叫醒方式：二选一，要么只放音乐，要么只放视频
    "wake_mode": "music",  # music / video
    "video_path": "",  # 留空则自动用 video 文件夹里第一个视频
    "video_dir": "",  # 视频文件夹，默认 exe 旁边的 video
    # 更新
    "auto_check_update": True,
    "auto_install_update": True,  # 下载完直接覆盖安装并重启
    # 加速：可填完整直链 zip，也可填镜像前缀（如 https://gh-proxy.org/），
    # 多个用逗号分隔；留空则直连 GitHub（实测最快，见 download.py 注释）
    "update_mirror": "",
    "last_update_check": "",
    # 睡眠：允许电脑睡，但到点由系统唤醒
    "wake_from_sleep": True,
    # 「立即试播」这次放多久（秒）；0 = 不单独计时，按叫醒窗口或整轮走完
    "manual_seconds": 0,
}


def appdata_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home())
    path = Path(base) / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def config_path() -> Path:
    return appdata_dir() / "config.json"


def cache_dir() -> Path:
    path = appdata_dir() / "cache"
    path.mkdir(parents=True, exist_ok=True)
    return path


def resource_dir() -> Path:
    """打包成 exe 后资源在 _MEIPASS，开发时在项目根目录。"""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent.parent


def default_music_dir() -> Path:
    if getattr(sys, "frozen", False):
        # exe 旁边放 music 文件夹，同学直接往里丢歌
        return Path(sys.executable).parent / "music"
    return resource_dir() / "music"


def default_video_dir() -> Path:
    if getattr(sys, "frozen", False):
        # 视频单独一个文件夹，别和歌混在一起
        return Path(sys.executable).parent / "video"
    return resource_dir() / "video"


def ensure_video_dir() -> None:
    try:
        default_video_dir().mkdir(parents=True, exist_ok=True)
    except OSError:
        pass


def ensure_bundled_music() -> None:
    """打包后把内置曲目从临时目录拷到 exe 旁边的 music 文件夹，只补不覆盖。"""
    if not getattr(sys, "frozen", False):
        return
    source = resource_dir() / "music"
    target = default_music_dir()
    if not source.exists():
        return
    try:
        target.mkdir(parents=True, exist_ok=True)
        for item in source.iterdir():
            if item.is_file() and not (target / item.name).exists():
                (target / item.name).write_bytes(item.read_bytes())
    except OSError:
        pass


class Config:
    def __init__(self) -> None:
        self.data: dict[str, Any] = dict(DEFAULTS)
        self.load()

    def load(self) -> None:
        path = config_path()
        if not path.exists():
            self.data["music_dir"] = str(default_music_dir())
            self.data["video_dir"] = str(default_video_dir())
            self.save()
            return
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                for key, value in raw.items():
                    if key in DEFAULTS:
                        self.data[key] = value
        except (OSError, json.JSONDecodeError):
            pass
        if not self.data.get("music_dir"):
            self.data["music_dir"] = str(default_music_dir())
        elif not Path(str(self.data["music_dir"])).exists():
            # exe 换了位置以后旧路径可能已经没了，回落到默认目录
            fallback = default_music_dir()
            if fallback.exists() or getattr(sys, "frozen", False):
                self.data["music_dir"] = str(fallback)

        if not self.data.get("video_dir"):
            self.data["video_dir"] = str(default_video_dir())
        elif not Path(str(self.data["video_dir"])).exists():
            fallback = default_video_dir()
            if fallback.exists() or getattr(sys, "frozen", False):
                self.data["video_dir"] = str(fallback)

    def save(self) -> None:
        try:
            config_path().write_text(
                json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        except OSError:
            pass

    # --- 便捷读写 ---
    def get(self, key: str, default: Any = None) -> Any:
        return self.data.get(key, DEFAULTS.get(key, default))

    def set(self, key: str, value: Any) -> None:
        self.data[key] = value

    def update(self, mapping: dict[str, Any]) -> None:
        self.data.update(mapping)
        self.save()