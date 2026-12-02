#!/usr/bin/python3 -I
"""Runs INSIDE the sandbox bin/prove-package builds: the package's files in place under /usr, an empty
home, no network. Walks what a new person does, from first start to a first answered request, and prints
one JSON line per check. Nothing here knows about the computer the package was built on.

bin/prove-install runs the same walk for real (HIVE_PROOF_REAL=1): the package installed by pacman, a new
user account, and systemd itself starting the services when setup turns them on.
"""
import json
import os
import shlex
import socket
import sqlite3
import subprocess
import sys
import time
import uuid
from contextlib import closing
from pathlib import Path

HOME = Path.home()
REAL = os.environ.get("HIVE_PROOF_REAL") == "1"
OUT = Path(os.environ.get("HIVE_PROOF_OUT", "/proof/out"))
STANDIN = Path(os.environ.get("HIVE_PROOF_STANDIN", "/proof/standin_assistant.py"))
SHARE = Path("/usr/share/hive")
UNITS = Path("/usr/lib/systemd/user")
failed = 0


def check(name, ok, detail=""):
    global failed
    failed += not ok
    print(json.dumps({"check": name, "ok": bool(ok), "detail": str(detail)[:400]}), flush=True)
    return ok


def ask(**request):
    done = subprocess.run([sys.executable, str(SHARE / "bridge.py")], input=json.dumps(request), capture_output=True, text=True, timeout=90)
    try:
        return json.loads(done.stdout)
    except ValueError:
        return {"error": "no answer: " + done.stderr.strip()[-300:]}


def app(*arguments):
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software")
    return subprocess.run(["/usr/bin/hive", "--smoke", *arguments], capture_output=True, text=True, timeout=60, env=env)


def unit(name):
    """A unit file's settings, with the two things systemd would fill in (%S and doubled dollar signs) filled in."""
    found = {"Environment": []}
    for line in (UNITS / name).read_text().splitlines():
        key, sep, value = line.partition("=")
        if sep and not line.startswith("#"):
            value = value.replace("%S", str(HOME / ".local/state")).replace("$$", "$")
            found["Environment"].append(value) if key == "Environment" else found.__setitem__(key, value)
    return found


def as_service(name):
    """Start a unit's command the way a bare user service manager would: its own settings, a minimal search path."""
    u = unit(name)
    env = {"HOME": str(HOME), "PATH": "/usr/bin", "LANG": "C.UTF-8", **dict(e.split("=", 1) for e in u["Environment"])}
    return u, subprocess.Popen(shlex.split(u["ExecStart"]), cwd=u.get("WorkingDirectory") or str(HOME), env=env,
                               stdout=subprocess.DEVNULL, stderr=open(OUT / (name + ".log"), "w"))


def systemd(*arguments):
    """Ask the person's own service manager (real installs only)."""
    return subprocess.run(["systemctl", "--user", *arguments], capture_output=True, text=True, timeout=60).stdout.strip()


def files():
    return sorted(str(p.relative_to(HOME)) for p in HOME.rglob("*") if p.is_file())


# ── A computer that has never seen Hive ─────────────────────────────────────────
check("home is empty before first start", not any(HOME.iterdir()), list(HOME.iterdir()))
if not REAL:
    try:
        socket.create_connection(("192.0.2.1", 9), timeout=2).close()
        check("no network in the sandbox", False, "a connection went out")
    except OSError as off:
        check("no network in the sandbox", True, off)

first = app("--view", "Chat", "--screenshot", str(OUT / "1-first-start.png"))
check("app starts on an empty home", first.returncode == 0 and (OUT / "1-first-start.png").stat().st_size > 5000, first.stdout + first.stderr[-300:])
check("first start creates no data", not (HOME / ".local/state/hive").exists() and not (HOME / ".config/hive").exists(), files())

status = ask(op="setup-status")
check("setup is asked for", status.get("ready") is False and status.get("owner") == "", status)
check("no assistant is reported when none is installed", not any(a["found"] for a in status.get("ais", [{"found": True}])), status.get("ais"))
check("each assistant comes with how to get it", status.get("ais") and all(a.get("page", "").startswith("https://") and a.get("command") for a in status["ais"]), status.get("ais"))
guide = ask(op="guide")
check("Guide explains setup before setup", isinstance(guide, list) and guide and guide[0]["title"] == "Hive is not set up yet", guide)

