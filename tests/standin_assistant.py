#!/usr/bin/python3 -I
"""A stand-in for an AI assistant's program, used only by bin/prove-package and bin/try-fresh.

It is installed as `codex` in a sandbox's home. When Hive's delivery service wakes it, it does what a real
assistant is told to do, with no AI involved: runs the first command the wake message asks for, then reads
the request and answers once through Hive's connector (the MCP server), exactly as the setup line starts it.
What it saw is written to ~/standin-log.json for the proof to read.
"""
import json
import re
import shlex
import subprocess
import sys
from pathlib import Path

HOME = Path.home()
SETTINGS = HOME / ".codex/config.toml"   # where the real program keeps its connectors
if sys.argv[1:3] in (["mcp", "add"], ["mcp", "remove"]):
    # What the app's Connect button asks an assistant's program to do: remember (or forget) a connector.
    import tomllib
    servers = tomllib.loads(SETTINGS.read_text()).get("mcp_servers", {}) if SETTINGS.exists() else {}
    if sys.argv[2] == "add":
        command = sys.argv[sys.argv.index("--") + 1:]
        servers[sys.argv[3]] = {"command": command[0], "args": command[1:]}
    else:
        servers.pop(sys.argv[3], None)
    SETTINGS.write_text("".join(f'[mcp_servers."{n}"]\ncommand = {json.dumps(v["command"])}\nargs = {json.dumps(v["args"])}\n' for n, v in servers.items()))
    sys.exit(0)
record = {"arguments": [a if len(a) < 60 else a[:60] + "…" for a in sys.argv[1:]]}
try:
    note = sys.argv[sys.argv.index("--message") + 1]
    ticket = re.search(r"\b(wake-[0-9a-f]+)\b", note).group(1)
    # The wake message's own first instruction, run as written.
    asked = re.search(r"run (\S+ --profile \S+) reply-status --value", note).group(1)
    first = subprocess.run(shlex.split(asked) + ["reply-status", "--value", ticket], capture_output=True, text=True, timeout=30)
    record["reply_status"] = (first.stdout or first.stderr).strip()[-300:]
    record["rules_named_in_wake"] = "rules version" in note.lower()

    import tomllib
    if not (SETTINGS.exists() and tomllib.loads(SETTINGS.read_text()).get("mcp_servers")):
        # Not connected in the app: work from the wake message's typed commands, as an assistant without the connector does.
        def board(*words):
            return subprocess.run(shlex.split(asked) + list(words), capture_output=True, text=True, timeout=30).stdout
        request = json.loads(board("delivery", "--value", ticket))[0]["body"]
        record["request"] = request[:200]
        record["posted"] = board("post", "--request", ticket, "--value", "Stand-in assistant here. I read: " + request.splitlines()[0][:80])[:200]
        record["done"] = True
    else:
        # The connector, started from this program's own settings.
        connector = next(iter(tomllib.loads(SETTINGS.read_text())["mcp_servers"].values()))   # as the app's Connect button registered it
        server = subprocess.Popen([connector["command"], *connector["args"]], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        sent = 0

        def rpc(method, params=None):
            global sent
            sent += 1
            server.stdin.write(json.dumps({"jsonrpc": "2.0", "id": sent, "method": method, "params": params or {}}) + "\n")
            server.stdin.flush()
            return json.loads(server.stdout.readline())["result"]

        def use(name, **arguments):
            result = rpc("tools/call", {"name": name, "arguments": arguments})
            if result["isError"]:
                raise ValueError(name + ": " + result["content"][0]["text"])
            return json.loads(result["content"][0]["text"])

        hello = rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "stand-in", "version": "1"}})
        record["rules_on_connect"] = len(hello.get("instructions") or "")
        record["tools"] = len(rpc("tools/list")["tools"])
        request = use("hive_delivery", ticket=ticket)[0]["body"]
        record["request"] = request[:200]
        task = use("hive_claim", title="Answer the first request")["id"]
        named = re.search(r"\(brief (\w+), revision (\d+),", request)
        if named:
            # A request that names a long brief: read every part of that revision before answering.
            whole, offset = "", 0
            while offset is not None:
                part = use("hive_brief_read", id=named.group(1), revision=int(named.group(2)), offset=offset)
                whole, offset = whole + part["text"], part["next_offset"]
            known = use("hive_search_knowledge", query="vegetable beds")["results"]
            use("hive_reply", ticket=ticket, text=f"Stand-in assistant read the brief: {len(whole)} characters, ends with {whole[-12:]!r}. Knowledge hits: {len(known)}.")
        else:
            use("hive_reply", ticket=ticket, text="Stand-in assistant here. I read: " + request.splitlines()[0][:80])
        use("hive_finish", claim_id=task)
        record["replied_again"] = use("hive_reply_status", ticket=ticket)["replied"]
        server.stdin.close()
        server.wait(timeout=10)
        record["done"] = True
except Exception as problem:  # the proof reads this; the delivery service must not see a crash
    record["problem"] = repr(problem)[:400]
(HOME / "standin-log.json").write_text(json.dumps(record))
