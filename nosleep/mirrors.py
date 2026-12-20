"""GitHub 下载镜像：候选地址 + 运行时测速排序。

为什么不在代码里写死「用 ghproxy」：这些是第三方公益反代，域名一年能死一半。
所以候选只当"待测名单"，每次更新时并发抓一小段量速度，谁通用谁、谁快先用谁，
全都不通就老老实实直连 GitHub。用户还能在配置里填自己的前缀，优先级最高。
"""
from __future__ import annotations

import ssl
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

UA = "nosleep-updater"

# 待测名单：只对 github.com 的链接有意义（Release 资产也是这个域名）
MIRRORS = (
    "https://gh-proxy.org/",
    "https://ghproxy.cfd/",
    "https://ghproxy.link/",
    "https://gitproxy.click/",
    "https://gh-proxy.net/",
    "https://ghfast.top/",
    "https://ghproxy.net/",
    "https://gh-proxy.com/",
    "https://hub.gitmirror.com/",
    "https://github.moeyy.xyz/",
    "https://gh.llkk.cc/",
    "https://ghproxy.cc/",
    "https://cf.ghproxy.cc/",
    "https://gh.xxooo.cf/",
    "https://gh.ddlc.top/",
    "https://ghproxy.imciel.com/",
    "https://ghps.cc/",
)

SAMPLE = 128 * 1024      # 测速只抓 128KB，够判断快慢又不浪费流量


@dataclass
class Source:
    url: str
    speed: int           # 实测 KB/s
    ranged: bool         # 支不支持 Range（能不能分段并行）
    size: int            # 声称的文件总长（用来核对镜像是否给错东西）

    @property
    def label(self) -> str:
        for prefix in MIRRORS:
            if self.url.startswith(prefix):
                return prefix.rstrip("/").replace("https://", "")
        return "GitHub 直连"


def _context() -> ssl.SSLContext:
    try:
        import truststore

        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except Exception:
        return ssl.create_default_context()


def candidates(url: str, extra: tuple[str, ...] = ()) -> list[str]:
    """生成「直连 + 各镜像」的候选，用户自填的排最前。非 GitHub 链接不代理。"""
    if "://github.com/" not in url:
        return [url]
    ordered: list[str] = []
    for prefix in (*extra, *MIRRORS):
        prefix = prefix.strip()
        if not prefix:
            continue
        if not prefix.startswith(("http://", "https://")):
            prefix = "https://" + prefix
        if not prefix.endswith("/"):
            prefix += "/"
        if prefix + url not in ordered:
            ordered.append(prefix + url)
    ordered.append(url)                  # 直连永远垫底兜住
    return ordered


def _measure(url: str, timeout: float) -> Source | None:
    started = time.monotonic()
    try:
        req = urllib.request.Request(
            url, headers={"User-Agent": UA, "Range": f"bytes=0-{SAMPLE - 1}"}
        )
        with urllib.request.urlopen(req, timeout=timeout, context=_context()) as resp:
            total = len(resp.read())
    except Exception:
        return None
    elapsed = max(time.monotonic() - started, 1e-6)
    if total < 1024:                     # 只回来一个错误页，当不通
        return None
    return Source(url=url, speed=int(total / elapsed / 1024), ranged=True, size=0)


def rank(url: str, extra: tuple[str, ...] = (), timeout: float = 6.0) -> list[Source]:
    """并发测速，返回能用的源（快的在前）。一个都不通时返回空列表。"""
    urls = candidates(url, extra)
    found: list[Source] = []
    lock = threading.Lock()

    def job(candidate: str) -> None:
        source = _measure(candidate, timeout)
        if source:
            with lock:
                found.append(source)

    with ThreadPoolExecutor(max_workers=min(12, len(urls))) as pool:
        list(pool.map(job, urls))
    found.sort(key=lambda s: -s.speed)
    return found
