"""防休眠：叫醒窗口前后不让系统睡过去，也不让屏幕黑掉。

仓库叫 nosleep，这一块其实是核心——电脑一睡，闹钟就白设了。
"""
from __future__ import annotations

import ctypes
import sys

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
ES_DISPLAY_REQUIRED = 0x00000002


class SleepGuard:
    def __init__(self) -> None:
        self._active = False
        self._kernel = ctypes.windll.kernel32 if sys.platform == "win32" else None

    @property
    def active(self) -> bool:
        return self._active

    def hold(self) -> None:
        """保持系统和屏幕唤醒。"""
        if self._kernel is None or self._active:
            return
        try:
            self._kernel.SetThreadExecutionState(
                ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED
            )
            self._active = True
        except Exception:
            pass

    def release(self) -> None:
        if self._kernel is None or not self._active:
            return
        try:
            self._kernel.SetThreadExecutionState(ES_CONTINUOUS)
        except Exception:
            pass
        finally:
            self._active = False