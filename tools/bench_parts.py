"""测不同分段数下 70MB 包的实际耗时，决定默认 parts。

单连接实测只有 113KB/s，说明 GitHub 限的是**每连接**，
分段数才是真正影响速度的旋钮。跑法：.venv\\Scripts\\python.exe -u tools\\bench_parts.py
"""
from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nosleep.download import download  # noqa: E402

URL = "https://github.com/hyx1081487532/nosleep/releases/download/v1.2.2/nosleep-portable.zip"


def main() -> int:
    work = Path(tempfile.mkdtemp(prefix="nosleep-bench-"))
    print(f"临时目录：{work}\n")
    results = []
    for parts in (6, 12, 16, 24):
        dest = work / f"p{parts}.zip"
        started = time.monotonic()
        try:
            download(URL, dest, parts=parts)
        except Exception as exc:  # noqa: BLE001
            print(f"parts={parts:2d}  失败：{exc}")
            continue
        elapsed = time.monotonic() - started
        size = dest.stat().st_size
        speed = size / elapsed / 1024 / 1024
        results.append((parts, elapsed, speed, size))
        print(f"parts={parts:2d}  {elapsed:6.1f}s  {speed:5.2f}MB/s  大小 {size/1024/1024:.1f}MB")
        dest.unlink()

    print()
    if results:
        best = min(results, key=lambda r: r[1])
        print(f"最快：parts={best[0]}（{best[1]:.1f}s，{best[2]:.2f}MB/s）")
        for parts, elapsed, speed, _ in results:
            print(f"  {parts:2d} 段 → {speed:5.2f}MB/s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
