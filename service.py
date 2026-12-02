#!/usr/bin/env python3
"""Starts Hive's background jobs with the same folders the app uses.

    service.py delivery     wake assistants for new requests (runs until stopped)
    service.py knowledge    refresh shared knowledge once
    service.py where        print what each job would use; start nothing

The app decides where a person's data lives: a computer that used Hive before it was packaged keeps its
data where it already is, everyone else gets the new place. Going through bridge.py means the services
follow that same decision, and find assistants installed in the person's own folders the same way.
"""
import json
import os
import sys

import bridge  # sets the data folders and the search path in this process's environment


def jobs():
    import hivedot
    import room
    return {"delivery": dict(needs=room.STATE / "room.db", command=[sys.executable, str(bridge.ROOM / "replies.py")], folder=bridge.ROOM),
            "knowledge": dict(needs=hivedot.STATE / "hive.db", command=[sys.executable, str(bridge.MIND / "hivedot.py"), "sync"], folder=bridge.MIND)}


def main():
    name = sys.argv[1] if len(sys.argv) > 1 else ""
    known = jobs()
    if name == "where":
        print(json.dumps({k: dict(needs=str(v["needs"]), ready=v["needs"].exists(), command=v["command"]) for k, v in known.items()}))
        return 0
    if name not in known:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    job = known[name]
    if not job["needs"].exists():
        print("Hive is not set up for this person yet; nothing to do.")
        return 0
    # The engines find each other through these, whatever started them.
    os.environ.setdefault("HIVE_ROOM_SOURCE", str(bridge.ROOM))
    os.environ.setdefault("HIVE_MIND_SOURCE", str(bridge.MIND))
    os.chdir(job["folder"])
    os.execv(job["command"][0], job["command"])


if __name__ == "__main__":
    sys.exit(main())
