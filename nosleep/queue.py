"""播放列表：一条可排序的队列 + 顺序 / 随机 / 单曲三种播法。

音乐和视频共用同一套规则，省得两边行为对不上：
顺序 = 按用户拖出来的顺序一首接一首，放完回到第一首；
随机 = 一轮内不重复，放完重新洗牌；
单曲 = 一直重复当前这一项。
"""
from __future__ import annotations

import random
from typing import Any, Callable, Iterable, Sequence

MODE_SEQUENCE = "sequence"
MODE_SHUFFLE = "shuffle"
MODE_SINGLE = "single"
MODES: tuple[str, ...] = (MODE_SEQUENCE, MODE_SHUFFLE, MODE_SINGLE)
MODE_LABELS = {MODE_SEQUENCE: "顺序", MODE_SHUFFLE: "随机", MODE_SINGLE: "单曲"}
MODE_HINTS = {
    MODE_SEQUENCE: "按列表顺序往下放，放完回到第一首",
    MODE_SHUFFLE: "一轮内不重复，放完重新洗牌",
    MODE_SINGLE: "一直重复当前这一首",
}


def normalize_mode(mode: Any) -> str:
    return mode if mode in MODES else MODE_SEQUENCE


def sort_by_saved(
    items: Iterable[Any], saved: Sequence[str] | None, key: Callable[[Any], str] | None = None
) -> list[Any]:
    """把用户拖出来的顺序套到刚扫到的条目上。

    没在 saved 里出现过的（比如新丢进文件夹的文件）排到后面，且保持原来的
    文件名顺序——这样新歌不会插到中间把已经排好的位置打乱。
    """
    items = list(items)
    if not saved:
        return items
    keyfunc = key or (lambda item: _default_key(item))
    rank = {name: index for index, name in enumerate(saved)}
    tail = len(saved) + 1
    return sorted(items, key=lambda item: rank.get(keyfunc(item), tail))


def _default_key(item: Any) -> str:
    name = getattr(item, "key", None)
    if isinstance(name, str):
        return name
    path = getattr(item, "local_path", None)
    if path is not None:
        return getattr(path, "name", str(path))
    return str(item)


class PlayQueue:
    """列表顺序就是用户拖出来的顺序，这里只负责推进游标。

    随机模式单独维护一份索引排列，而不是每次临时抽一个——这样「下一首是谁」
    始终确定，提前下载下一首才不会和真正要播的那首对不上。
    """

    def __init__(self, items: Iterable[Any] = (), mode: Any = MODE_SEQUENCE) -> None:
        self._items: list[Any] = list(items)
        self._mode = normalize_mode(mode)
        self._order: list[int] = list(range(len(self._items)))
        self._pos = -1
        self._rounds = 0
        if self._mode == MODE_SHUFFLE:
            self._reshuffle()

    # ---------- 只读 ----------
    @property
    def items(self) -> list[Any]:
        return self._items

    @property
    def mode(self) -> str:
        return self._mode

    @property
    def rounds(self) -> int:
        """已经完整播过几轮（视频「手动试播播一轮就收」靠它判断）。"""
        return self._rounds

    def __len__(self) -> int:
        return len(self._items)

    @property
    def current(self) -> Any | None:
        if 0 <= self._pos < len(self._order):
            return self._items[self._order[self._pos]]
        return None

    @property
    def current_index(self) -> int:
        return self._pos

    @property
    def at_round_end(self) -> bool:
        """当前这项是不是本轮最后一个。

        要在「取下一项之前」判断，所以不能看 rounds——那个数要等越界时才加一。
        """
        if not self._items:
            return True
        if self._mode == MODE_SINGLE:
            return True
        return self._pos >= len(self._order) - 1

    def label(self) -> str:
        """给界面看的「3/12」；单曲模式显示「单曲循环」。"""
        if not self._items:
            return ""
        if self._mode == MODE_SINGLE:
            return "单曲循环"
        return f"{max(1, self._pos + 1)}/{len(self._items)}"

    # ---------- 设置 ----------
    def set_mode(self, mode: Any) -> None:
        """切播法时正在放的那首不被打断，游标重新对准它。"""
        current = self.current
        self._mode = normalize_mode(mode)
        self._order = list(range(len(self._items)))
        if self._mode == MODE_SHUFFLE:
            self._reshuffle()
        if current is not None:
            try:
                self._pos = self._order.index(self._items.index(current))
            except ValueError:
                self._pos = -1
        else:
            self._pos = -1

    def set_items(self, items: Iterable[Any], saved: Sequence[str] | None = None) -> None:
        self._items = sort_by_saved(items, saved)
        self._order = list(range(len(self._items)))
        self._pos = -1
        self._rounds = 0
        if self._mode == MODE_SHUFFLE:
            self._reshuffle()

    def restart(self) -> None:
        self._pos = -1
        self._rounds = 0
        if self._mode == MODE_SHUFFLE:
            self._reshuffle()

    # ---------- 推进 ----------
    def next(self) -> Any | None:
        if not self._items:
            return None
        if self._mode == MODE_SINGLE:
            if self._pos < 0 or self._pos >= len(self._order):
                self._pos = 0
            return self._items[self._order[self._pos]]

        self._pos += 1
        if self._pos >= len(self._order):
            if self._mode == MODE_SHUFFLE:
                avoid = self._order[-1] if self._order else None
                self._reshuffle(avoid=avoid)
            self._pos = 0
            self._rounds += 1
        return self._items[self._order[self._pos]]

    def peek(self) -> Any | None:
        """下一首（预加载用），不移动游标。随机模式下一轮还没洗，返回 None。"""
        if not self._items:
            return None
        if self._mode == MODE_SINGLE:
            return self.current if self.current is not None else self._items[0]
        nxt = self._pos + 1
        if nxt >= len(self._order):
            if self._mode == MODE_SHUFFLE:
                return None
            nxt = 0
        return self._items[self._order[nxt]]

    # ---------- 内部 ----------
    def _reshuffle(self, avoid: int | None = None) -> None:
        """洗一轮新顺序；avoid 是上一轮最后一首，别让新一轮开头重复它。"""
        order = list(range(len(self._items)))
        if len(order) > 1:
            random.shuffle(order)
            if avoid is not None and order[0] == avoid:
                order.append(order.pop(0))
        self._order = order
