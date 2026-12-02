#!/usr/bin/python3 -I
"""Second and third acts of bin/prove-install, run as the test user after tests/package_proof.py:
"reinstalled" (the package was installed again over a running Hive) and "removed" (the package is gone).
Prints one JSON line per check.
"""
import json
import subprocess
import sys
import time
from pathlib import Path

HOME = Path.home()
failed = 0


def check(name, ok, detail=""):
    global failed
    failed += not ok
    print(json.dumps({"check": name, "ok": bool(ok), "detail": str(detail)[:400]}), flush=True)


def ask(**request):
    done = subprocess.run([sys.executable, "/usr/share/hive/bridge.py"], input=json.dumps(request), capture_output=True, text=True, timeout=90)
    try:
        return json.loads(done.stdout)
    except ValueError:
        return {"error": "no answer: " + done.stderr.strip()[-300:]}


def systemd(*arguments):
    return subprocess.run(["systemctl", "--user", *arguments], capture_output=True, text=True, timeout=60).stdout.strip()


data = sorted(str(p.relative_to(HOME)) for p in (HOME / ".local/state/hive").rglob("*.db"))
if sys.argv[1] == "reinstalled":
    check("after reinstalling, the delivery service is still running", systemd("is-active", "hive-delivery.service") == "active", systemd("status", "hive-delivery.service", "--no-pager")[-300:])
    rooms = ask(op="room", action="summary").get("rooms", [])
    garden = next((r for r in rooms if r.get("name") == "Garden"), {})
    check("after reinstalling, the project and its history are still there", bool(garden), rooms)
    before = ask(op="room", action="history", room=garden.get("id", ""))
    before = before if isinstance(before, list) else before.get("messages", [])
    check("after reinstalling, earlier messages are intact", any("Stand-in assistant here" in m.get("body", "") for m in before), len(before))
    sent = ask(op="room", action="post", room=garden.get("id", ""), value="Second request, after the reinstall: which bed gets the beans?", request="second-request")
    answer = None
    for _ in range(60):
        time.sleep(1)
        now = ask(op="room", action="history", room=garden.get("id", ""))
        now = now if isinstance(now, list) else now.get("messages", [])
        answer = next((m for m in now if "I read: Second request" in m.get("body", "")), None)
        if answer:
            break
    check("after reinstalling, a new request is delivered and answered", bool(sent.get("id")) and bool(answer), answer or sent)
    run = subprocess.run(["/usr/bin/hive", "--smoke", "--view", "Home"], capture_output=True, text=True, timeout=60, env={"HOME": str(HOME), "PATH": "/usr/bin", "QT_QPA_PLATFORM": "offscreen", "QT_QUICK_BACKEND": "software"})
    check("after reinstalling, the app opens", run.returncode == 0, run.stderr[-300:])
else:
    check("after removal, the program and its files are gone", not Path("/usr/bin/hive").exists() and not Path("/usr/share/hive").exists() and not Path("/usr/lib/systemd/user/hive-delivery.service").exists())
    check("after removal, the person's projects and messages are kept", len(data) >= 2, data)
    systemd("daemon-reload")
    left = {u: systemd("is-active", u) for u in ("hive-delivery.service", "hive-knowledge.timer")}
    check("after removal, no Hive service keeps running", all(state != "active" for state in left.values()), left)
    links = sorted(str(p.relative_to(HOME)) for p in (HOME / ".config/systemd/user").rglob("hive-*") if p.is_symlink())
    check("after removal, no start-at-login links are left behind", not links, links)
sys.exit(1 if failed else 0)
