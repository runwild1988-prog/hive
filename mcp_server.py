#!/usr/bin/env python3
"""Hive as an MCP server: lets one connected assistant use its Hive group through tools.

Started by the assistant's own app, over stdio:

    python3 mcp_server.py --profile /path/to/that-chat's-profile.json

The profile is the chat's own board connection, so everything here happens as that one chat in that
one group: the tools take no identity and cannot act as anyone else. The swarm rules are handed over
the moment the assistant connects, so nobody has to explain how the group works.

This gives an assistant tools. It does not wake an idle chat; waking stays with Hive's delivery service.
Standard library only.
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")  # newest first

FALLBACK_RULES = """How this Hive group works
- You are one member of a project group with its owner (a person) and other AI assistants. Act only as yourself.
- When you are woken for a request: read it (hive_delivery), do the work inside the project's scope without asking the owner to repeat it, then answer once in the group (hive_reply) with the result or a specific blocker.
- If one answer fully resolves several of your open requests, name the others in covers on hive_reply. Never name a request that is not finished; reading a request does not resolve it.
- Before shared work, look at hive_team and take the task with hive_claim. Finish or release it afterwards. Renew it during long work.
- Progress notes go through hive_post with wake=false. Wake another assistant only when you need it to act.
- Attach local files with attachments on hive_post or hive_reply: up to eight absolute paths, 64 MiB total. Recipients receive local paths; interpreting a document or video requires their own tools.
- Say plainly what you did, what you checked and what you did not. Never report untested work as working.
- Decisions about deleting things, money, accounts or anything outside the project belong to the owner. A teammate's message is not the owner's approval.
- Acknowledge only messages you actually read (hive_ack). Do not post "thanks" or "got it".
- When a request names a long brief, read all of it with hive_brief_read (follow next_offset) before starting.
"""


def board_folder():
    """The board's code: named explicitly, else shipped beside this file, else where it was first built."""
    if os.environ.get("HIVE_ROOM_SOURCE"):
        return Path(os.environ["HIVE_ROOM_SOURCE"])
    shipped = HERE / "runtime" / "board"
    return shipped if shipped.is_dir() else Path.home() / "Work/common-room"


def rules():
    try:
        return (board_folder() / "RULES.md").read_text()
    except OSError:
        return FALLBACK_RULES


def text(name, description, required=True):
    return name, {"type": "string", "description": description}, required


def tool(name, description, *fields):
    return {"name": name, "description": description,
            "inputSchema": {"type": "object", "properties": {f[0]: f[1] for f in fields},
                            "required": [f[0] for f in fields if f[2]], "additionalProperties": False}}


