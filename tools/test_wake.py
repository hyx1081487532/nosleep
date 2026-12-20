"""验证睡眠唤醒的调度逻辑（不真的让电脑睡）。

真的「睡下去还能醒」只能靠真机睡一次，脚本这层能验的是：
定时器设得对不对、改时间会不会跟着改、今天不响会不会顺延、关掉开关会不会撤。
"""
from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from nosleep.scheduler import AlarmScheduler  # noqa: E402
from nosleep.sleepguard import SleepGuard  # noqa: E402
from nosleep.wake import WAKE_LEAD, WakeTimer  # noqa: E402


class FakeConfig:
    def __init__(self, **values):
        self.data = {
            "start_time": "13:50",
            "end_time": "13:57",
            "weekdays": [0, 1, 2, 3, 4, 5],
            "wake_from_sleep": True,
            "skip_date": "",
        }
        self.data.update(values)

    def get(self, key, default=None):
        return self.data.get(key, default)

    def set(self, key, value):
        self.data[key] = value

    def save(self):
        pass


class SpyWake(WakeTimer):
    """不上真定时器，只记下被要求设在什么时候。"""

    def __init__(self):
        self.calls = []
        self._armed = None

    @property
    def armed_for(self):
        return self._armed

    def arm(self, when):
        self.calls.append(when)
        self._armed = when
        return True

    def disarm(self):
        self.calls.append(None)
        self._armed = None


def show(label: str, got, want) -> bool:
    ok = got == want
    print(f"{'✓' if ok else '✗'} {label}: {got}（期望 {want}）")
    return ok


def main() -> None:
    results = []
    now = datetime.now()

    # 1) 正常：设到下一次叫醒，内部提前两分钟
    config = FakeConfig()
    spy = SpyWake()
    scheduler = AlarmScheduler(config, SleepGuard(), spy)
    scheduler._sync_wake(now)
    target = scheduler.next_alarm(now)
    results.append(show("设到下一次叫醒", spy.armed_for, target))
    real = WakeTimer()
    armed = real.arm(target) if target else False
    print(f"  内核层 arm 返回: {armed}  错误: {real.last_error or '无'}")
    print(f"  实际唤醒时刻: {target - WAKE_LEAD if target else '?'}（提前 {WAKE_LEAD}）")
    real.close()
    results.append(armed)

    # 2) 已设同一个点：不该重复设置
    before = len(spy.calls)
    scheduler._sync_wake(now)
    results.append(show("同一个点不重复设置", len(spy.calls), before))

    # 3) 今天按了「今天不响」：应顺延到下一次（先把今天本身算成要响的日子）
    config.set("weekdays", [now.weekday()])
    scheduler._sync_wake(now)
    config.set("skip_date", now.strftime("%Y-%m-%d"))
    scheduler._sync_wake(now)
    later = scheduler.next_alarm(now + timedelta(days=1))
    results.append(show("今天不响就顺延", spy.armed_for, later))
    print(f"  今天周{now.weekday() + 1}，顺延后落在 {later:%m-%d %H:%M}")

    # 4) 关掉开关：撤掉定时器
    config.set("wake_from_sleep", False)
    scheduler._sync_wake(now)
    results.append(show("关闭后撤掉定时器", spy.armed_for, None))

    # 5) 改时间：重新对准
    config.set("wake_from_sleep", True)
    config.set("skip_date", "")
    config.set("start_time", "14:10")
    scheduler._sync_wake(now)
    results.append(show("改时间后重新对准", spy.armed_for, scheduler.next_alarm(now)))

    print("\nRESULT", "OK" if all(results) else "FAIL", f"{sum(results)}/{len(results)}")


if __name__ == "__main__":
    main()