done = ask(op="setup", name="Alex")
check("setup finishes with only a name", done.get("ready") is True and done.get("owner") == "Alex", done)
if REAL:
    check("setup turns the background services on without a warning", not done.get("warning"), done.get("warning"))
    check("systemd itself runs the delivery service", (systemd("is-active", "hive-delivery.service"), systemd("is-enabled", "hive-delivery.service")) == ("active", "enabled"),
          systemd("status", "hive-delivery.service", "--no-pager")[-400:])
    check("systemd holds the knowledge timer", (systemd("is-active", "hive-knowledge.timer"), systemd("is-enabled", "hive-knowledge.timer")) == ("active", "enabled"),
          systemd("status", "hive-knowledge.timer", "--no-pager")[-400:])
else:
    check("background services are reported, not assumed", "warning" in done, done.get("warning", "no warning although no service manager is reachable here"))
refused = ask(op="start-project", name="Garden", goal="", folder="", providers=["claude"], existing=[], kickoff=False)
check("a project cannot use an assistant that is not installed", "not installed" in refused.get("error", ""), refused)

# ── The person installs an assistant afterwards (a stand-in program; no AI is involved) ────────────────
chat = str(uuid.uuid4())
own = HOME / ".local/bin"
own.mkdir(parents=True)
(own / "codex").write_text(STANDIN.read_text())
(own / "codex").chmod(0o755)
(HOME / ".codex").mkdir()
with closing(sqlite3.connect(HOME / ".codex/state_5.sqlite")) as db, db:
    db.execute("CREATE TABLE threads(id TEXT,name TEXT,title TEXT,archived INT,agent_role TEXT,source TEXT,updated_at INT)")
    db.execute("INSERT INTO threads VALUES(?,?,?,0,NULL,'cli',1)", (chat, "Garden planner", "Garden planner"))
found = {a["id"]: a["found"] for a in ask(op="setup-status").get("ais", [])}
check("an assistant in the person's own folder is found", found.get("codex") is True, found)

# The delivery service, started from its unit file. It must be up before the first request, as after a login.
if REAL:  # already running since setup, started before the assistant was installed
    delivery = None
    check("delivery service is still running", systemd("is-active", "hive-delivery.service") == "active")
else:
    _, delivery = as_service("hive-delivery.service")
    time.sleep(2)
    check("delivery service starts from its unit file", delivery.poll() is None, (OUT / "hive-delivery.service.log").read_text()[-300:])

made = ask(op="start-project", name="Garden", goal="Plan the vegetable beds for spring", folder=str(HOME / "Projects/garden"),
           providers=[], existing=["codex:" + chat], kickoff=False)
room = made.get("room", "")
check("first project is created", bool(room) and not made.get("warning") and "vegetable beds" in made.get("draft", ""), made)

lines = ask(op="connectors", room=room)
offered = (lines.get("chats") or [{}])[0]
check("the chat can be connected from the app", offered.get("state") == "no" and offered.get("can") is True and "/usr/share/hive/mcp_server.py" in offered.get("command", ""), lines)
joined = ask(op="connect", room=room, person=offered.get("person"))
check("Connect sets the assistant up without a terminal", joined.get("state") == "connected" and (HOME / ".codex/config.toml").exists(), joined)
check("the app then shows it as connected", (ask(op="connectors", room=room).get("chats") or [{}])[0].get("state") == "connected")
sent = ask(op="room", action="post", room=room, value=made.get("draft", ""), request="first-request")
check("the first request is sent", bool(sent.get("id")), sent)

answer, log = None, {}
for _ in range(60):
    time.sleep(1)
    history = ask(op="room", action="history", room=room)
    messages = history if isinstance(history, list) else history.get("messages", [])
    answer = next((m for m in messages if "Stand-in assistant here" in m.get("body", "")), None)
    if answer and (HOME / "standin-log.json").exists():
        break
if (HOME / "standin-log.json").exists():
    log = json.loads((HOME / "standin-log.json").read_text())
check("delivery service woke the assistant's program", log.get("arguments", [None])[:3] == ["queue", "--resume", "--thread"], log.get("arguments"))
check("the wake message's own first command works as written", '"replied": false' in log.get("reply_status", ""), log.get("reply_status"))
check("rules reach the assistant on connect and in the wake", log.get("rules_on_connect", 0) > 200 and log.get("rules_named_in_wake"), log)
check("the assistant read the request through the connector", "vegetable beds" in log.get("request", ""), log.get("request") or log.get("problem"))
check("the answer shows in the project", bool(answer) and answer.get("name") == "Garden planner", answer or log)
check("the request counts as answered, once", log.get("replied_again") is True and log.get("done") is True, log)
summary = ask(op="room", action="summary")
here = next((r for r in summary.get("rooms", []) if r["id"] == room), {})
check("nothing is left waiting", not here.get("issues") and not here.get("claims"), {k: here.get(k) for k in ("issues", "claims", "wakeTargets")})