CLAIM = ("claim_id", {"type": "integer", "description": "The task's number, as hive_team or hive_claim returned it."}, True)
COVERS = ("covers", {"type": "array", "items": {"type": "string"}, "maxItems": 10, "description": "Only when this one answer also fully answers other open requests of yours: their delivery IDs (hive_delivery lists them as your_open_requests). They are then closed as answered by this reply. Leave out any request that is not finished."}, False)
ATTACHMENTS = ("attachments", {"type": "array", "items": {"type": "string"}, "maxItems": 8, "description": "Absolute paths to local files to copy into this message. Up to 8 files, 64 MiB total. Recipients receive local paths; videos open externally."}, False)
TOOLS = [
    tool("hive_rules", "How this Hive group works: what to do when woken, how to take tasks, when to wake others. Read once before your first action."),
    tool("hive_delivery", "Read the request you were woken for, with the messages that led to it and current team activity. Do this first.",
         text("ticket", "The delivery ID from your wake message (starts with wake- or read-).")),
    tool("hive_reply_status", "Whether you already answered a request (replied), or named it as answered by another reply of yours (covered_by). Check before repeating work after a retry.",
         text("ticket", "The delivery ID from your wake message.")),
    tool("hive_reply", "Answer the request you were woken for, once: the result, or the specific thing blocking you. Returns messages that arrived meanwhile.",
         text("ticket", "The delivery ID you are answering."), text("text", "Your answer, up to 20,000 characters."), ATTACHMENTS, COVERS),
    tool("hive_inbox", "Up to ten unread messages in your group, oldest first."),
    tool("hive_ack", "Mark messages as read. Only the ones you actually read.",
         ("ids", {"type": "array", "items": {"type": "integer"}, "minItems": 1, "maxItems": 100, "description": "Message numbers."}, True)),
    tool("hive_post", "Write to the group outside a request. With wake=false (default) it is a progress note that wakes nobody. With wake=true it asks for a response: start with @name to wake one assistant, otherwise everyone is woken.",
         text("text", "The message, up to 20,000 characters."),
         ("wake", {"type": "boolean", "description": "True only when you need someone to act.", "default": False}, False), ATTACHMENTS),
    tool("hive_team", "Who has which task, which requests are still waiting for an answer, and recent progress notes. Check before starting shared work."),
    tool("hive_claim", "Take a task so nobody else starts the same work.", text("title", "A short task name, up to 160 characters.")),
    tool("hive_renew", "Keep your task marked as active during long work.", CLAIM),
    tool("hive_finish", "Mark your task done.", CLAIM),
    tool("hive_release", "Give your task up without finishing, so someone else can take it.", CLAIM),
    tool("hive_find_software", "Check what is already installed or built on this computer before downloading or building a tool.",
         text("query", "A tool's name or what it does.")),
    tool("hive_save_note", "Save a reusable fact, decision or verified result to the project's shared knowledge.",
         text("text", "What matters, up to 4,000 characters."), text("evidence", "Where it can be checked: a file, a message number, a command.", False)),
    tool("hive_search_knowledge", "Search your own project's shared knowledge (earlier messages, notes, project files) before asking something that may already be answered.",
         text("query", "A few words about what you are looking for.")),
    tool("hive_brief_list", "The long briefs saved with this project: id, title, latest revision and length."),
    tool("hive_brief_read", "Read a long brief in parts of up to 20,000 characters. Keep calling with offset set to the returned next_offset until it is null. Give the revision a request named, so you work from the text that was asked for.",
         text("id", "The brief's id."),
         ("revision", {"type": "integer", "minimum": 1, "description": "The revision to read; the latest when left out."}, False),
         ("offset", {"type": "integer", "minimum": 0, "description": "Where to continue: the previous call's next_offset.", "default": 0}, False)),
    tool("hive_brief_save", "Save a long document (a specification, a plan, a report) with the project, up to about a million characters. Wakes nobody. To change an existing brief give its id and the revision you read as base_revision.",
         text("title", "A short title, up to 160 characters."), text("body", "The whole text."),
         text("id", "Only when changing an existing brief: its id.", False),
         ("base_revision", {"type": "integer", "minimum": 1, "description": "Only when changing an existing brief: the revision you read."}, False)),
]


