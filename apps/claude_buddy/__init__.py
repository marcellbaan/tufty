import gc
import json
import math
import os
import sys
import time

import bluetooth

sys.path.insert(0, "/system/apps/claude_buddy")
os.chdir("/system/apps/claude_buddy")

import buddy  # noqa: E402

badge.mode(HIRES)
W, H = screen.width, screen.height

STALE_MS = 30_000
LINE_H = 18
TOP, BOTTOM = 40, H - 36  # log area between the dashed rules

# Fallout-style amber phosphor terminal
AMBER = (255, 176, 0)
BG = color.rgb(13, 8, 0)
INK = color.rgb(20, 11, 0)  # text on the inverted "needs you" screen
DIM = color.rgb(122, 90, 26)
SCANLINE = color.rgb(0, 0, 0, 70)
TEXT_FONT = font.vest
BIG_FONT = font.ignore

# Nordic UART Service, as Claude Desktop's Hardware Buddy expects
_UART = bluetooth.UUID("6e400001-b5a3-f393-e0a9-e50e24dcca9e")
_TX = (bluetooth.UUID("6e400003-b5a3-f393-e0a9-e50e24dcca9e"), 0x0010)  # notify
_RX = (bluetooth.UUID("6e400002-b5a3-f393-e0a9-e50e24dcca9e"), 0x0004 | 0x0008)  # write (+no response)

ble = bluetooth.BLE()
ble.active(True)
((tx, rx),) = ble.gatts_register_services(((_UART, (_TX, _RX)),))
ble.gatts_set_buffer(rx, 512)
try:
    ble.config(mtu=247)
except (OSError, ValueError):
    pass

mac = ble.config("mac")[1]
NAME = "Claude-Tufty-%02X%02X" % (mac[-2], mac[-1])
ble.config(gap_name=NAME)


def _ad(kind, value):
    return bytes((len(value) + 1, kind)) + value


# Name in the advert (the desktop picker filters on it), service UUID in the scan response.
ADV = _ad(0x01, b"\x06") + _ad(0x09, NAME.encode())
RESP = _ad(0x07, bytes(_UART))

conn = None
mtu = 23
rx_q = []  # filled by the BLE IRQ, drained in update(), so the IRQ never races the parser
inbox = b""
st = {"name": NAME, "owner": "", "snap": None, "seen": 0, "sync": None}


def advertise():
    ble.gap_advertise(100_000, adv_data=ADV, resp_data=RESP)


def irq(event, data):
    global conn, mtu
    if event == 1:  # central connected
        conn = data[0]
    elif event == 2:  # central disconnected
        conn = None
        mtu = 23
        advertise()
    elif event == 3 and data[1] == rx:  # desktop wrote to RX
        rx_q.append(ble.gatts_read(rx))
    elif event == 21:  # MTU exchanged
        mtu = data[1]


def send(obj):
    if conn is None:
        return
    data = json.dumps(obj).encode() + b"\n"
    n = mtu - 3
    for i in range(0, len(data), n):
        try:
            ble.gatts_notify(conn, tx, data[i : i + n])
        except OSError:
            return  # ponytail: drops the rest on a full TX queue; desktop re-polls status every few seconds


