# Hardware Buddy protocol logic, free of badge and BLE APIs so it runs on the Mac too.
# Spec: https://github.com/anthropics/claude-desktop-buddy/blob/main/REFERENCE.md

MAX_LINE = 8192  # turn events are capped at 4 KB; anything longer without "\n" is junk


def take_lines(buf):
    """Split complete newline-terminated lines off buf. Returns (lines, rest)."""
    parts = buf.split(b"\n")
    rest = parts.pop()
    if len(rest) > MAX_LINE:
        rest = b""
    return [p for p in parts if p.strip()], rest


# Everything below parses data from an unauthenticated BLE link: anyone in range can write
# to it, so a message is only stored when every field the UI reads has the right type.


def _int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _str(v):
    return isinstance(v, str)


def valid_snapshot(msg):
    if not all(_int(msg.get(k, 0)) for k in ("total", "running", "waiting", "tokens", "tokens_today")):
        return False
    if not _str(msg.get("msg", "")):
        return False
    entries = msg.get("entries", [])
    if not (isinstance(entries, list) and all(_str(e) for e in entries)):
        return False
    p = msg.get("prompt")
    return p is None or (isinstance(p, dict) and all(_str(p.get(k, "")) for k in ("id", "tool", "hint")))


def state(snap):
    if snap.get("waiting"):
        return "attention"
    if snap.get("running"):
        return "busy"
    return "idle"


def clean(lines):
    """Drop blank lines and bare code fences from transcript lines."""
    out = []
    for line in lines:
        line = line.strip()
        if line and not line.startswith("```") and line != "(no messages)":
            out.append(line)
    return out


def merge(history, entries, cap=50):
    """Append the unseen tail of the desktop's sliding window of lines to history.

    Each snapshot repeats the last few lines; find the longest overlap between the end of
    history and the start of the window, append the rest. Returns how many lines were added.
    """
    entries = clean(entries)
    k = 0
    for n in range(min(len(entries), len(history)), 0, -1):
        if history[-n:] == entries[:n]:
            k = n
            break
    new = entries[k:]
    history.extend(new)
    if len(history) > cap:
        del history[: len(history) - cap]
    return len(new)


def request(snap):
    """(tool, detail) for a pending permission prompt.

    The spec promises prompt{tool, hint}, but Claude Desktop sends waiting=1 without it (seen for
    MCP tools), with msg "(called <tool>)". Fall back to that and make MCP names readable.
    """
    p = snap.get("prompt") or {}
    tool, hint = p.get("tool") or "", p.get("hint") or ""
    msg = snap.get("msg") or ""
    if not tool and msg.startswith("(called ") and msg.endswith(")"):
        tool = msg[8:-1]
    detail = "$ " + hint if hint else "details in Claude Desktop"
    if tool.startswith("mcp__"):
        parts = tool.split("__")
        tool = parts[-1]
        if not hint and len(parts) > 2:
            detail = "via %s (MCP)" % parts[1]
    return tool or "a tool", detail


