#!/usr/bin/env python3
"""Resolve and save Common Room placement in Hyprland logical coordinates."""
import json
import os
import subprocess
import sys
from pathlib import Path

path = Path.home()/".local/state/common-room/widget-position.json"

def report(mode, args):
    monitors = json.loads(subprocess.check_output(["hyprctl", "-j", "monitors"]))
    active = next((m for m in monitors if m["focused"]), monitors[0])
    if mode == "load":
        try:
            point = json.loads(path.read_text())
            if any(m["name"] == point["screen"] for m in monitors):
                return point
        except (OSError, ValueError, KeyError):
            pass
        return {"screen":active["name"], "x":80, "y":100}
    if mode == "save":
        point = dict(screen=args[0], x=int(args[1]), y=int(args[2]))
        if len(args)>=5:
            point.update(width=int(args[3]),height=int(args[4]))
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(point))
        os.replace(temp, path)
        return point
    cursor = json.loads(subprocess.check_output(["hyprctl", "-j", "cursorpos"]))
    for m in monitors:
        w,h = m["width"],m["height"]
        if m["transform"] % 2:
            w,h = h,w
        x,y = cursor["x"]-m["x"],cursor["y"]-m["y"]
        if 0 <= x < w/m["scale"] and 0 <= y < h/m["scale"]:
            return dict(screen=m["name"], x=x-int(args[0]), y=y-int(args[1]))
    return {}
if __name__ == "__main__":
    print(json.dumps(report(sys.argv[1], sys.argv[2:])))
