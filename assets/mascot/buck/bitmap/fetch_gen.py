#!/usr/bin/env python3
"""Copy ImageGen results out of the Qoder session image cache into vibe_images/.

ImageGen reports a path like {name}_{ms}_{hash}.png that does not exist on disk;
the real bytes land in chat-generated-images/v1/{sha256}.png with mtime == ms//1000.
"""
import shutil
import sys
from pathlib import Path

CACHE = Path(
    "/Users/zhuqilong/Library/Application Support/com.qodercn.app.stable"
    "/chat-generated-images/v1"
)
OUT = Path(__file__).resolve().parents[4] / "vibe_images"


def main() -> int:
    for arg in sys.argv[1:]:
        reported = Path(arg)
        stem = reported.name
        ms = int(stem.split("_")[-2]) // 1000
        target = OUT / stem
        candidates = [
            p for p in CACHE.glob("*.png") if int(p.stat().st_mtime) in (ms, ms - 1, ms + 1)
        ]
        if not candidates:
            print(f"MISS {stem}")
            continue
        shutil.copy2(candidates[0], target)
        print(f"OK   {stem} <- {candidates[0].name[:12]} {target.stat().st_size}B")
    return 0


if __name__ == "__main__":
    sys.exit(main())
