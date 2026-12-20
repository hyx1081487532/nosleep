"""检查更新 + 自动安装。

版本号问 GitHub API（蓝奏云没有版本查询接口，只能人工看）；
下载走 download.py 的分片多线程下载，没配镜像时用 Release 资产；
下完解压到临时目录 → 起 PowerShell 等本进程退出 → robocopy 覆盖安装目录 → 重新拉起。
覆盖用 /E（只增改、不删除），所以 music/video 不会被清掉。
"""
from __future__ import annotations

import json
import os
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import urllib.request
import zipfile
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from . import __version__
from .download import download_best as download_file

API = "https://api.github.com/repos/{repo}/releases/latest"
REPO = "hyx1081487532/nosleep"
HEADERS = {"User-Agent": "nosleep-updater", "Accept": "application/vnd.github+json"}


def _ssl_context() -> ssl.SSLContext:
    """Python 自带的 CA 包不一定认学校/公司网络里的代理证书，
    能用系统证书库就用（truststore 读 Windows 证书存储）。"""
    try:
        import truststore

        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except Exception:
        return ssl.create_default_context()


def _get_json(url: str) -> dict:
    request = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(request, timeout=12, context=_ssl_context()) as resp:
        return json.loads(resp.read().decode("utf-8"))


def parse_version(text: str) -> tuple[int, ...]:
    digits: list[int] = []
    for chunk in str(text).lstrip("vV").split("."):
        number = "".join(ch for ch in chunk if ch.isdigit())
        digits.append(int(number) if number else 0)
    while len(digits) < 3:
        digits.append(0)
    return tuple(digits[:3])


def _powershell() -> str:
    """PATH 被裁剪的环境里找不到 powershell，退回绝对路径。"""
    found = shutil.which("powershell") or shutil.which("pwsh")
    if found:
        return found
    root = os.environ.get("SystemRoot", r"C:\Windows")
    return root + r"\System32\WindowsPowerShell\v1.0\powershell.exe"


def install_dir() -> Path | None:
    """打包后 exe 所在目录；开发态没有可替换的目录，返回 None。"""
    if not getattr(sys, "frozen", False):
        return None
    return Path(sys.executable).resolve().parent


class UpdateChecker(QObject):
    # status: newer / latest / failed
    result = Signal(str, str, str)  # status, version, url

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._busy = False
        self.html_url = ""
        self.asset_url = ""

    @property
    def busy(self) -> bool:
        return self._busy

    def check_async(self, repo: str = REPO) -> None:
        if self._busy:
            return
        self._busy = True
        threading.Thread(target=self._run, args=(repo,), daemon=True).start()

    def _run(self, repo: str) -> None:
        try:
            data = _get_json(API.format(repo=repo))
            latest = str(data.get("tag_name") or "")
            url = str(data.get("html_url") or "")
            self.html_url = url
            self.asset_url = self._pick_asset(data.get("assets") or [])
            if parse_version(latest) > parse_version(__version__):
                self.result.emit("newer", latest, url)
            else:
                self.result.emit("latest", latest or __version__, url)
        except Exception:
            self.result.emit("failed", __version__, "")
        finally:
            self._busy = False

    @staticmethod
    def _pick_asset(assets: list) -> str:
        """便携版 zip 优先：单文件 exe 也能换，但换 zip 能连 _internal 一起更新。"""
        by_name = {str(a.get("name") or ""): str(a.get("browser_download_url") or "") for a in assets}
        for name in ("nosleep-portable.zip", "nosleep-便携版.zip", "nosleep.exe"):
            if by_name.get(name):
                return by_name[name]
        for name, link in by_name.items():
            if name.lower().endswith((".zip", ".exe")) and link:
                return link
        return ""