def status_data():
    return {
        "name": st["name"],
        "sec": False,  # this firmware has no BLE pairing; see README
        "bat": {
            "pct": badge.battery_level(),
            "mV": int(badge.battery_voltage() * 1000),
            "usb": badge.usb_connected(),
        },
        "sys": {"up": time.ticks_ms() // 1000, "heap": gc.mem_free()},
    }


def fit(text, width):
    if screen.measure_text(text)[0] <= width:
        return text
    while text and screen.measure_text(text + "...")[0] > width:
        text = text[:-1]
    return text + "..."


def amber(alpha=255):
    return color.rgb(AMBER[0], AMBER[1], AMBER[2], alpha)


def rule(y, pen):
    screen.pen = pen
    for x in range(10, W - 10, 6):
        screen.rectangle(x, y, 3, 1)


def cursor_on():
    return badge.ticks // 500 % 2 == 0


def now_clock(now):
    if not st["sync"]:
        return "--:--"
    local, at = st["sync"]
    return buddy.clock(local + time.ticks_diff(now, at) // 1000)


def draw_log(snap, online, fg):
    lines = buddy.clean(snap.get("entries") or [snap.get("msg") or ""]) if snap else []
    prompt = "> " if online else "> waiting for Claude..."
    y = BOTTOM - LINE_H
    screen.pen = fg
    screen.text(prompt, 10, y)
    if online and cursor_on():
        screen.rectangle(10 + screen.measure_text(prompt)[0], y + 2, 8, LINE_H - 5)
    rows = (y - TOP) // LINE_H
    shown = lines[-rows:]
    for i, line in enumerate(reversed(shown)):  # entries arrive oldest first; newest sits above the prompt
        alpha = 255 - i * 140 // max(rows, 1)
        screen.pen = amber(alpha) if online else DIM
        screen.text(fit("  " + line, W - 20), 10, y - (i + 1) * LINE_H)


def draw_prompt(snap):
    p = snap.get("prompt") or {}
    screen.pen = INK
    screen.text("CLAUDE WANTS TO RUN:", 10, 46)
    screen.font = BIG_FONT
    screen.text(fit(p.get("tool") or "a tool", W - 20), 10, 68)
    screen.font = TEXT_FONT
    hint = fit("$ " + (p.get("hint") or ""), W - 36)
    screen.shape(shape.rectangle(10, 110, W - 20, LINE_H + 10).stroke(1))
    screen.text(hint, 18, 115)
    screen.text("> approve in Claude Desktop", 10, 152)
    if cursor_on():
        screen.rectangle(10 + screen.measure_text("> approve in Claude Desktop")[0] + 2, 154, 8, LINE_H - 5)


def leds(word):
    if word == "attention":
        badge.caselights(0.5 + 0.5 * math.sin(badge.ticks / 300))
    else:
        badge.caselights({"busy": 0.15, "idle": 0.04}.get(word, 0))


def draw(online, now):
    snap = st["snap"] or {}
    word = buddy.state(snap) if online else "offline"
    attention = word == "attention"
    fg = INK if attention else (amber() if online else DIM)

    screen.pen = amber() if attention else BG
    screen.clear()
    screen.font = TEXT_FONT

    clk = now_clock(now)
    screen.pen = fg
    screen.text(clk, W - 10 - screen.measure_text(clk)[0], 8)
    who = (st["owner"] or "YOU").upper()
    screen.text(fit("> %s@CLAUDE // %s" % (who, buddy.label(snap, online)), W - 70), 10, 8)
    rule(30, fg)
    rule(H - 28, fg)

    if attention:
        draw_prompt(snap)
    else:
        draw_log(snap, online, fg)

    screen.pen = fg
    if snap:
        if online:
            left = "%d %s  %d SESS" % (
                snap.get("waiting") or snap.get("running", 0),
                "WAIT" if attention else "RUN",
                snap.get("total", 0),
            )
        else:
            left = "NO STATUS 30S" if conn is not None else "NO LINK"
        right = "%s TOK TODAY" % buddy.short(snap.get("tokens_today", 0))
    else:
        left, right = "PAIR: " + NAME, ""
    screen.text(left, 10, H - 22)
    screen.text(right, W - 10 - screen.measure_text(right)[0], H - 22)

    screen.pen = SCANLINE
    for y in range(0, H, 3):
        screen.rectangle(0, y, W, 1)
    if online and not attention:
        screen.bloom(90, 220, 3)  # phosphor glow; ~11 ms/frame, ~33 ms total at HIRES
    screen.vignette(0.6)
    leds(word)


def update():
    global inbox
    while rx_q:
        inbox += rx_q.pop(0)
    lines, inbox = buddy.take_lines(inbox)
    now = time.ticks_ms()
    for line in lines:
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        reply = buddy.apply(msg, st, now, status_data)
        if reply:
            send(reply)

    online = conn is not None and st["snap"] is not None and time.ticks_diff(now, st["seen"]) < STALE_MS
    draw(online, now)


ble.irq(irq)
advertise()
run(update)
