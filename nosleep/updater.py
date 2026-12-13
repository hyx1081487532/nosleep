"""检查更新：读 GitHub 最新 release，比版本号，比自己新就提示。

不做「静默替换 exe」——没有代码签名的情况下自己覆盖自己很容易把程序弄坏，
所以这里的推送是「告诉你 + 一键打开下载页」，剩下的交给用户。
"""
from __future__ import annotations

import json
import ssl
import threading
import urllib.error
import urllib.request

from PySide6.QtCore import QObject, Signal

from . import __version__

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
    with urllib.request.urlopen(request, timeout=10, context=_ssl_context()) as resp:
        return json.loads(resp.read().decode("utf-8"))


def parse_version(text: str) -> tuple[int, ...]:
    digits: list[int] = []
    for chunk in str(text).lstrip("vV").split("."):
        number = "".join(ch for ch in chunk if ch.isdigit())
        digits.append(int(number) if number else 0)
    while len(digits) < 3:
        digits.append(0)
    return tuple(digits[:3])


class UpdateChecker(QObject):
    # status: newer / latest / failed
    result = Signal(str, str, str)  # status, version, url

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._busy = False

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
            if parse_version(latest) > parse_version(__version__):
                self.result.emit("newer", latest, url)
            else:
                self.result.emit("latest", latest or __version__, url)
        except Exception:
            self.result.emit("failed", __version__, "")
        finally:
            self._busy = False