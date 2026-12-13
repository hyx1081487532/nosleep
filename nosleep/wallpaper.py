"""桌面壁纸：叫醒时换成指定图片，结束后换回原来那张。

用 SystemParametersInfoW(SPI_SETDESKWALLPAPER) 设置，
原壁纸路径从注册表读，读不到就退回「系统默认纯色」。
"""
from __future__ import annotations

import ctypes
import sys
from dataclasses import dataclass
from pathlib import Path

SPI_SETDESKWALLPAPER = 20
SPIF_UPDATEINIFILE = 0x01
SPIF_SENDCHANGE = 0x02

REG_PATH = r"Control Panel\Desktop"


@dataclass
class WallpaperSnapshot:
    path: str

    @property
    def empty(self) -> bool:
        return not self.path or not Path(self.path).exists()


def current() -> WallpaperSnapshot:
    if sys.platform != "win32":
        return WallpaperSnapshot("")
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_PATH) as key:
            value, _ = winreg.QueryValueEx(key, "Wallpaper")
            return WallpaperSnapshot(str(value or ""))
    except OSError:
        return WallpaperSnapshot("")


def apply(image: str | Path) -> bool:
    """把壁纸换成这张图，成功返回 True。"""
    if sys.platform != "win32":
        return False
    path = Path(image).expanduser()
    if not path.exists():
        return False
    try:
        ok = ctypes.windll.user32.SystemParametersInfoW(
            SPI_SETDESKWALLPAPER, 0, str(path.resolve()), SPIF_UPDATEINIFILE | SPIF_SENDCHANGE
        )
        return bool(ok)
    except Exception:
        return False


def restore(snapshot: WallpaperSnapshot) -> None:
    if snapshot.empty:
        return
    apply(snapshot.path)


def candidates(folder: str | Path) -> list[Path]:
    """叫醒壁纸可以偷懒：直接从文件夹里挑图片。"""
    folder = Path(folder)
    if not folder.exists():
        return []
    exts = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
    return sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in exts)