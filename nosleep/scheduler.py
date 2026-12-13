"""调度器：判断「现在该响了没有」，并顺带管着防休眠。"""
from __future__ import annotations

from datetime import datetime, timedelta

from PySide6.QtCore import QObject, Signal

from .config import Config
from .sleepguard import SleepGuard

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

    def __init__(self, config: Config, guard: SleepGuard, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._config = config
        self._guard = guard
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

    def skip_today(self, skipped: bool = True) -> None:
        self._config.set("skip_date", datetime.now().strftime("%Y-%m-%d") if skipped else "")
        self._config.save()
        if skipped and self.running:
            self.running = False
            self.finish.emit()