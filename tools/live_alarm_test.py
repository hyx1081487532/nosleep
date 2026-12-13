"""端到端演练：临时改成几十秒后触发，观察是否自动播放并还原音量。"""
from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from nosleep.volume import VolumeController  # noqa: E402

EXE = ROOT / "dist" / "nosleep.exe"
CFG = Path(os.environ["APPDATA"]) / "nosleep" / "config.json"


def main() -> int:
    vc = VolumeController()
    original = vc.get_percent()

    now = dt.datetime.now()
    start = now + dt.timedelta(seconds=25)
    end = now + dt.timedelta(seconds=65)

    config = json.loads(CFG.read_text(encoding="utf-8")) if CFG.exists() else {}
    config.update(
        {
            "start_time": start.strftime("%H:%M:%S")[:5],
            "end_time": end.strftime("%H:%M:%S")[:5],
            "play_volume": 35,
            "weekdays": [0, 1, 2, 3, 4, 5, 6],
            "skip_date": "",
            "source": "local",
            "fade_seconds": 1.5,
        }
    )
    CFG.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[准备] 原音量 {original}% · 窗口 {config['start_time']} → {config['end_time']}，播放音量 35%")

    proc = subprocess.Popen([str(EXE), "--hidden"])
    print(f"[启动] pid={proc.pid}，等它自己响")

    samples: list[tuple[str, int]] = []
    try:
        for _ in range(95):
            time.sleep(1)
            samples.append((dt.datetime.now().strftime("%H:%M:%S"), vc.get_percent()))
    finally:
        peak = max(v for _, v in samples)
        changed = [s for s in samples if s[1] != original]
        print(f"[峰值] {peak}%")
        if changed:
            print(f"[变化] 首次 {changed[0][0]} {original}%→{changed[0][1]}%  最后一次 {changed[-1][0]} {changed[-1][1]}%")
        else:
            print("[变化] 音量一次都没变，可能没触发")
        print(f"[收尾] 当前 {vc.get_percent()}%（原始 {original}%）")
        proc.terminate()
        time.sleep(1)
        left = vc.get_percent()
        print(f"[退出后] {left}%  恢复={'是' if left == original else '否'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())