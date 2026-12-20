"""实测一批 GitHub 加速镜像在**本机网络**下能不能用、有多快。

为什么单独跑一遍：镜像是第三方公益反代，生死无常，凭记忆写进代码里迟早踩空。
用法：.venv\\Scripts\\python.exe -u tools\\probe_mirrors.py
"""
from __future__ import annotations

import ssl
import statistics
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

TARGET = "https://github.com/hyx1081487532/nosleep/releases/download/v1.2.2/nosleep-portable.zip"

PREFIXES = [
    "",                                  # GitHub 直连，作为基准
    "https://ghproxy.link/",
    "https://gh.jasonzeng.dev/",
    "https://gh.zzz.run/",
    "https://ghproxy.020527.xyz/",
    "https://gh-proxy.org/",
    "https://ghproxy.cfd/",
    "https://gh.6yit.com/",
    "https://ghproxy.imciel.com/",
    "https://github-proxy.kodono.info/",
    "https://gitproxy.click/",
    "https://gh.ddlc.top/",
    "https://gh.404.gg/",
    "https://ghproxy.cxkpro.top/",
    "https://gh.xxooo.cf/",
]


def context() -> ssl.SSLContext:
    try:
        import truststore

        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except Exception:
        return ssl.create_default_context()


def probe(prefix: str) -> tuple[str, str, float, int, bool]:
    url = prefix + TARGET
    headers = {"User-Agent": "nosleep-probe", "Range": "bytes=0-262143"}  # 抓 256KB 量个真速度
    started = time.monotonic()
    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=8, context=context()) as resp:
            status = resp.status
            first = time.monotonic() - started
            total = 0
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                total += len(chunk)
            elapsed = max(time.monotonic() - started, 1e-6)
            speed = total / elapsed / 1024
            ranged = resp.headers.get("Content-Range") is not None
            return prefix, f"OK {status}", first, int(speed), ranged
    except Exception as exc:  # noqa: BLE001
        return prefix, f"{type(exc).__name__}: {str(exc)[:40]}", -1.0, 0, False


def main() -> int:
    print(f"目标：{TARGET}\n范围：每源抓 256KB，8 秒超时\n")
    rows = []
    with ThreadPoolExecutor(max_workers=len(PREFIXES)) as pool:
        for row in pool.map(probe, PREFIXES):
            rows.append(row)
            prefix, state, first, speed, ranged = row
            name = prefix or "（直连 github.com）"
            if first >= 0:
                print(f"✓ {name:34s} 首字节 {first*1000:7.0f}ms  速度 {speed:6d}KB/s  分段={ranged}")
            else:
                print(f"✗ {name:34s} {state}")
    ok = [r for r in rows if r[2] >= 0]
    print()
    if ok:
        ok.sort(key=lambda r: -r[3])
        print("按 256KB 实测速度排序：")
        for i, (prefix, _, first, speed, _) in enumerate(ok, 1):
            print(f"  {i}. {(prefix or '直连'):34s} {speed:6d}KB/s")
        speeds = [r[3] for r in ok]
        print(f"\n可用 {len(ok)}/{len(PREFIXES)}，最快 {max(speeds)}KB/s，中位 {int(statistics.median(speeds))}KB/s")
    else:
        print("一个都不通——这台机器只能走别的办法")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
