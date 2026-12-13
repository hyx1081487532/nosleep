"""端到端演练（便携版 exe）：验证 video 目录里的视频能自动全屏播放，结束后音量还原。"""
from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from nosleep.volume import VolumeController  # noqa: E402

APP = Path(r"C:\Users\Lenovo\Desktop\nosleep-portable\nosleep.exe")
CFG = Path(os.environ["APPDATA"]) / "nosleep" / "config.json"
BACKUP = CFG.with_suffix(".json.bak")


def main() -> int:
    vc = VolumeController()
    original = vc.get_percent()
    shutil.copy2(CFG, BACKUP)
    saved = json.loads(CFG.read_text(encoding="utf-8"))

    now = dt.datetime.now()
    start = now + dt.timedelta(seconds=12)
    end = now + dt.timedelta(seconds=34)
    config = dict(saved)
    config.update(
        {
            "start_time": start.strftime("%H:%M"),
            "end_time": end.strftime("%H:%M"),
            "play_volume": 15,
            "weekdays": [0, 1, 2, 3, 4, 5, 6],
            "skip_date": "",
            "source": "local",
            "wake_mode": "video",
            "fade_seconds": 1.0,
        }
    )
    CFG.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[准备] 原音量 {original}% · {config['start_time']} → {config['end_time']}，播放音量 15%")
    print(f"[视频] {config.get('video_path')}")
    print(f"[视频夹] {config.get('video_dir')}")

    proc = subprocess.Popen([str(APP), "--hidden"])
    print(f"[启动] pid={proc.pid}")

    peak = original
    try:
        for i in range(45):
            time.sleep(1)
            pct = vc.get_percent()
            peak = max(peak, pct)
            if i == 18:
                subprocess.run(
                    [str(ROOT / ".venv" / "Scripts" / "python.exe"), str(ROOT / "tools" / "grab_screen.py"), "shot"],
                    check=False,
                )
                print(f"[截图] 触发后 7 秒，音量 {pct}%")
        print(f"[峰值] {peak}%")
    finally:
        proc.terminate()
        time.sleep(1)
        left = vc.get_percent()
        CFG.write_text(json.dumps(saved, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[退出] 音量 {left}%（原始 {original}%）  配置已还原")
        log = Path(os.environ["APPDATA"]) / "nosleep" / "wake.log"
        if log.exists():
            print("[wake.log 末尾]")
            print("\n".join(log.read_text(encoding="utf-8", errors="replace").splitlines()[-12:]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())