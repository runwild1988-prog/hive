#!/usr/bin/python3 -I
"""Runs INSIDE the sandbox bin/try-fresh builds, in two roles. Nothing here reaches the computer outside it.

Started as /preview/start it prepares the empty home and opens Hive's window.

Started as `systemctl` (it is first on the search path in there) it stands in for the service manager a real
computer has, so setup behaves as it does after a real install: "enable --now" starts Hive's delivery
service and keeps shared knowledge refreshed, and "is-active" answers from what is really running.
"""
import os
import shlex
import sqlite3
import subprocess
import sys
import time
import uuid
from contextlib import closing
from pathlib import Path

HOME = Path.home()
RUN = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp"))
UNITS = Path("/usr/lib/systemd/user")
STANDIN = Path("/preview/standin_assistant.py")
PLAIN = {"HOME": str(HOME), "PATH": "/usr/bin", "LANG": "C.UTF-8"}   # what a bare user service manager gives a service


def unit(name):
    """A unit file's settings, with the two things systemd would fill in (%S and doubled dollar signs) filled in."""
    found = {"Environment": []}
    for line in (UNITS / name).read_text().splitlines():
        key, sep, value = line.partition("=")
        if sep and not line.startswith("#"):
            value = value.replace("%S", str(HOME / ".local/state")).replace("$$", "$")
            found["Environment"].append(value) if key == "Environment" else found.__setitem__(key, value)
    return found


def running(name):
    try:
        return Path("/proc", (RUN / f"preview-{name}.pid").read_text().strip(), "cmdline").exists()
    except OSError:
        return False


def start(name):
    if running(name) or not (UNITS / name).exists():
        return
    log = open(RUN / f"preview-{name}.log", "a")
    if name.endswith(".timer"):   # the timer's service, again and again
        every = unit(name).get("OnUnitActiveSec", "60")
        command = [sys.executable, "-I", __file__, "--every", every if every.isdigit() else "60", name[:-6] + ".service"]
        env, cwd = PLAIN, str(HOME)
    else:
        u = unit(name)
        command, cwd = shlex.split(u["ExecStart"]), u.get("WorkingDirectory") or str(HOME)
        env = {**PLAIN, **dict(e.split("=", 1) for e in u["Environment"])}
    made = subprocess.Popen(command, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
    (RUN / f"preview-{name}.pid").write_text(str(made.pid))


def service_manager(arguments):
    words = [a for a in arguments if not a.startswith("-")]
    action, names = (words[0] if words else ""), words[1:]
    if action in ("enable", "start", "restart"):
        for name in names:
            start(name)
    elif action in ("is-active", "is-enabled"):
        ok = bool(names) and all(running(n) for n in names)
        print(("active" if ok else "inactive") if action == "is-active" else ("enabled" if ok else "disabled"))
        return 0 if ok else 3
    return 0


def again_and_again(seconds, name):
    u = unit(name)
    while True:
        subprocess.run(shlex.split(u["ExecStart"]), env=PLAIN, cwd=str(HOME), stdin=subprocess.DEVNULL)
        time.sleep(seconds)


def open_hive(arguments):
    if "--bare" not in arguments and not (HOME / ".local/bin/codex").exists():
        # The new person already uses one assistant: a stand-in program with one chat. No AI is involved.
        own = HOME / ".local/bin"
        own.mkdir(parents=True, exist_ok=True)
        (own / "codex").write_text(STANDIN.read_text())
        (own / "codex").chmod(0o755)
        (HOME / ".codex").mkdir(exist_ok=True)
        with closing(sqlite3.connect(HOME / ".codex/state_5.sqlite")) as db, db:
            db.execute("CREATE TABLE threads(id TEXT,name TEXT,title TEXT,archived INT,agent_role TEXT,source TEXT,updated_at INT)")
            db.execute("INSERT INTO threads VALUES(?,?,?,0,NULL,'cli',1)", (str(uuid.uuid4()), "Garden planner", "Garden planner"))
    os.execv("/usr/bin/hive", ["/usr/bin/hive"])


if __name__ == "__main__":
    if sys.argv[1:2] == ["--every"]:
        again_and_again(int(sys.argv[2]), sys.argv[3])
    if Path(sys.argv[0]).name == "systemctl":
        sys.exit(service_manager(sys.argv[1:]))
    open_hive(sys.argv[1:])
