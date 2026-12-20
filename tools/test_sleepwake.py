"""验「睡眠也响」的第二道保险：计划任务能不能排上、能不能真的带唤醒。

测试用独立任务名 nosleep-wake-test，不碰正在运行的程序那个 nosleep-wake。
"""
from __future__ import annotations

import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from nosleep import waketask  # noqa: E402
from nosleep.wake import WAKE_LEAD  # noqa: E402

waketask.TASK_NAME = "nosleep-wake-test"
PS = waketask.POWERSHELL
NAME = "nosleep-wake-test"
ok_count = 0


def check(label: str, condition: bool, detail: str = "") -> None:
    global ok_count
    mark = "✓" if condition else "✗"
    print(f"{mark} {label}" + (f"  {detail}" if detail else ""))
    if condition:
        ok_count += 1


def query() -> str:
    done = subprocess.run(
        [PS, "-NoProfile", "-NonInteractive", "-Command",
         f"$t = Get-ScheduledTask -TaskName '{NAME}' -ErrorAction SilentlyContinue; "
         f"if ($t) {{ 'WAKE=' + $t.Settings.WakeToRun; "
         f"'TIME=' + ($t.Triggers | ForEach-Object {{ $_.StartBoundary }}) ; "
         f"'DAYS=' + (($t.Triggers[0].DaysOfWeek)) }} else {{ 'MISSING' }}"],
        capture_output=True, text=True, timeout=30,
    )
    return (done.stdout or "").strip().replace("\r", "")


def main() -> None:
    task = waketask.WakeTask()
    check("PowerShell 可用", task.available)

    tomorrow = (datetime.now() + timedelta(days=1)).replace(hour=13, minute=50, second=0, microsecond=0)
    weekdays = (0, 1, 2, 3, 4, 5)
    first = task.ensure(tomorrow, weekdays)
    check("注册计划任务", first, task.last_error)

    info = query()
    check("任务里 WakeToRun 为 True", "WAKE=True" in info, info.replace("\n", " | "))
    time_line = next((line[5:] for line in info.splitlines() if line.startswith("TIME=")), "")
    expect = (tomorrow - WAKE_LEAD).strftime("%H:%M")
    check(f"触发时间 = {expect}（提前 2 分钟）", expect in time_line, time_line)
    # DaysOfWeek 是位掩码：周日 1、周一 2、周二 4 … 周六 64，周一到六正好 126
    days_line = next((line[5:] for line in info.splitlines() if line.startswith("DAYS=")), "")
    check("星期跟着勾选走（周一到周六 = 126）", days_line.strip() == "126", days_line)

    # 同样的参数再来一次应该直接命中缓存，不起 PowerShell（快）
    import time as _time
    start = _time.monotonic()
    second = task.ensure(tomorrow, weekdays)
    cost = _time.monotonic() - start
    check("重复排同一时间走缓存（<50ms）", second and cost < 0.05, f"{cost * 1000:.0f}ms")

    # 改时间要重排
    later = tomorrow.replace(hour=14, minute=0)
    third = task.ensure(later, weekdays)
    check("改时间后重新排上", third, task.last_error)
    expect2 = (later - WAKE_LEAD).strftime("%H:%M")
    new_time = next((line[5:] for line in query().splitlines() if line.startswith("TIME=")), "")
    check(f"新触发时间 = {expect2}", expect2 in new_time, new_time)

    # 当场验证用的 probe
    ok, err = task.probe(40)
    check("probe 能排一次性唤醒任务", ok, err)
    check("probe 后清掉缓存等主循环重排", task.armed_key is None)

    task.remove()
    check("remove 之后任务消失", "MISSING" in query(), query().replace("\n", " | "))

    print()
    if ok_count == 11:
        print("RESULT OK 睡眠唤醒计划任务")
    else:
        print(f"RESULT FAIL {ok_count}/11")


if __name__ == "__main__":
    main()