class UpdateInstaller(QObject):
    """下载 + 解压 + 起替换脚本。真正的文件替换在进程退出后由 PowerShell 做。"""

    progress = Signal(int, int)     # 已下载字节, 总字节（总未知时为 0）
    stage = Signal(str, str)        # downloading / ready / failed, 说明文字

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._busy = False
        self._work: Path | None = None
        self.mirrors: tuple[str, ...] = ()   # 用户自填的加速前缀，空就走直连

    @property
    def busy(self) -> bool:
        return self._busy

    def start(self, url: str, mirrors: tuple[str, ...] = ()) -> None:
        if self._busy or not url:
            return
        self._busy = True
        self.mirrors = tuple(mirrors)
        threading.Thread(target=self._run, args=(url,), daemon=True).start()

    def _run(self, url: str) -> None:
        try:
            target = install_dir()
            if target is None:
                self.stage.emit("failed", "开发模式下不支持自动安装")
                return
            if self.mirrors:
                self.stage.emit("downloading", "正在测速选源…")
            self.stage.emit("downloading", "正在下载新版本…")
            package = self._download(url)
            self.stage.emit("downloading", "正在解压…")
            fresh = self._unpack(package)
            self._spawn_replacer(fresh, target, args=sys.argv[1:])
            self.stage.emit("ready", "更新已就绪，正在重启")
        except Exception as exc:  # 网络、权限、磁盘，一律退回「手动下载」
            self.stage.emit("failed", f"自动更新失败：{exc}")
        finally:
            self._busy = False

    # ---------------- 内部步骤 ----------------
    def _download(self, url: str) -> Path:
        self._work = Path(tempfile.mkdtemp(prefix="nosleep-update-"))
        suffix = ".exe" if url.lower().endswith(".exe") else ".zip"
        package = self._work / f"package{suffix}"
        # 进度回调跑在下载线程里，用信号发回 UI 线程
        download_file(
            url,
            package,
            extra_mirrors=self.mirrors,
            parts=16,
            progress=lambda done, total: self.progress.emit(done, total),
        )
        return package

    def _unpack(self, package: Path) -> Path:
        assert self._work is not None
        fresh = self._work / "new"
        fresh.mkdir(parents=True, exist_ok=True)
        if package.suffix.lower() == ".zip":
            with zipfile.ZipFile(package) as zf:
                zf.extractall(fresh)
            # 有的压缩工具会多套一层目录，往下找真正的 exe
            if not (fresh / "nosleep.exe").exists():
                for child in fresh.iterdir():
                    if child.is_dir() and (child / "nosleep.exe").exists():
                        return child
                raise RuntimeError("压缩包里没有 nosleep.exe")
            return fresh
        # 单文件 exe：只换本体，_internal 保持不动
        (fresh / "nosleep.exe").write_bytes(package.read_bytes())
        return fresh

    def _spawn_replacer(
        self, fresh: Path, target: Path, pid: int | None = None, args: list[str] | None = None
    ) -> None:
        assert self._work is not None
        script = self._work / "apply.ps1"
        log = self._work / "update.log"
        # 原来怎么启动的就怎么启动回去：托盘里待命的那份不该因为更新把窗口弹出来
        arg_line = " ".join(f'"{a}"' if " " in a else a for a in (args or []))
        start = f'Start-Process -FilePath "{target / "nosleep.exe"}" -WorkingDirectory "{target}"'
        if arg_line:
            start += f' -ArgumentList \'{arg_line}\''
        # 这个环境有时 PATH 被裁得只剩一半，robocopy 这种系统工具也可能找不到，写死绝对路径
        robocopy = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "robocopy.exe")
        script.write_text(
            "\n".join(
                [
                    '$ErrorActionPreference = "SilentlyContinue"',
                    f'$log = "{log}"',
                    f'"== 覆盖安装到 {target}" | Out-File $log -Encoding utf8',
                    # 等本进程真的退出，否则覆盖 exe 会失败
                    f"while (Get-Process -Id {pid if pid is not None else os.getpid()} -ErrorAction SilentlyContinue) {{ Start-Sleep -Milliseconds 400 }}",
                    "Start-Sleep -Milliseconds 800",
                    f'& "{robocopy}" "{fresh}" "{target}" /E /R:2 /W:1 /NFL /NDL /NJH /NJS | Out-Null',
                    '"robocopy exit=$LASTEXITCODE" | Out-File $log -Append -Encoding utf8',
                    start,
                ]
            ),
            # 带 BOM：PowerShell 5.1 不认无 BOM 的 UTF-8，中文会变乱码
            encoding="utf-8-sig",
        )
        # 只用 CREATE_NO_WINDOW：加 DETACHED_PROCESS 反而让 PowerShell 起来后什么都不做（exit 0）
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        subprocess.Popen(
            [
                _powershell(),
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-WindowStyle",
                "Hidden",
                "-File",
                str(script),
            ],
            creationflags=flags,
            close_fds=True,
        )