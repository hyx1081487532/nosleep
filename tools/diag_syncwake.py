"""查 _sync_wake 到底有没有排上计划任务。"""
from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from nosleep.config import Config  # noqa: E402
from nosleep.scheduler import AlarmScheduler  # noqa: E402
from nosleep.sleepguard import SleepGuard  # noqa: E402
from nosleep.wake import WakeTimer  # noqa: E402
from nosleep.waketask import WakeTask  # noqa: E402

config = Config()
timer = WakeTimer()
task = WakeTask()
scheduler = AlarmScheduler(config, SleepGuard(), timer, task)
print("timer 可用", timer.available, "| task 可用", task.available)
print("下一次叫醒", scheduler.next_alarm())
try:
    scheduler.tick()
except Exception as exc:
    print("tick 抛异常：", type(exc).__name__, exc)
time.sleep(4)
print("内核定时器 armed_for =", timer.armed_for)
print("计划任务 armed_key =", task.armed_key, "错误 =", task.last_error or "无")