# ── Shared knowledge ───────────────────────────────────────────────────────────
if REAL:
    systemd("start", "hive-knowledge.service")
    check("systemd runs the knowledge refresh", "Result=success" in systemd("show", "-p", "Result", "hive-knowledge.service"), systemd("status", "hive-knowledge.service", "--no-pager")[-400:])
else:
    u = unit("hive-knowledge.service")
    refresh = subprocess.run(shlex.split(u["ExecStart"]), capture_output=True, text=True, timeout=120, env={"HOME": str(HOME), "PATH": "/usr/bin"})
    check("knowledge refresh runs from its unit file", refresh.returncode == 0, refresh.stderr[-300:])
hits = ask(op="knowledge", query="vegetable")
check("the project's messages are searchable", isinstance(hits, list) and any("vegetable" in h.get("body", "") for h in hits), hits if not isinstance(hits, list) else len(hits))
ask(op="note", room=room, text="Tomatoes go in the south bed")
hits = ask(op="knowledge", query="tomatoes")
check("a saved note is found and signed by the owner", isinstance(hits, list) and hits and hits[0].get("body", "").startswith("Alex:"), hits)

# ── A request far too long for a message ───────────────────────────────────────────────
long_text = "".join(f"Bed {n}: süd side, 南, compost first.\n" for n in range(6000))
brief = ask(op="brief-save", room=room, title="Full garden plan", body=long_text, ask=True)
check("a long brief is saved and the team asked to work from it", brief.get("revision") == 1 and brief.get("asked"), brief)
told = None
for _ in range(60):
    time.sleep(1)
    history = ask(op="room", action="history", room=room)
    messages = history if isinstance(history, list) else history.get("messages", [])
    told = next((m for m in messages if "read the brief" in m.get("body", "")), None)
    if told:
        break
check("the assistant read the whole brief through the connector", bool(told) and f"{len(long_text)} characters" in told["body"] and repr(long_text[-12:]) in told["body"], told or json.loads((HOME / "standin-log.json").read_text()))
check("the assistant could search the project's knowledge", bool(told) and "Knowledge hits: 0" not in told["body"], told)
check("the editor gets the whole brief back", ask(op="brief-open", room=room, id=brief.get("id", "")).get("text") == long_text)
undo = ask(op="room", action="mark-room", room=room)
check("marking read can be undone", undo.get("marked", 0) > 0 and ask(op="undo", tokens=[undo.get("undo")]).get("restored") == undo.get("marked"), undo)

# ── The app on the finished install ─────────────────────────────────────────────────
for view, shot in (("Home", "2-home.png"), ("Chat", "2-project.png"), ("Guide", "3-guide.png"), ("Knowledge", "4-knowledge.png"), ("Activity", "5-activity.png"), ("Briefs", "6-briefs.png")):
    run = app("--room", room, "--view", view, "--screenshot", str(OUT / shot))
    check("app opens " + view + " on the new install", run.returncode == 0 and (OUT / shot).stat().st_size > 5000, run.stdout + run.stderr[-300:])
after = ask(op="guide", room=room)
check("Guide reports the real state", isinstance(after, list) and "No AI assistant is installed" not in [f["title"] for f in after], after)

if REAL:  # left running: bin/prove-install goes on to reinstall and remove the package under it
    said = subprocess.run(["journalctl", "--user", "-u", "hive-delivery.service", "--no-pager", "-n", "200"], capture_output=True, text=True, timeout=30).stdout
    check("delivery service is still running and logged no errors", systemd("is-active", "hive-delivery.service") == "active" and "Traceback" not in said, said[-400:])
else:
    delivery.terminate()
    try:
        check("delivery service stops cleanly", delivery.wait(timeout=10) in (0, -15), delivery.returncode)
    except subprocess.TimeoutExpired:
        delivery.kill()
        check("delivery service stops cleanly", False, "had to be killed")
    check("delivery service logged no errors", "Traceback" not in (OUT / "hive-delivery.service.log").read_text(), (OUT / "hive-delivery.service.log").read_text()[-400:])

# ── What is left on the person's computer ────────────────────────────────────────────
kept = [f for f in files() if not f.startswith((".cache/", ".codex/", ".local/bin/", "standin-"))]
expected = (".config/hive/", ".config/Hive/", ".config/systemd/user/", ".local/state/hive/", "Projects/garden")
check("everything Hive wrote is in its own folders", all(f.startswith(expected) for f in kept), [f for f in kept if not f.startswith(expected)])
check("private files are readable only by the owner", all(((HOME / f).stat().st_mode & 0o077) == 0 for f in kept if f.endswith((".db", ".json")) and f.startswith(".local/state/hive/")),
      [f for f in kept if f.startswith(".local/state/hive/") and (HOME / f).stat().st_mode & 0o077])
print(json.dumps({"kept": kept}), flush=True)
sys.exit(1 if failed else 0)
