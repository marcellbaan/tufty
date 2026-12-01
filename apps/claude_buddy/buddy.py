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
        if line and not line.startswith("```"):
            out.append(line)
    return out


def label(snap, online):
    if not online:
        return "NO CARRIER"
    return {"attention": "WAIT", "busy": "BUSY", "idle": "IDLE"}[state(snap)]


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
    """Update st from one desktop message (now in ms). Returns the ack to send, or None."""
    if "time" in msg:  # [epoch seconds, tz offset seconds], sent on connect
        st["sync"] = (msg["time"][0] + msg["time"][1], now)
        return None
    if "total" in msg:
        st["snap"] = msg
        st["seen"] = now
        return None
    cmd = msg.get("cmd")
    if cmd is None or cmd == "char_begin":
        return None  # not acking char_begin refuses the folder push, per spec
    if cmd == "status":
        return {"ack": "status", "ok": True, "data": status_data()}
    if cmd in ("name", "owner"):
        st[cmd] = msg.get("name") or st[cmd]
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
    assert label({"waiting": 1}, True) == "WAIT" and label({}, False) == "NO CARRIER"

    called = {"waiting": 1, "msg": "(called mcp__terminal__run_in_terminal)"}
    assert request(called) == ("run_in_terminal", "via terminal (MCP)")
    assert request({"prompt": {"tool": "Bash", "hint": "npm test"}}) == ("Bash", "$ npm test")
    assert request({"waiting": 1, "msg": "approve?"}) == ("a tool", "details in Claude Desktop")

    assert short(999) == "999" and short(31200) == "31.2k" and short(1_240_000) == "1.2M"
    print("ok")
