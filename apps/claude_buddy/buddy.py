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


def apply(msg, st, now, status_data):
    """Update st from one desktop message. Returns the ack to send, or None."""
    if "total" in msg:
        st["snap"] = msg
        st["seen"] = now
        return None
    cmd = msg.get("cmd")
    if cmd is None or cmd == "char_begin":
        return None  # not acking char_begin refuses the folder push, per spec
    if cmd == "status":
        return {"ack": "status", "ok": True, "data": status_data()}
    if cmd == "name":
        st["name"] = msg.get("name") or st["name"]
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

    st = {"name": "Tufty", "snap": None, "seen": 0}
    assert apply({"total": 3, "running": 1}, st, 42, None) is None
    assert st["seen"] == 42 and st["snap"]["total"] == 3
    assert apply({"cmd": "status"}, st, 0, lambda: {"sec": False})["data"] == {"sec": False}
    assert apply({"cmd": "name", "name": "Clawd"}, st, 0, None) == {"ack": "name", "ok": True, "n": 0}
    assert st["name"] == "Clawd"
    assert apply({"cmd": "char_begin", "name": "x"}, st, 0, None) is None
    assert apply({"cmd": "bogus"}, st, 0, None)["ok"] is False
    assert apply({"evt": "turn"}, st, 0, None) is None

    assert short(999) == "999" and short(31200) == "31.2k" and short(1_240_000) == "1.2M"
    print("ok")
