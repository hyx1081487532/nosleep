"""播放引擎：队列 + 淡入淡出 + 音量记录还原 + 在线歌曲的后台下载。"""
from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer

from .config import Config
from .sources import NeteaseClient, Playlist, SourceError, Track
from .volume import VolumeController, VolumeSnapshot


class _DownloadWorker(QObject):
    finished = Signal(int, str, str)  # generation, path or "", error

    def __init__(self, client: NeteaseClient) -> None:
        super().__init__()
        self._client = client

    def run(self, generation: int, track: Track) -> None:
        try:
            path = self._client.download(track)
            self.finished.emit(generation, str(path), "")
        except SourceError as exc:
            self.finished.emit(generation, "", str(exc))
        except Exception as exc:  # pragma: no cover
            self.finished.emit(generation, "", str(exc)[:80])


class PlaybackEngine(QObject):
    track_changed = Signal(str, str)  # 标题, 副标题
    state_changed = Signal(str)  # idle / loading / playing
    notice = Signal(str)

    def __init__(self, volume: VolumeController, config: Config, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._volume = volume
        self._config = config
        self._player = QMediaPlayer(self)
        self._audio = QAudioOutput(self)
        self._audio.setVolume(0.9)
        self._player.setAudioOutput(self._audio)
        self._player.mediaStatusChanged.connect(self._on_status)
        self._player.errorOccurred.connect(self._on_error)

        self._client = NeteaseClient()
        self._worker = _DownloadWorker(self._client)
        self._worker.finished.connect(self._on_downloaded)

        self._fade = QTimer(self)
        self._fade.setInterval(40)
        self._fade.timeout.connect(self._on_fade_tick)

        self._queue: list[Track] = []
        self._playlist: Playlist | None = None
        self._index = -1
        self._generation = 0
        self._running = False
        self._snapshot: VolumeSnapshot | None = None
        self._target_volume = 0.9
        self._fade_dir = 0
        self._fade_pos = 0
        self._fade_total = 0
        self._fade_from = 0.0
        self._failures = 0
        self._pending_stop = False
        self._prefetched: set[int] = set()

    # ---------- 对外 ----------
    @property
    def running(self) -> bool:
        return self._running

    def prepare_volume(self, play_percent: int) -> VolumeSnapshot:
        """先记下原音量再拉满。视频开场也走这里，保证只记录一次、只还原一次。"""
        snapshot = self._volume.snapshot()
        self._target_volume = 0.9
        self._volume.set_percent(max(0, min(100, int(play_percent))))
        return snapshot

    def start(
        self,
        playlist: Playlist,
        play_percent: int,
        fade_seconds: float,
        snapshot: VolumeSnapshot | None = None,
    ) -> None:
        self._generation += 1
        self._playlist = playlist
        tracks = playlist.shuffled() if self._config.get("shuffle", True) else list(playlist.tracks)
        tracks = [t for t in tracks if t.ready or t.song_id]
        if not tracks:
            self.notice.emit("没有可播放的曲目")
            self.state_changed.emit("idle")
            return
        self._queue = tracks
        self._index = -1
        self._failures = 0
        self._prefetched.clear()
        self._running = True
        self._pending_stop = False
        if snapshot is not None:
            self._snapshot = snapshot
            self._volume.set_percent(max(0, min(100, int(play_percent))))
        else:
            self._snapshot = self._volume.snapshot()
            self._volume.set_percent(max(0, min(100, int(play_percent))))
        self._target_volume = 0.9
        self._audio.setVolume(0.0)
        self._start_fade(up=True, seconds=max(0.5, fade_seconds))
        self.state_changed.emit("loading")
        self._next_track()

    def stop(self, fade_seconds: float = 1.5) -> None:
        if not self._running:
            self.state_changed.emit("idle")
            return
        self._generation += 1
        self._running = False
        self._start_fade(up=False, seconds=max(0.3, fade_seconds))
        self._pending_stop = True

    # ---------- 内部 ----------
    def _start_fade(self, up: bool, seconds: float) -> None:
        self._fade_dir = 1 if up else -1
        self._fade_total = max(1, int(seconds * 1000 / self._fade.interval()))
        self._fade_pos = 0
        self._fade_from = self._audio.volume()
        self._fade.start()

    def _on_fade_tick(self) -> None:
        self._fade_pos += 1
        ratio = min(1.0, self._fade_pos / self._fade_total)
        target = self._target_volume if self._fade_dir > 0 else 0.0
        self._audio.setVolume(self._fade_from + (target - self._fade_from) * ratio)
        if ratio >= 1.0:
            self._fade.stop()
            if self._fade_dir < 0:
                self._audio.setVolume(0.0)
                self._player.stop()
                self._restore_volume()
                self.state_changed.emit("idle")
                self.track_changed.emit("", "")

    def _restore_volume(self) -> None:
        if self._snapshot is not None:
            self._volume.restore(self._snapshot)
            self._snapshot = None
        self._audio.setVolume(self._target_volume)

    def _next_track(self) -> None:
        if not self._running:
            return
        if self._index + 1 >= len(self._queue):
            self._index = -1
            if self._config.get("shuffle", True):
                self._queue = self._playlist.shuffled() if self._playlist else self._queue
        self._index += 1
        if self._index >= len(self._queue):
            return
        track = self._queue[self._index]
        self.track_changed.emit(track.display, f"{self._index + 1}/{len(self._queue)}")

        if track.ready and track.local_path is not None:
            self._play_file(track.local_path)
            self._prefetch_next()
            return

        self.state_changed.emit("loading")
        self.notice.emit(f"正在准备《{track.title}》…")
        threading.Thread(
            target=self._worker.run, args=(self._generation, track), daemon=True
        ).start()

    def _prefetch_next(self) -> None:
        """提前把下一首在线歌曲拉到本地缓存，切歌不卡顿。"""
        if not self._running:
            return
        nxt = self._index + 1
        if nxt >= len(self._queue):
            return
        track = self._queue[nxt]
        if track.ready or track.song_id is None or nxt in self._prefetched:
            return
        self._prefetched.add(nxt)
        generation = self._generation
        threading.Thread(
            target=self._worker.run, args=(generation + 1, track), daemon=True
        ).start()

    def _play_file(self, path: Path) -> None:
        if not self._running:
            return
        self._player.setSource(QUrl.fromLocalFile(str(path)))
        self._player.play()
        self.state_changed.emit("playing")

    def _on_downloaded(self, generation: int, path: str, error: str) -> None:
        if not self._running:
            return
        if not path:
            self._failures += 1
            if self._failures <= 3:
                self.notice.emit(f"这首放不了：{error}")
            if self._failures >= len(self._queue) + 2:
                self.notice.emit("在线歌曲全部拿不到，切回本地音乐")
                self._fallback_local()
                return
            QTimer.singleShot(200, self._next_track)
            return
        self._failures = 0
        if generation == self._generation:
            self._play_file(Path(path))
            self._prefetch_next()

    def _fallback_local(self) -> None:
        from .sources import scan_local

        local = scan_local(self._config.get("music_dir", ""))
        if not local.tracks:
            self.notice.emit("本地文件夹里也没有歌")
            self.stop()
            return
        snapshot = self._snapshot
        self._playlist = local
        self._queue = local.shuffled() if self._config.get("shuffle", True) else list(local.tracks)
        self._index = -1
        self._failures = 0
        self._snapshot = snapshot
        self._next_track()

    def _on_status(self, status: QMediaPlayer.MediaStatus) -> None:
        if status == QMediaPlayer.EndOfMedia and self._running:
            self._next_track()

    def _on_error(self, error: QMediaPlayer.Error, string: str) -> None:
        if not self._running or error == QMediaPlayer.NoError:
            return
        self.notice.emit(f"播放出错，跳到下一首（{string}）")
        self._failures += 1
        if self._failures >= len(self._queue) + 2:
            self.stop()
            return
        QTimer.singleShot(300, self._next_track)