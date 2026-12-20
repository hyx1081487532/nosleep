"""验证下载与覆盖安装两条链路。

下载：真去 GitHub 拉 v1.2.2 的便携包，看分片能不能拼回原本大小、速度多少。
安装：在 build/updtest 沙箱里放假的安装目录，跑替换脚本，检查
      新 exe、_internal 都换掉了，而 music/ video/ 这两个用户目录没被误删。
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(r"D:\nosleep")
sys.path.insert(0, str(ROOT))

from nosleep.download import download, probe  # noqa: E402
from nosleep.updater import UpdateChecker, UpdateInstaller, _powershell  # noqa: E402

SANDBOX = Path(tempfile.mkdtemp(prefix="nosleep-instest-"))


def test_download() -> bool:
    checker = UpdateChecker()
    checker.check_async()
    for _ in range(80):
        time.sleep(0.5)
        if not checker.busy:
            break
    url = checker.asset_url
    print(f"[检查] {url or '(没拿到资产地址)'}")
    if not url:
        return False
    size, ranged = probe(url)
    print(f"[探测] {size / 1048576:.1f}MB 支持分片={ranged}")
    work = Path(tempfile.mkdtemp(prefix="nosleep-dltest-"))
    dest = work / "pkg.zip"
    marks = []
    started = time.time()
    download(url, dest, parts=16, progress=lambda d, t: marks.append(d))
    used = time.time() - started
    got = dest.stat().st_size
    speed = got / 1048576 / max(used, 0.01)
    ok = got == size and size > 0
    print(f"[下载] {got / 1048576:.1f}MB / 声明 {size / 1048576:.1f}MB 用时 {used:.1f}s 平均 {speed:.1f}MB/s")
    print(f"[下载] 进度回调 {len(marks)} 次，大小一致={ok}，残留分片={len(list(work.glob('*.part*')))}")
    shutil.rmtree(work, ignore_errors=True)
    return ok


def test_install() -> bool:
    print(f"[安装] 沙箱 {SANDBOX}")
    target = SANDBOX / "target"
    fresh = SANDBOX / "new"
    for sub in ("_internal", "music", "video"):
        (target / sub).mkdir(parents=True)
    shutil.copy2(r"C:\Windows\System32\where.exe", target / "nosleep.exe")
    (target / "music" / "keep.mp3").write_bytes(b"fake-music")
    (target / "video" / "keep.mp4").write_bytes(b"fake-video")
    (target / "_internal" / "old.txt").write_text("旧版本", encoding="utf-8")
    (fresh / "_internal").mkdir(parents=True)
    shutil.copy2(r"C:\Windows\System32\whoami.exe", fresh / "nosleep.exe")
    (fresh / "_internal" / "new.txt").write_text("新版本", encoding="utf-8")

    # 拿一个真的会在几秒后退出的进程冒充「旧程序」，脚本要等它退出才动手
    sleeper = subprocess.Popen([_powershell(), "-NoProfile", "-Command", "Start-Sleep -Seconds 3"])
    installer = UpdateInstaller()
    installer._work = SANDBOX / "work"
    installer._work.mkdir(parents=True, exist_ok=True)
    installer._spawn_replacer(fresh, target, pid=sleeper.pid, args=["--hidden"])

    old_size = Path(r"C:\Windows\System32\where.exe").stat().st_size
    replaced = False
    for _ in range(40):
        time.sleep(0.5)
        exe = target / "nosleep.exe"
        if (target / "_internal" / "new.txt").exists() and exe.stat().st_size != old_size:
            replaced = True
            break
    keep = (target / "music" / "keep.mp3").exists() and (target / "video" / "keep.mp4").exists()
    log = SANDBOX / "work" / "update.log"
    print(f"[安装] 新 exe 落位={replaced} 曲库/视频保留={keep}")
    if log.exists():
        print("[安装] 日志:", log.read_text(encoding="utf-8").strip().replace("\n", " | "))
    sleeper.kill()
    return replaced and keep


if __name__ == "__main__":
    ok_install = test_install()
    ok_download = test_download()
    print("RESULT", "OK" if (ok_install and ok_download) else "FAIL",
          f"install={ok_install} download={ok_download}")