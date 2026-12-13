"""系统主音量读写：用 pycaw 走 WASAPI，拿到的就是右下角那个音量。

设计要点：进入叫醒前记录「原始音量 + 静音状态」，结束后一律还原，
就算中途用户手动改了音量、或者播歌时程序崩了，也尽量恢复。
"""
from __future__ import annotations

import threading
from dataclasses import dataclass

try:  # 依赖缺失时不要让整个程序起不来
    import comtypes
    from pycaw.pycaw import AudioUtilities
except Exception:  # pragma: no cover
    comtypes = None  # type: ignore[assignment]
    AudioUtilities = None  # type: ignore[assignment]


@dataclass
class VolumeSnapshot:
    level: float
    muted: bool

    @property
    def percent(self) -> int:
        return int(round(self.level * 100))


class VolumeController:
    """线程安全的主音量控制器；系统不支持时静默降级。"""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._endpoint = None
        self._init_error: str | None = None
        self._prepared = False

    def _ensure(self):
        if self._endpoint is not None:
            return self._endpoint
        if AudioUtilities is None:
            return None
        with self._lock:
            if self._endpoint is not None:
                return self._endpoint
            try:
                if not self._prepared:
                    try:
                        comtypes.CoInitialize()
                    except Exception:
                        pass
                    self._prepared = True
                device = AudioUtilities.GetSpeakers()
                endpoint = getattr(device, "EndpointVolume", None)
                if endpoint is None:  # 老版本 pycaw 写法
                    from ctypes import POINTER, cast

                    from comtypes import CLSCTX_ALL
                    from pycaw.pycaw import IAudioEndpointVolume

                    interface = device.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
                    endpoint = cast(interface, POINTER(IAudioEndpointVolume))
                self._endpoint = endpoint
            except Exception as exc:  # pragma: no cover
                self._init_error = str(exc)
                return None
        return self._endpoint

    @property
    def available(self) -> bool:
        return self._ensure() is not None

    @property
    def error(self) -> str | None:
        return self._init_error

    def snapshot(self) -> VolumeSnapshot:
        endpoint = self._ensure()
        if endpoint is None:
            return VolumeSnapshot(1.0, False)
        try:
            with self._lock:
                return VolumeSnapshot(
                    float(endpoint.GetMasterVolumeLevelScalar()),
                    bool(endpoint.GetMute()),
                )
        except Exception:
            return VolumeSnapshot(1.0, False)

    def get_percent(self) -> int:
        return self.snapshot().percent

    def set_percent(self, percent: int) -> None:
        endpoint = self._ensure()
        if endpoint is None:
            return
        value = max(0.0, min(1.0, percent / 100.0))
        try:
            with self._lock:
                endpoint.SetMasterVolumeLevelScalar(value, None)
                if value > 0 and endpoint.GetMute():
                    endpoint.SetMute(0, None)
        except Exception:
            pass

    def set_muted(self, muted: bool) -> None:
        endpoint = self._ensure()
        if endpoint is None:
            return
        try:
            with self._lock:
                endpoint.SetMute(1 if muted else 0, None)
        except Exception:
            pass

    def restore(self, snap: VolumeSnapshot) -> None:
        endpoint = self._ensure()
        if endpoint is not None:
            self.set_percent(snap.percent)
        if snap.muted:
            self.set_muted(True)