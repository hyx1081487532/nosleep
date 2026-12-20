"""分片多线程下载（HTTP Range），思路照 PCL2 的下载引擎：
大文件切段并行拉、小文件老实单线程、失败自动重试、最后拼起来校验总长度。

为什么不用 urllib 一把流：单连接在校园网/代理下经常只给几十 KB/s，
而 70MB 的安装包一把流断了就得重来。分段之后每段独立重试，
同时占满带宽，速度差别很直观。

关于镜像（2026-12 实测，校园网）：把 70MB 切成 16 段分给「直连 + gh-proxy.org」
混着拉，反而比纯直连慢 3 倍（81.7s vs 28.1s）——镜像吃不住并发段，超时重试
把整体拖死。所以这里不做混源，"选最快的一个源，整段用它"才是对的做法。
"""
from __future__ import annotations

import os
import ssl
import threading
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import mirrors as mirror_mod

UA = "nosleep-updater"
BLOCK = 256 * 1024          # 每次读 256KB，进度刷新够细又不至于太碎
MIN_PART_SIZE = 4 * 1024 * 1024  # 小于 4MB 不值得切，切了反而慢
MAX_PARTS = 16              # 实测 16 段最快（2.5MB/s），24 段反而回落


def _ssl_context() -> ssl.SSLContext:
    """系统证书库优先，本机代理证书 Python 自带 CA 认不出来。"""
    try:
        import truststore

        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except Exception:
        return ssl.create_default_context()


def _request(url: str, headers: dict | None = None) -> urllib.request.Request:
    merged = {"User-Agent": UA}
    merged.update(headers or {})
    return urllib.request.Request(url, headers=merged)


def probe(url: str, timeout: int = 15) -> tuple[int, bool]:
    """返回 (文件大小, 是否支持分片)。大小未知时给 0。"""
    try:
        with urllib.request.urlopen(_request(url), timeout=timeout, context=_ssl_context()) as resp:
            length = int(resp.headers.get("Content-Length") or 0)
            return length, "bytes" in (resp.headers.get("Accept-Ranges") or "").lower()
    except Exception:
        return 0, False


def _part_count(size: int, wanted: int) -> int:
    if size <= 0:
        return 1
    by_size = size // MIN_PART_SIZE
    return max(1, min(wanted, MAX_PARTS, by_size or 1))


def download(
    url: str,
    dest: Path,
    parts: int = 12,
    progress=None,
    timeout: int = 30,
    retries: int = 3,
) -> Path:
    """下载到 dest，progress(已下载字节, 总字节) 会被多线程调用，传进来的回调要自己保证线程安全。"""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    size, ranged = probe(url, timeout=timeout)
    count = _part_count(size, parts) if ranged else 1
    if count <= 1:
        _single(url, dest, size, progress, timeout)
    else:
        _multi(url, dest, size, count, progress, timeout, retries)
    got = dest.stat().st_size
    if size and got != size:
        raise RuntimeError(f"下载不完整：{got}/{size} 字节")
    return dest


def download_best(
    url: str,
    dest: Path,
    extra_mirrors: tuple[str, ...] = (),
    parts: int = 16,
    progress=None,
    timeout: int = 30,
    retries: int = 3,
) -> Path:
    """从「直连 + 各镜像」里挑最快的那个，整段用它下；失败再退回直连。

    默认不探测镜像：实测镜像比直连慢，探测反而白等 7 秒。
    只有两种情况才去翻镜像——用户自己填了前缀，或者直连根本探不通。
    """
    chosen = url
    if extra_mirrors:
        ranked = mirror_mod.rank(url, extra_mirrors)
        if ranked:
            chosen = ranked[0].url
    else:
        size, _ = probe(url, timeout=timeout)
        if not size:                     # 直连不通（被墙/断开）才考虑镜像
            ranked = mirror_mod.rank(url)
            if ranked:
                chosen = ranked[0].url
    try:
        return download(chosen, dest, parts=parts, progress=progress, timeout=timeout, retries=retries)
    except Exception:
        if chosen != url:
            return download(url, dest, parts=parts, progress=progress, timeout=timeout, retries=retries)
        raise


def _single(url, dest: Path, size: int, progress, timeout: int) -> None:
    done = 0
    with urllib.request.urlopen(_request(url), timeout=timeout, context=_ssl_context()) as resp:
        with open(dest, "wb") as fp:
            while True:
                chunk = resp.read(BLOCK)
                if not chunk:
                    break
                fp.write(chunk)
                done += len(chunk)
                if progress:
                    progress(done, size)


def _multi(url, dest: Path, size: int, count: int, progress, timeout: int, retries: int) -> None:
    step = size // count
    spans = []
    for index in range(count):
        start = index * step
        end = size - 1 if index == count - 1 else (index + 1) * step - 1
        spans.append((start, end))

    counter = {"done": 0}
    lock = threading.Lock()

    def add(n: int) -> None:
        if not progress:
            return
        with lock:
            counter["done"] += n
            current = counter["done"]
        progress(current, size)

    def fetch(index: int, start: int, end: int) -> Path:
        path = dest.with_suffix(dest.suffix + f".part{index}")
        last_error: Exception | None = None
        for _ in range(retries):
            try:
                with urllib.request.urlopen(
                    _request(url, {"Range": f"bytes={start}-{end}"}), timeout=timeout, context=_ssl_context()
                ) as resp:
                    with open(path, "wb") as fp:
                        while True:
                            chunk = resp.read(BLOCK)
                            if not chunk:
                                break
                            fp.write(chunk)
                            add(len(chunk))
                if path.stat().st_size == end - start + 1:
                    return path
                raise RuntimeError("分片长度不符")
            except Exception as exc:  # 单段失败不影响其他段，重试这一段就行
                last_error = exc
                if path.exists():
                    path.unlink()
        raise RuntimeError(f"第 {index + 1} 段下载失败：{last_error}")

    with ThreadPoolExecutor(max_workers=count) as pool:
        futures = [pool.submit(fetch, i, s, e) for i, (s, e) in enumerate(spans)]
        results = []
        try:
            for future in futures:
                results.append(future.result())
        except Exception:
            for future in futures:
                future.cancel()
            raise

    with open(dest, "wb") as out:
        for path in results:
            with open(path, "rb") as fp:
                while True:
                    chunk = fp.read(BLOCK)
                    if not chunk:
                        break
                    out.write(chunk)
            os.remove(path)
