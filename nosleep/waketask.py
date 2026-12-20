"""系统级的「到点把电脑叫醒」：注册一个带 WakeToRun 的计划任务。

为什么光有进程里的 WaitableTimer 不够：这台机器只有 S0 低电量待机（Modern
Standby），系统在 DRIPS 里对普通进程的唤醒定时器经常不认，只让「重要唤醒
定时器」生效；电池供电时还会被电源策略整个禁掉。计划任务是系统自己的东西，
WakeToRun 在待机里算正式唤醒请求，比进程定时器稳，而且程序没运行时也留着。

代价是得跟着用户改的时间同步：每次改时间/改星期都重注册一次，平时缓存住不重复调。
"""
from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime, timedelta

from .wake import WAKE_LEAD

TASK_NAME = "nosleep-wake"
POWERSHELL = r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"
_NO_WINDOW = 0x08000000  # 别弹黑框
_DAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")

_BASE = """
$ErrorActionPreference = 'Stop'
$name = '{name}'
$act = New-ScheduledTaskAction -Execute 'cmd.exe' -Argument '/c exit'
$set = New-ScheduledTaskSettingsSet -WakeToRun -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
"""

_DAILY = """
$trg = New-ScheduledTaskTrigger -Weekly -DaysOfWeek {days} -At '{hhmm}'
Register-ScheduledTask -TaskName $name -Action $act -Trigger $trg -Settings $set -Force | Out-Null
Write-Output 'OK'
"""

_ONCE = """
$trg = New-ScheduledTaskTrigger -Once -At '{stamp}'
Register-ScheduledTask -TaskName $name -Action $act -Trigger $trg -Settings $set -Force | Out-Null
Write-Output 'OK'
"""


class WakeTask:
    """维护计划任务 nosleep-wake。"""

    def __init__(self) -> None:
        self._armed_key: tuple | None = None
        self.last_error = ""
        self._available = sys.platform == "win32" and os.path.exists(POWERSHELL)

    @property
    def available(self) -> bool:
        return self._available

    @property
    def armed_key(self) -> tuple | None:
        return self._armed_key

    def _run(self, script: str) -> tuple[bool, str]:
        if not self._available:
            return False, "找不到 PowerShell"
        try:
            done = subprocess.run(
                [POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script],
                capture_output=True,
                text=True,
                timeout=25,
                creationflags=_NO_WINDOW,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            return False, str(exc)
        if "OK" in (done.stdout or ""):
            return True, ""
        message = (done.stderr or "").strip().splitlines()
        return False, (message[-1] if message else f"返回码 {done.returncode}")

    def ensure(self, when: datetime, weekdays: tuple[int, ...]) -> bool:
        """把任务排到 when 之前 WAKE_LEAD，星期跟着用户的勾选走。"""
        wake_at = when - WAKE_LEAD
        days = tuple(sorted({d for d in weekdays if 0 <= d <= 6})) or (0, 1, 2, 3, 4)
        key = (wake_at.strftime("%H:%M"), days)
        if self._armed_key == key:
            return True
        script = _BASE.format(name=TASK_NAME) + _DAILY.format(
            days=",".join(_DAY_NAMES[d] for d in days),
            hhmm=wake_at.strftime("%H:%M"),
        )
        ok, error = self._run(script)
        if ok:
            self._armed_key = key
            self.last_error = ""
        else:
            self.last_error = error
        return ok

    def probe(self, seconds: int = 25) -> tuple[bool, str]:
        """临时排一个 seconds 秒后的一次性唤醒任务，用来当场验证能不能醒。"""
        stamp = (datetime.now() + timedelta(seconds=seconds)).strftime("%Y-%m-%d %H:%M:%S")
        script = _BASE.format(name=TASK_NAME) + _ONCE.format(stamp=stamp)
        ok, error = self._run(script)
        if ok:
            self._armed_key = None  # 等主循环重新排回日常那个
        return ok, error

    def remove(self) -> None:
        if not self._available:
            return
        script = (
            f"$ErrorActionPreference = 'SilentlyContinue'\n"
            f"Unregister-ScheduledTask -TaskName '{TASK_NAME}' -Confirm:$false\n"
            f"Write-Output 'OK'\n"
        )
        self._run(script)
        self._armed_key = None
