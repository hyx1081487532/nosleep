"""音源：本地文件夹 + 网易云歌单（尽力实现，拿不到就回退本地）。"""
from __future__ import annotations

import random
import re
from dataclasses import dataclass, field
from pathlib import Path

from .config import AUDIO_EXT, cache_dir

try:
    import requests
except ImportError:  # pragma: no cover
    requests = None  # type: ignore[assignment]

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"
)
HEADERS = {
    "User-Agent": UA,
    "Referer": "https://music.163.com/",
    "Accept": "*/*",
}
PLAYLIST_ENDPOINTS = (
    "https://music.163.com/api/v6/playlist/detail?id={pid}&n=1000&s=0",
    "https://music.163.com/api/playlist/detail?id={pid}",
    "https://music.163.com/api/v3/playlist/detail?id={pid}",
)
SONG_URL = "https://music.163.com/song/media/outer/url?id={sid}.mp3"


class SourceError(RuntimeError):
    pass


@dataclass
class Track:
    title: str
    local_path: Path | None = None
    song_id: int | None = None
    artist: str = ""

    @property
    def ready(self) -> bool:
        return self.local_path is not None and self.local_path.exists()

    @property
    def key(self) -> str:
        """播放列表排序用的稳定标识：本地看文件名，在线看歌曲 ID。"""
        if self.local_path is not None:
            return self.local_path.name
        if self.song_id is not None:
            return f"id{self.song_id}"
        return self.title

    @property
    def display(self) -> str:
        return f"{self.title} - {self.artist}" if self.artist else self.title


@dataclass
class Playlist:
    name: str
    tracks: list[Track] = field(default_factory=list)
    source: str = "local"

    def shuffled(self, seed: int | None = None) -> list[Track]:
        items = list(self.tracks)
        random.Random(seed).shuffle(items)
        return items


def scan_local(music_dir: str | Path) -> Playlist:
    folder = Path(music_dir)
    if not folder.exists():
        folder.mkdir(parents=True, exist_ok=True)
    files = sorted(
        (p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in AUDIO_EXT),
        key=lambda p: p.name.lower(),
    )
    tracks = [Track(title=p.stem, local_path=p) for p in files]
    return Playlist(name=folder.name or "本地音乐", tracks=tracks, source="local")


def _safe_name(text: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\s]+', "_", text).strip("_")
    return cleaned[:60] or "track"


class NeteaseClient:
    """只做两件事：读歌单、把歌下到本地缓存再播（流式播放容易被版权拦）。"""

    def fetch(self, playlist_id: str) -> Playlist:
        if requests is None:
            raise SourceError("缺少 requests 库")
        pid = re.sub(r"\D", "", str(playlist_id))
        if not pid:
            raise SourceError("歌单 ID 只能填数字")
        last_error = "接口无响应"
        for template in PLAYLIST_ENDPOINTS:
            try:
                resp = requests.get(template.format(pid=pid), headers=HEADERS, timeout=12)
                if resp.status_code != 200:
                    last_error = f"HTTP {resp.status_code}"
                    continue
                data = resp.json()
            except Exception as exc:
                last_error = str(exc)[:60]
                continue
            playlist = (data or {}).get("playlist") or (data or {}).get("result") or {}
            raw_tracks = playlist.get("tracks") or []
            if not raw_tracks:
                last_error = "歌单为空或需要登录"
                continue
            tracks: list[Track] = []
            for item in raw_tracks:
                sid = item.get("id")
                if not sid:
                    continue
                artists = item.get("ar") or item.get("artists") or []
                artist = "、".join(a.get("name", "") for a in artists[:2] if a.get("name"))
                tracks.append(Track(title=item.get("name", str(sid)), song_id=int(sid), artist=artist))
            if tracks:
                return Playlist(name=playlist.get("name", f"歌单 {pid}"), tracks=tracks, source="online")
        raise SourceError(f"读不到歌单：{last_error}")

    def download(self, track: Track) -> Path:
        if requests is None:
            raise SourceError("缺少 requests 库")
        if track.song_id is None:
            raise SourceError("没有歌曲 ID")
        target = cache_dir() / f"{track.song_id}_{_safe_name(track.title)}.mp3"
        if target.exists() and target.stat().st_size > 120_000:
            try:
                with target.open("rb") as probe:
                    head = probe.read(4)
                if head[:3] == b"ID3" or head[:1] == b"\xff":
                    return target
            except OSError:
                pass
            target.unlink(missing_ok=True)
        try:
            resp = requests.get(
                SONG_URL.format(sid=track.song_id),
                headers=HEADERS,
                timeout=20,
                stream=True,
                allow_redirects=True,
            )
            if resp.status_code != 200:
                raise SourceError(f"下载失败 HTTP {resp.status_code}")
            tmp = target.with_suffix(".part")
            with tmp.open("wb") as handle:
                downloaded = 0
                for chunk in resp.iter_content(64 * 1024):
                    if not chunk:
                        continue
                    downloaded += len(chunk)
                    handle.write(chunk)
                    if downloaded > 40 * 1024 * 1024:
                        break
            if tmp.stat().st_size < 120_000:
                tmp.unlink(missing_ok=True)
                raise SourceError("这首歌没有版权或需要会员")
            with tmp.open("rb") as probe:
                head = probe.read(16)
            if head.lstrip()[:1] == b"<" or head[:4] == b"<!DO":
                tmp.unlink(missing_ok=True)
                raise SourceError("接口返回的不是音频（没版权或需要会员）")
            tmp.replace(target)
            return target
        except SourceError:
            raise
        except Exception as exc:
            raise SourceError(str(exc)[:60]) from exc

    @staticmethod
    def clear_cache() -> None:
        try:
            for item in cache_dir().iterdir():
                if item.is_file():
                    item.unlink(missing_ok=True)
        except OSError:
            pass


def cache_size_mb() -> float:
    total = 0
    try:
        for item in cache_dir().iterdir():
            if item.is_file():
                total += item.stat().st_size
    except OSError:
        return 0.0
    return round(total / 1024 / 1024, 1)


__all__ = [
    "Playlist",
    "Track",
    "NeteaseClient",
    "SourceError",
    "scan_local",
    "cache_size_mb",
]