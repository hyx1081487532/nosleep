"""选源下载自测：候选生成、测速排序、默认走直连、填了镜像会真的换源、真实下 70MB。

跑法：.venv\\Scripts\\python.exe -u tools\\test_multisource.py
"""
from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nosleep import download as dl  # noqa: E402
from nosleep import mirrors  # noqa: E402

URL = "https://github.com/hyx1081487532/nosleep/releases/download/v1.2.2/nosleep-portable.zip"
FAILS: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"{'✓' if ok else '✗'} {name}{('  ' + detail) if detail else ''}")
    if not ok:
        FAILS.append(name)


def main() -> int:
    # ---- 候选生成 ----
    cands = mirrors.candidates(URL)
    check("直连排在候选列表最后", cands[-1] == URL)
    check("候选中包含多个镜像", len(cands) > 5, f"{len(cands)} 个")
    check("候选无重复", len(cands) == len(set(cands)))
    check("非 GitHub 链接不被代理", mirrors.candidates("https://example.com/a.zip") == ["https://example.com/a.zip"])
    extra = mirrors.candidates(URL, ("gh.example.com",))
    check("用户自填镜像排最前且自动补协议与斜杠", extra[0] == "https://gh.example.com/" + URL, extra[0])

    # ---- 测速排序 ----
    started = time.monotonic()
    ranked = mirrors.rank(URL)
    print(f"  测速耗时 {time.monotonic() - started:.1f}s")
    for source in ranked:
        print(f"    {source.label:24s} {source.speed:6d}KB/s")
    check("测速至少返回一个可用源", bool(ranked))
    check("按速度降序", [s.speed for s in ranked] == sorted([s.speed for s in ranked], reverse=True))

    # ---- 选源逻辑（不打真流量，用替换后的 download 记录实际请求地址）----
    work = Path(tempfile.mkdtemp(prefix="nosleep-ms-test-"))
    calls: list[str] = []
    original = dl.download

    def spy(url, dest, **kwargs):
        calls.append(url)
        Path(dest).write_bytes(b"x")   # 只验证选中了哪个地址，不真下 70MB
        return Path(dest)

    dl.download = spy
    try:
        dl.download_best(URL, work / "plain.zip")
        check("不填镜像时只走直连", calls == [URL], str(calls))

        calls.clear()
        # 造一个「镜像 900KB/s、直连 100KB/s」的假测速结果，确认真的会用镜像
        fake = [
            mirrors.Source(url="https://gh-proxy.org/" + URL, speed=900, ranged=True, size=0),
            mirrors.Source(url=URL, speed=100, ranged=True, size=0),
        ]
        original_rank = dl.mirror_mod.rank
        dl.mirror_mod.rank = lambda *args, **kwargs: fake
        try:
            dl.download_best(URL, work / "extra.zip", extra_mirrors=("https://gh-proxy.org/",))
        finally:
            dl.mirror_mod.rank = original_rank
        check("镜像更快时会换成镜像地址", calls and calls[0].startswith("https://gh-proxy.org/"), str(calls))

        calls.clear()
        dl.mirror_mod.rank = lambda *args, **kwargs: []
        try:
            dl.download_best(URL, work / "dead.zip", extra_mirrors=("https://gh-proxy.org/",))
        finally:
            dl.mirror_mod.rank = original_rank
        check("镜像全挂时退回直连", calls == [URL], str(calls))
    finally:
        dl.download = original

    # ---- 真实下载：16 段直连，核对大小与残留 ----
    expect, _ = dl.probe(URL)
    target = work / "real.zip"
    started = time.monotonic()
    dl.download_best(URL, target)
    elapsed = time.monotonic() - started
    size = target.stat().st_size
    print(f"\n  16 段直连：{elapsed:.1f}s  {size/1024/1024:.1f}MB  {size/elapsed/1024/1024:.2f}MB/s")
    check("下载大小与服务器一致", size == expect and expect > 0, f"{size}/{expect}")
    check("没有残留分片", not list(work.glob("*.part*")))

    for path in work.iterdir():
        path.unlink()
    work.rmdir()

    print()
    if FAILS:
        print(f"FAILED {len(FAILS)}: {', '.join(FAILS)}")
        return 1
    print("RESULT OK 选源下载可用")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
