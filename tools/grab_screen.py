"""抓真实屏幕（DPI 感知，按物理像素存），用来检查窗口在真机上的位置与大小。"""
from __future__ import annotations

import ctypes
import sys


def aware() -> None:
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        return
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass


aware()

from PySide6.QtWidgets import QApplication  # noqa: E402


def main() -> None:
    app = QApplication(sys.argv)
    screen = app.primaryScreen()
    pix = screen.grabWindow(0)
    out = r"D:\nosleep\docs\live.png"
    pix.save(out)
    print(f"saved {out} {pix.width()}x{pix.height()} dpr={screen.devicePixelRatio()}")


if __name__ == "__main__":
    main()