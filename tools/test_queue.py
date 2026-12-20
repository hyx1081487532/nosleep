"""播放列表的三种播法自测：不碰 GUI，纯逻辑跑一遍。

跑法：.venv\\Scripts\\python.exe -u tools\\test_queue.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from nosleep.queue import (  # noqa: E402
    MODE_SEQUENCE,
    MODE_SHUFFLE,
    MODE_SINGLE,
    PlayQueue,
    sort_by_saved,
)

FAILS: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"{'✓' if ok else '✗'} {name}{('  ' + detail) if detail else ''}")
    if not ok:
        FAILS.append(name)


def test_sequence() -> None:
    q = PlayQueue(["a", "b", "c"], MODE_SEQUENCE)
    got = [q.next() for _ in range(5)]
    check("顺序：a,b,c,a,b", got == ["a", "b", "c", "a", "b"], str(got))
    check("顺序：一轮后 rounds=1", q.rounds == 1, f"rounds={q.rounds}")
    check("顺序：标签 2/3", q.label() == "2/3", q.label())


def test_shuffle() -> None:
    q = PlayQueue(list("abcdefg"), MODE_SHUFFLE)
    rounds = []
    for _ in range(3):
        rounds.append([q.next() for _ in range(7)])
    check(
        "随机：每一轮都是全集且不重复",
        all(sorted(r) == list("abcdefg") for r in rounds),
        str(rounds),
    )
    # 相邻两轮的首尾不该相同（洗牌时专门避开了）
    joined = [item for r in rounds for item in r]
    tails_ok = all(joined[i] != joined[i + 1] for i in range(len(joined) - 1))
    check("随机：上一轮末尾不会紧接着重播同一首", tails_ok, "".join(joined))


def test_single() -> None:
    q = PlayQueue(["a", "b", "c"], MODE_SINGLE)
    first = q.next()
    got = [q.next() for _ in range(3)]
    check("单曲：第一首是列表第一项", first == "a", str(first))
    check("单曲：之后一直重复这首", got == ["a", "a", "a"], str(got))
    check("单曲：标签显示单曲循环", q.label() == "单曲循环", q.label())


def test_switch_mode() -> None:
    q = PlayQueue(["a", "b", "c"], MODE_SEQUENCE)
    q.next()
    q.next()  # 当前 b
    q.set_mode(MODE_SHUFFLE)
    check("切到随机：当前曲目不丢", q.current == "b", str(q.current))
    q.set_mode(MODE_SINGLE)
    check("切到单曲：还是 b", q.current == "b", str(q.current))
    check("切到单曲后一直放 b", [q.next(), q.next()] == ["b", "b"])
    q.set_mode(MODE_SEQUENCE)
    check("切回顺序：接着 b 往后走", q.next() == "c", str(q.current))


def test_peek() -> None:
    q = PlayQueue(["a", "b", "c"], MODE_SEQUENCE)
    q.next()
    check("peek 不移动游标，且等于下一次 next", q.peek() == "b" and q.next() == "b")
    q = PlayQueue(["a", "b", "c"], MODE_SEQUENCE)
    q.next()
    q.next()
    q.next()  # 播到 c，下一个该回绕到 a
    check("peek 在末尾回绕到第一首", q.peek() == "a", str(q.peek()))


def test_empty() -> None:
    q = PlayQueue([], MODE_SEQUENCE)
    check("空列表 next 返回 None", q.next() is None)


def test_saved_order() -> None:
    items = ["a.mp3", "b.mp3", "c.mp3", "new.mp3"]
    ordered = sort_by_saved(items, ["c.mp3", "a.mp3", "b.mp3"])
    check(
        "自定义顺序生效，没排过的新文件排最后",
        ordered == ["c.mp3", "a.mp3", "b.mp3", "new.mp3"],
        str(ordered),
    )
    check("没有保存顺序时原样返回", sort_by_saved(items, []) == items)


def main() -> int:
    test_sequence()
    test_shuffle()
    test_single()
    test_switch_mode()
    test_peek()
    test_empty()
    test_saved_order()
    print()
    if FAILS:
        print(f"FAILED {len(FAILS)}: {', '.join(FAILS)}")
        return 1
    print("RESULT OK 全部通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
