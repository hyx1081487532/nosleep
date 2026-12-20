"""到点唤醒：允许电脑照常睡，到点让 Windows 自己醒过来。

睡眠状态下进程是不执行的（CPU 停了），所以靠 Python 定时器叫醒自己是不可能的。
能做的是往内核里埋一颗「唤醒定时器」，由主板的 RTC 到点把机器抬起来，
进程恢复后 scheduler 的 tick 会发现已经到点，照常播。

提前两分钟唤醒是留给声卡和显卡的：刚从睡眠醒来那几秒，放视频经常没声音、
或者窗口黑一下。提前醒、到点再响，比踩点醒稳得多。
"""
from __future__ import annotations

import ctypes
import sys
from datetime import datetime, timedelta
from ctypes import wintypes

WAKE_LEAD = timedelta(minutes=2)
UNIT_100NS = 10_000_000  # FILETIME 单位，1 秒 = 一千万个 100ns


class WakeTimer:
    def __init__(self) -> None:
        self._kernel = None
        self._handle = None
        self._armed_for: datetime | None = None
        self.last_error = ""
        if sys.platform != "win32":
            self.last_error = "只有 Windows 有唤醒定时器"
            return
        try:
            kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel.CreateWaitableTimerW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
            kernel.CreateWaitableTimerW.restype = wintypes.HANDLE
            kernel.SetWaitableTimer.argtypes = [
                wintypes.HANDLE,
                ctypes.POINTER(ctypes.c_longlong),
                wintypes.LONG,
                wintypes.LPVOID,
                wintypes.LPVOID,
                wintypes.BOOL,
            ]
            kernel.SetWaitableTimer.restype = wintypes.BOOL
            kernel.CancelWaitableTimer.argtypes = [wintypes.HANDLE]
            kernel.CancelWaitableTimer.restype = wintypes.BOOL
            kernel.CloseHandle.argtypes = [wintypes.HANDLE]
            handle = kernel.CreateWaitableTimerW(None, False, None)
            if not handle:
                self.last_error = f"CreateWaitableTimerW 失败，错误码 {ctypes.get_last_error()}"
                return
            self._kernel = kernel
            self._handle = handle
        except Exception as exc:  # 非 Windows 或接口缺失，退化成「只能防休眠」
            self.last_error = str(exc)

    @property
    def available(self) -> bool:
        return self._handle is not None

    @property
    def armed_for(self) -> datetime | None:
        """已经埋好的叫醒时刻（不是唤醒时刻，提前量在内部扣掉）。"""
        return self._armed_for

    def arm(self, when: datetime) -> bool:
        """把唤醒定时器设到 when 之前 WAKE_LEAD。"""
        if self._handle is None or self._kernel is None:
            return False
        target = when - WAKE_LEAD
        seconds = int((target - datetime.now()).total_seconds())
        # 已经临近或过点：给个最小提前量，至少还能把机器从浅睡里拽出来
        seconds = max(seconds, 3)
        self._kernel.CancelWaitableTimer(self._handle)
        # 负数表示「从现在起多久之后」，单位 100ns
        due = ctypes.c_longlong(-seconds * UNIT_100NS)
        # 最后一个参数 fResume=True 才是「能唤醒系统」，False 只会在睡眠中空等
        ok = bool(self._kernel.SetWaitableTimer(self._handle, ctypes.byref(due), 0, None, None, True))
        if not ok:
            code = ctypes.get_last_error()
            self._armed_for = None
            self.last_error = f"SetWaitableTimer 失败，错误码 {code}"
            return False
        self._armed_for = when
        self.last_error = ""
        return True

    def disarm(self) -> None:
        if self._handle is not None and self._kernel is not None:
            self._kernel.CancelWaitableTimer(self._handle)
        self._armed_for = None

    def close(self) -> None:
        self.disarm()
        if self._handle is not None and self._kernel is not None:
            self._kernel.CloseHandle(self._handle)
        self._handle = None
        self._kernel = None


class _LUID(ctypes.Structure):
    _fields_ = [("LowPart", wintypes.DWORD), ("HighPart", wintypes.LONG)]


class _LUID_AND_ATTRIBUTES(ctypes.Structure):
    _fields_ = [("Luid", _LUID), ("Attributes", wintypes.DWORD)]


class _TOKEN_PRIVILEGES(ctypes.Structure):
    _fields_ = [("PrivilegeCount", wintypes.DWORD), ("Privileges", _LUID_AND_ATTRIBUTES * 1)]


def _enable_shutdown_privilege() -> bool:
    """打开 SeShutdownPrivilege。

    没有这条特权时 SetSuspendState 会「成功」返回但其实什么都没做（0.002 秒就回来），
    这就是为什么第一次实测电脑根本没睡。
    """
    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    # 不声明 restype 的话句柄会被截成 32 位（GetCurrentProcess 返回 -1），
    # OpenProcessToken 跟着失败，表现就是「特权开启 False」但看不出原因
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    advapi.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    advapi.OpenProcessToken.restype = wintypes.BOOL
    advapi.LookupPrivilegeValueW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.POINTER(_LUID)]
    advapi.LookupPrivilegeValueW.restype = wintypes.BOOL
    advapi.AdjustTokenPrivileges.argtypes = [
        wintypes.HANDLE,
        wintypes.BOOL,
        ctypes.POINTER(_TOKEN_PRIVILEGES),
        wintypes.DWORD,
        ctypes.c_void_p,
        ctypes.c_void_p,
    ]
    advapi.AdjustTokenPrivileges.restype = wintypes.BOOL
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    token = wintypes.HANDLE()
    if not advapi.OpenProcessToken(kernel.GetCurrentProcess(), 0x0028, ctypes.byref(token)):  # QUERY|ADJUST
        return False
    try:
        luid = _LUID()
        if not advapi.LookupPrivilegeValueW(None, "SeShutdownPrivilege", ctypes.byref(luid)):
            return False
        privileges = _TOKEN_PRIVILEGES()
        privileges.PrivilegeCount = 1
        privileges.Privileges[0].Luid = luid
        privileges.Privileges[0].Attributes = 0x00000002  # SE_PRIVILEGE_ENABLED
        if not advapi.AdjustTokenPrivileges(token, False, ctypes.byref(privileges), 0, None, None):
            return False
        # 1300 = ERROR_NOT_ALL_ASSIGNED：调用成功但这条特权根本没给到
        return ctypes.get_last_error() != 1300
    finally:
        kernel.CloseHandle(token)


def suspend_system() -> bool:
    """让电脑当场睡眠，用来验证「到点能不能自己醒」。

    bHibernate=False 走睡眠而不是休眠，学校电脑中午就是这个状态；
    bForce=False 让有程序拦着时老老实实别睡（免得丢数据）。
    """
    if sys.platform != "win32":
        return False
    try:
        _enable_shutdown_privilege()
        suspend = ctypes.windll.powrprof.SetSuspendState
        suspend.argtypes = [wintypes.BOOLEAN, wintypes.BOOLEAN, wintypes.BOOLEAN]
        suspend.restype = wintypes.BOOLEAN
        return bool(suspend(False, False, False))
    except Exception:
        return False