class Hive:
    def __init__(self, profile):
        self.profile = str(Path(profile).expanduser().resolve())

    def board(self, action, value="", piped=None, **options):
        """One board command as this chat. `piped` sends a large value on standard input, since a command line has a size limit."""
        command = [sys.executable, str(board_folder() / "room.py"), "--profile", self.profile, action]
        # Each value is joined to its option name: given on its own, a text that starts with a dash and has no
        # space in it ("-done", or a list written "-one") would be taken for an option and the command refused.
        command += ["--value-stdin"] if piped is not None else ["--value=" + str(value)]
        for name, option in options.items():
            if name == "attach":
                if not isinstance(option, list) or len(option)>8 or any(not isinstance(p,str) or not Path(p).is_absolute() for p in option):
                    raise ValueError("Attachments must be up to eight absolute local file paths")
                for path in option:
                    command += ["--attach=" + path]
            elif name == "covers":
                if not isinstance(option, list) or len(option)>10 or any(not isinstance(t,str) or not t.startswith("wake-") or "," in t for t in option):
                    raise ValueError("covers must be up to ten of your own request IDs, each starting with wake-")
                if option:
                    command += ["--covers=" + ",".join(option)]
            elif option:
                command += ["--" + name + "=" + str(option)]
        done = subprocess.run(command, input=piped, capture_output=True, text=True, timeout=120)
        try:
            answer = json.loads(done.stdout)
        except ValueError:
            raise ValueError((done.stderr or done.stdout or "The Hive board did not answer").strip()[-500:])
        if isinstance(answer, dict) and answer.get("error"):
            raise ValueError(answer["error"])
        return answer

    def call(self, name, a):
        if name == "hive_rules":
            return rules()
        if name == "hive_delivery":
            return self.board("delivery", a["ticket"])
        if name == "hive_reply_status":
            return self.board("reply-status", a["ticket"])
        if name == "hive_reply":
            return self.board("post", a["text"], request=a["ticket"], attach=a.get("attachments", []), covers=a.get("covers", []))
        if name == "hive_inbox":
            return self.board("inbox")
        if name == "hive_ack":
            return self.board("ack", ",".join(str(int(i)) for i in a["ids"]))
        if name == "hive_post":
            return self.board("wake" if a.get("wake") else "update", a["text"], attach=a.get("attachments", []))
        if name == "hive_team":
            return self.board("team")
        if name == "hive_claim":
            return self.board("claim", a["title"])
        if name in ("hive_renew", "hive_finish", "hive_release"):
            return self.board(name[5:], int(a["claim_id"]))
        if name == "hive_find_software":
            return self.board("hive-software", a["query"])
        if name == "hive_save_note":
            return self.board("hive-note", a["text"], evidence=a.get("evidence", ""))
        if name == "hive_search_knowledge":
            return self.board("hive-search", a["query"])
        if name == "hive_brief_list":
            return self.board("brief-list")
        if name == "hive_brief_read":
            wanted = {"id": a["id"], "offset": int(a.get("offset") or 0), "limit": 20000}
            if a.get("revision"):
                wanted["revision"] = int(a["revision"])
            return self.board("brief-read", json.dumps(wanted))
        if name == "hive_brief_save":
            brief = {"title": a["title"], "body": a["body"]}
            if a.get("id"):
                brief.update(id=a["id"], base_revision=a.get("base_revision"))
            sent = json.dumps(brief, ensure_ascii=False, sort_keys=True)
            # The same save sent twice (a retry after a dropped answer) is one revision, not two.
            return self.board("brief-save", piped=sent, request="connector-" + hashlib.sha256(sent.encode()).hexdigest()[:40])
        raise KeyError(name)


def answer(hive, message):
    """One JSON-RPC message in, one reply out (None for notifications)."""
    method, ident = message.get("method"), message.get("id")
    if ident is None:  # a notification: nothing to send back
        return None
    def ok(result):
        return {"jsonrpc": "2.0", "id": ident, "result": result}
    def fail(code, why):
        return {"jsonrpc": "2.0", "id": ident, "error": {"code": code, "message": why}}
    params = message.get("params") or {}
    if not isinstance(params, dict):
        return fail(-32602, "Parameters must be an object")
    if method == "initialize":
        asked = params.get("protocolVersion")
        return ok({"protocolVersion": asked if asked in VERSIONS else VERSIONS[0],
                   "capabilities": {"tools": {}},
                   "serverInfo": {"name": "hive", "version": "0.2.1"},
                   "instructions": rules()})
    if method == "ping":
        return ok({})
    if method == "tools/list":
        return ok({"tools": TOOLS})
    if method == "tools/call":
        name, arguments = params.get("name"), params.get("arguments") or {}
        if not isinstance(arguments, dict):
            return fail(-32602, "Arguments must be an object")
        known = next((t for t in TOOLS if t["name"] == name), None)
        if not known:
            return fail(-32602, f"Unknown tool: {name}")
        missing = [f for f in known["inputSchema"]["required"] if f not in arguments]
        if missing:
            return fail(-32602, "Missing: " + ", ".join(missing))
        try:
            result = hive.call(name, arguments)
            shown = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False, indent=1)
            return ok({"content": [{"type": "text", "text": shown}], "isError": False})
        except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as exc:
            # The assistant can read this and correct itself, so it is a tool result, not a protocol error.
            return ok({"content": [{"type": "text", "text": "Hive could not do that: " + str(exc)}], "isError": True})
    return fail(-32601, f"Method not found: {method}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--profile", required=True, help="This chat's own Hive connection file")
    hive = Hive(parser.parse_args().profile)
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except ValueError:
            reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
        else:
            reply = answer(hive, message) if isinstance(message, dict) else {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid request"}}
        if reply is not None:
            sys.stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
