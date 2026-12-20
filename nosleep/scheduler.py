"""调度器：判断「现在该响了没有」，管着防休眠，也管睡眠中到点自动醒。"""
from __future__ import annotations

import threading
from datetime import datetime, timedelta

from PySide6.QtCore import QObject, Signal

from .config import Config, appdata_dir
from .sleepguard import SleepGuard
from .wake import WAKE_LEAD, WakeTimer
from .waketask import WakeTask

GUARD_LEAD = timedelta(minutes=5)  # 提前 5 分钟开始按住不休眠


def parse_hhmm(text: str, fallback: str) -> tuple[int, int]:
    for candidate in (text, fallback):
        try:
            hour, minute = str(candidate).strip().split(":")[:2]
            h, m = int(hour), int(minute)
            if 0 <= h <= 23 and 0 <= m <= 59:
                return h, m
        except (ValueError, AttributeError):
            continue
    return 13, 50


class AlarmScheduler(QObject):
    wake = Signal()
    finish = Signal()

    def __init__(
        self,
        config: Config,
        guard: SleepGuard,
        wake: WakeTimer | None = None,
        task: WakeTask | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._config = config
        self._guard = guard
        self._wake = wake
        self._task = task
        self._task_busy = False
        self._task_pending: tuple | None = None
        self._wake_retry_at: datetime | None = None
        self._wake_error = ""
        self._fired_date = ""
        self.running = False

    # ---------- 时间计算 ----------
    def window(self, now: datetime | None = None) -> tuple[datetime, datetime]:
        now = now or datetime.now()
        sh, sm = parse_hhmm(self._config.get("start_time"), "13:50")
        eh, em = parse_hhmm(self._config.get("end_time"), "13:57")
        start = now.replace(hour=sh, minute=sm, second=0, microsecond=0)
        end = now.replace(hour=eh, minute=em, second=0, microsecond=0)
        if end <= start:  # 跨零点也支持，比如 23:55 - 00:05
            end += timedelta(days=1)
        return start, end

    def weekday_enabled(self, now: datetime | None = None) -> bool:
        now = now or datetime.now()
        return now.weekday() in set(self._config.get("weekdays", [0, 1, 2, 3, 4]))

    def skipped_today(self) -> bool:
        return self._config.get("skip_date", "") == datetime.now().strftime("%Y-%m-%d")

    def next_alarm(self, now: datetime | None = None) -> datetime | None:
        now = now or datetime.now()
        for offset in range(0, 8):
            day = now + timedelta(days=offset)
            if day.weekday() not in set(self._config.get("weekdays", [0, 1, 2, 3, 4])):
                continue
            sh, sm = parse_hhmm(self._config.get("start_time"), "13:50")
            candidate = day.replace(hour=sh, minute=sm, second=0, microsecond=0)
            if candidate > now:
                return candidate
        return None

    def countdown_seconds(self, now: datetime | None = None) -> int:
        now = now or datetime.now()
        target = self.next_alarm(now)
        if target is None:
            return 0
        return max(0, int((target - now).total_seconds()))

    # ---------- 主循环 ----------
    def tick(self) -> None:
        now = datetime.now()
        self._sync_wake(now)
        start, end = self.window(now)
        in_window = start <= now < end
        enabled = self.weekday_enabled(now) and not self.skipped_today()

        should_hold = enabled and (start - GUARD_LEAD) <= now < end
        if should_hold:
            self._guard.hold()
        else:
            self._guard.release()
            if self.running:
                self.running = False
                self.finish.emit()
            return

        if in_window and self._fired_date != now.strftime("%Y-%m-%d"):
            self._fired_date = now.strftime("%Y-%m-%d")
            self.running = True
            self.wake.emit()
        elif not in_window and self.running:
            # 结束时间到了（或用户刚改过时间）
            self.running = False
            self.finish.emit()

    def mark_manual_stop(self) -> None:
        self.running = False

    # ---------- 睡眠唤醒 ----------
    def _sync_wake(self, now: datetime) -> None:
        """让内核里那颗唤醒定时器始终对准下一次叫醒。

        睡眠时 Python 根本不跑，所以这件事只能提前做；每 500ms 对一次是为了
        用户刚改完时间就能立刻重设，而不是等到明天。
        """
        if self._wake is None:
            return None
        if not bool(self._config.get("wake_from_sleep", True)):
            if self._wake.armed_for is not None:
                self._wake.disarm()
                self._log("已关闭睡眠唤醒，撤掉定时器")
            if self._task is not None and self._task.armed_key is not None:
                threading.Thread(target=self._task.remove, daemon=True).start()
                self._log("已关闭睡眠唤醒，撤掉计划任务")
            return None

        target = self.next_alarm(now)
        if target is not None and self.skipped_today() and target.date() == now.date():
            # 今天按了「今天不响」，那颗定时器就该指向下一次
            target = self.next_alarm(now + timedelta(days=1))
        if target is None:
            return None

        # 计划任务是第二道保险：S0 待机里系统常无视进程定时器，只认自己的任务
        self._sync_task(target)

        if self._wake.armed_for == target:
            return None
        if self._wake_retry_at is not None and now < self._wake_retry_at:
            return None

        if self._wake.arm(target):
            self._wake_retry_at = None
            self._wake_error = ""
            self._log(f"唤醒定时器已设：{target:%m-%d %H:%M}（提前 {int(WAKE_LEAD.total_seconds() // 60)} 分钟醒）")
        else:
            # 失败别每 500ms 重试，一分钟后再看；同一个错误只记一次，日志别被刷爆
            self._wake_retry_at = now + timedelta(minutes=1)
            if self._wake.last_error != self._wake_error:
                self._wake_error = self._wake.last_error
                self._log(f"唤醒定时器设置失败：{self._wake.last_error}")
        return None

    def _sync_task(self, target: datetime) -> None:
        """排计划任务要起一次 PowerShell（约 0.6 秒），不能卡在 500ms 的 tick 里。

        同一个时间只排一次：WakeTask 自己缓存成功过的 key，这里再挡一个「正在排」，
        免得 tick 每 500 毫秒都给系统塞一遍注册请求。
        """
        task = self._task
        if task is None or self._task_busy or not task.available:
            return
        weekdays = tuple(sorted({int(d) for d in self._config.get("weekdays", [0, 1, 2, 3, 4])})) or (0, 1, 2, 3, 4)
        key = ((target - WAKE_LEAD).strftime("%H:%M"), weekdays)
        if task.armed_key == key or self._task_pending == key:
            return
        self._task_pending = key

        def run() -> None:
            self._task_busy = True
            try:
                ok = task.ensure(target, weekdays)
                if ok:
                    self._log(f"计划任务已排：{key[0]} 自动唤醒（{target:%H:%M} 响）")
                else:
                    self._task_pending = None  # 让下一轮 tick 再试
                    self._log(f"计划任务设置失败：{task.last_error}")
            finally:
                self._task_busy = False

        threading.Thread(target=run, daemon=True).start()

    @staticmethod
    def _log(line: str) -> None:
        try:
            with (appdata_dir() / "wake.log").open("a", encoding="utf-8") as handle:
                handle.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} [唤醒] {line}\n")
        except OSError:
            pass

    def skip_today(self, skipped: bool = True) -> None:
        self._config.set("skip_date", datetime.now().strftime("%Y-%m-%d") if skipped else "")
        self._config.save()
        if skipped and self.running:
            self.running = False
            self.finish.emit()