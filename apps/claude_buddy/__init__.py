import gc
import json
import os
import sys
import time

import bluetooth

sys.path.insert(0, "/system/apps/claude_buddy")
os.chdir("/system/apps/claude_buddy")

import buddy  # noqa: E402

badge.mode(HIRES)
screen.antialias = image.X4
W, H = screen.width, screen.height

STALE_MS = 30_000
HEADER_H = 96

# Nordic UART Service, as Claude Desktop's Hardware Buddy expects
_UART = bluetooth.UUID("6e400001-b5a3-f393-e0a9-e50e24dcca9e")
_TX = (bluetooth.UUID("6e400003-b5a3-f393-e0a9-e50e24dcca9e"), 0x0010)  # notify
_RX = (bluetooth.UUID("6e400002-b5a3-f393-e0a9-e50e24dcca9e"), 0x0004 | 0x0008)  # write (+no response)

COLORS = {
    "idle": color.rgb(40, 150, 90),
    "busy": color.rgb(40, 110, 220),
    "attention": color.rgb(235, 130, 20),
    "disconnected": color.rgb(80, 80, 80),
}
BG = color.rgb(15, 15, 20)
TEXT = color.rgb(235, 235, 235)
DIM = color.rgb(110, 110, 110)
WHITE = color.rgb(255, 255, 255)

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
st = {"name": NAME, "snap": None, "seen": 0}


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


def centered(text, y):
    screen.text(text, (W - screen.measure_text(text)[0]) / 2, y)


def draw(online):
    snap = st["snap"]
    word = buddy.state(snap) if (online and snap) else "disconnected"

    screen.pen = BG
    screen.clear()
    screen.pen = COLORS[word]
    screen.rectangle(0, 0, W, HEADER_H)

    screen.pen = WHITE
    screen.font = font.more
    centered(word.upper(), 22)
    screen.font = font.smart
    if word == "disconnected":
        if conn is None:
            centered("waiting for Claude", 62)
        else:
            centered("no status for 30s" if snap else "connected, no status yet", 62)

    screen.pen = TEXT if online else DIM
    if snap:
        screen.text(
            "%d sessions  %d running  %d waiting"
            % (snap.get("total", 0), snap.get("running", 0), snap.get("waiting", 0)),
            12,
            HEADER_H + 14,
        )
        screen.text(fit(snap.get("msg") or "", W - 24), 12, HEADER_H + 44)
        screen.font = font.sins
        screen.text("%s tokens today" % buddy.short(snap.get("tokens_today", 0)), 12, H - 22)
    else:
        screen.font = font.sins
        screen.pen = DIM
        screen.text("Developer > Open Hardware Buddy > Connect", 12, HEADER_H + 14)

    screen.font = font.sins
    screen.pen = DIM
    screen.text(NAME, W - 12 - screen.measure_text(NAME)[0], H - 22)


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
    draw(online)


ble.irq(irq)
advertise()
run(update)