def clock(local_epoch_s):
    t = int(local_epoch_s) % 86400
    return "%02d:%02d" % (t // 3600, t % 3600 // 60)


def apply(msg, st, now, status_data):
    """Update st from one desktop message (now in ms). Returns the ack to send, or None.

    Malformed messages are ignored; a valid status snapshot is stored as st["snap"].
    """
    if not isinstance(msg, dict):
        return None
    if "time" in msg:  # [epoch seconds, tz offset seconds], sent on connect
        t = msg["time"]
        if isinstance(t, list) and len(t) == 2 and _int(t[0]) and _int(t[1]):
            st["sync"] = (t[0] + t[1], now)
        return None
    if "total" in msg:
        if valid_snapshot(msg):
            st["snap"] = msg
            st["seen"] = now
        return None
    cmd = msg.get("cmd")
    if not _str(cmd) or cmd == "char_begin":
        return None  # not acking char_begin refuses the folder push, per spec
    if cmd == "status":
        return {"ack": "status", "ok": True, "data": status_data()}
    if cmd in ("name", "owner"):
        name = msg.get("name")
        if not _str(name):
            return {"ack": cmd, "ok": False, "n": 0, "error": "name must be a string"}
        st[cmd] = name or st[cmd]
    if cmd in ("name", "owner", "unpair"):
        return {"ack": cmd, "ok": True, "n": 0}
    return {"ack": cmd, "ok": False, "n": 0, "error": "unsupported"}


def short(n):
    if n >= 1_000_000:
        return "%.1fM" % (n / 1_000_000)
    if n >= 1000:
        return "%.1fk" % (n / 1000)
    return str(n)


if __name__ == "__main__":
    lines, rest = take_lines(b'{"total":1}\n\n{"cmd":"sta')
    assert lines == [b'{"total":1}'] and rest == b'{"cmd":"sta'
    assert take_lines(b"x" * (MAX_LINE + 1))[1] == b""

    assert state({"total": 0}) == "idle"
    assert state({"total": 2, "running": 1}) == "busy"
    assert state({"total": 2, "running": 1, "waiting": 1}) == "attention"

    st = {"name": "Tufty", "owner": "", "snap": None, "seen": 0, "sync": None}
    assert apply({"total": 3, "running": 1}, st, 42, None) is None
    assert st["seen"] == 42 and st["snap"]["total"] == 3
    assert apply({"cmd": "status"}, st, 0, lambda: {"sec": False})["data"] == {"sec": False}
    assert apply({"cmd": "name", "name": "Clawd"}, st, 0, None) == {"ack": "name", "ok": True, "n": 0}
    assert st["name"] == "Clawd"
    assert apply({"cmd": "char_begin", "name": "x"}, st, 0, None) is None
    assert apply({"cmd": "bogus"}, st, 0, None)["ok"] is False
    assert apply({"evt": "turn"}, st, 0, None) is None

    assert apply({"cmd": "owner", "name": "Ada"}, st, 0, None)["ok"] and st["owner"] == "Ada"
    assert apply({"time": [1775731234, -25200]}, st, 7, None) is None and st["sync"] == (1775706034, 7)
    assert clock(1775706034) == "03:40"
    assert clean(["```python", "  print(1)  ", "", "```", "done"]) == ["print(1)", "done"]

    # malformed input from the unauthenticated link is ignored, never stored
    st = {"name": "Tufty", "owner": "", "snap": None, "seen": 0, "sync": None}
    for bad in ([1, 2], 5, "x", None, {"time": "x"}, {"time": [1]}, {"time": ["a", 0]},
                {"total": "six"}, {"total": 1, "running": True}, {"total": 1, "msg": 3},
                {"total": 1, "entries": "abc"}, {"total": 1, "entries": [1, 2]},
                {"total": 1, "prompt": "x"}, {"total": 1, "prompt": {"tool": 5}}, {"cmd": 5}):
        assert apply(bad, st, 1, None) is None, bad
    assert st["snap"] is None and st["sync"] is None
    assert apply({"cmd": "owner", "name": 7}, st, 0, None)["ok"] is False and st["owner"] == ""
    ok = {"total": 2, "running": 1, "waiting": 0, "msg": "m", "entries": ["a"], "tokens": 5,
          "tokens_today": 5, "prompt": {"id": "r", "tool": "Bash", "hint": "ls"}}
    assert apply(ok, st, 9, None) is None and st["snap"] is ok

    h = []
    assert merge(h, ["a", "b"]) == 2 and h == ["a", "b"]
    assert merge(h, ["a", "b"]) == 0  # keepalive repeats the window
    assert merge(h, ["b", "c", "```", "d"]) == 2 and h == ["a", "b", "c", "d"]
    assert merge(h, ["(no messages)"]) == 0
    assert merge(h, ["x"]) == 1 and h[-1] == "x"  # new turn, no overlap
    h = [str(i) for i in range(50)]
    assert merge(h, ["new"]) == 1 and len(h) == 50 and h[0] == "1" and h[-1] == "new"

    called = {"waiting": 1, "msg": "(called mcp__terminal__run_in_terminal)"}
    assert request(called) == ("run_in_terminal", "via terminal (MCP)")
    assert request({"prompt": {"tool": "Bash", "hint": "npm test"}}) == ("Bash", "$ npm test")
    assert request({"waiting": 1, "msg": "approve?"}) == ("a tool", "details in Claude Desktop")

    assert short(999) == "999" and short(31200) == "31.2k" and short(1_240_000) == "1.2M"
    print("ok")
