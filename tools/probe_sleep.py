"""实测：排一个 14 秒后的唤醒任务，让电脑真睡下去，看它能不能自己醒。

结果写到 build/sleep-probe.log，醒来（或失败）都留记录。
"""
from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from nosleep.wake import suspend_system  # noqa: E402
from nosleep.waketask import WakeTask  # noqa: E402

LOG = ROOT / "build" / "sleep-probe.log"
DELAY = 14


def say(text: str) -> None:
    with LOG.open("a", encoding="utf-8") as handle:
        handle.write(f"{datetime.now():%H:%M:%S} {text}\n")


def main() -> None:
    LOG.write_text("", encoding="utf-8")
    task = WakeTask()
    ok, error = task.probe(DELAY)
    say(f"计划任务排 {DELAY} 秒后唤醒：{'成功' if ok else '失败 ' + error}")
    if not ok:
        return
    say("3 秒后睡")
    import time

    time.sleep(3)
    before = datetime.now()
    say("调用 SetSuspendState")
    started = time.monotonic()
    suspend_system()
    wall = (datetime.now() - before).total_seconds()
    spend = time.monotonic() - started
    say(f"回来了：墙钟过了 {wall:.1f}s，单调钟过了 {spend:.1f}s")
    say("结论：" + ("自己醒了 ✓" if wall >= DELAY - 4 else "没睡着或没睡够，唤醒速度可疑"))


if __name__ == "__main__":
    main()
