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
W, H = screen.width, screen.height

STALE_MS = 30_000

# Cyberpunk HUD in Claude colours (design K on the canvas)
CLAY = (217, 119, 87)
IVORY = (250, 249, 245)
OAT = (227, 218, 204)
SKY = (106, 155, 204)
GREY = (115, 114, 108)  # warm grey
BG = color.rgb(20, 20, 19)  # Slate
TEXT = color.rgb(*IVORY)
TITLE_FONT = font.futile
LABEL_FONT = font.ark
LOG_FONT = font.compass
LOG_TOP, LOG_H = 84, 118  # the clipped data panel
STRIPES = None  # hazard stripes, built once on first use
INFO_MS = 30_000  # info screen closes itself
SCROLL_MS = 15_000  # scrollback snaps back to live

BOOT_S = time.time()  # uptime from the RTC; ticks_ms wraps after ~12 days

try:
    with open("VERSION") as f:  # written by `make deploy`
        VERSION = f.read().strip()
except OSError:
    VERSION = "dev"


def rgb(c, a=255):
    return color.rgb(c[0], c[1], c[2], a)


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
history = []  # last 50 transcript lines, merged from the desktop's sliding windows
ui = {"info": False, "info_at": 0, "scroll": 0, "scroll_at": 0, "new": 0}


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
        for _ in range(3):  # a full notify queue usually drains within a few ms
            try:
                ble.gatts_notify(conn, tx, data[i : i + n])
                break
            except OSError:
                time.sleep_ms(20)
        else:
            return  # ponytail: gives up on a stuck link; desktop re-polls status every few seconds


def status_data():
    return {
        "name": st["name"],
        "sec": False,  # this firmware has no BLE pairing; see README
        "bat": {
            "pct": badge.battery_level(),
            "mV": int(badge.battery_voltage() * 1000),
            "usb": badge.usb_connected(),
        },
        "sys": {"up": time.time() - BOOT_S, "heap": gc.mem_free()},
    }


def fit(text, width):
    if screen.measure_text(text)[0] <= width:
        return text
    while text and screen.measure_text(text + "...")[0] > width:
        text = text[:-1]
    return text + "..."


def poly(*pts):
    return shape.custom([vec2(x, y) for x, y in pts])


def chroma_text(text, x, y, main, spread):
    """Title with a colour-split edge: sky left, oat right, main colour on top."""
    screen.pen = rgb(SKY, 200)
    screen.text(text, x - spread, y)
    screen.pen = rgb(OAT, 170)
    screen.text(text, x + spread, y)
    screen.pen = main
    screen.text(text, x, y)


def now_clock(now):
    if not st["sync"]:
        return "--:--"
    local, at = st["sync"]
    secs = time.ticks_diff(now, at) // 1000
    if secs >= 3600:  # re-anchor hourly; ticks_diff is only valid for ~6 days
        local, at = local + secs, time.ticks_add(at, secs * 1000)
        st["sync"] = (local, at)
        secs = 0
    return buddy.clock(local + secs)


def hazard_frame():
    global STRIPES
    if STRIPES is None:
        STRIPES = [shape.line(x, -10, x + 260, 250, 6) for x in range(-260, W + 10, 16)]
    screen.pen = rgb(CLAY)
    for stripe in STRIPES:
        screen.shape(stripe)
    screen.pen = BG
    screen.rectangle(6, 6, W - 12, H - 12)


def grid(accent):
    screen.pen = rgb(accent, 18)
    for x in range(0, W, 16):
        screen.rectangle(x, 0, 1, H)
    for y in range(0, H, 16):
        screen.rectangle(0, y, W, 1)


def panel(accent, title, tag):
    x0, y0, x1, y1, c = 10, LOG_TOP, W - 10, LOG_TOP + LOG_H, 12
    corners = ((x0, y0), (x1 - c, y0), (x1, y0 + c), (x1, y1), (x0 + c, y1), (x0, y1 - c))
    screen.pen = color.rgb(20, 20, 19, 210)
    screen.shape(poly(*corners))
    screen.pen = rgb(accent, 150)
    screen.shape(poly(*corners).stroke(1))
    screen.font = LABEL_FONT
    screen.pen = rgb(accent)
    screen.text(title, x0 + 8, y0 + 5)
    screen.pen = rgb(accent, 150)
    screen.text(tag, x1 - 8 - screen.measure_text(tag)[0], y0 + 5)


def log_rows():
    screen.font = LOG_FONT
    lh = int(screen.measure_text("Ag")[1]) + 3
    return (LOG_H - 22) // lh, lh


def draw_log(snap, online):
    lines = history
    if not lines and snap:  # nothing merged yet: fall back to the one-line summary
        lines = buddy.clean([snap.get("msg") or ""])
    rows, lh = log_rows()
    end = len(lines) - ui["scroll"]
    shown = lines[max(0, end - rows) : end]
    for i, line in enumerate(shown):
        newest = i == len(shown) - 1 and ui["scroll"] == 0
        alpha = 110 + 145 * (i + 1) // max(len(shown), 1)
        if online:
            screen.pen = rgb(IVORY) if newest else color.rgb(194, 192, 182, alpha)
        else:
            screen.pen = rgb(GREY, alpha)
        screen.text(fit("> " + line, W - 36), 18, LOG_TOP + 19 + i * lh)


def ago(ms):
    s = ms // 1000
    if s < 60:
        return "%dS" % s
    if s < 3600:
        return "%dM %02dS" % (s // 60, s % 60)
    return "%dH %02dM" % (s // 3600, s % 3600 // 60)


def draw_info(now):
    rows = (
        ("NAME", NAME.upper()),
        ("LINK", "CONNECTED" if conn is not None else "ADVERTISING"),
        ("CRYPT", "NONE (NO PAIRING IN FIRMWARE)"),
        ("LAST", ago(time.ticks_diff(now, st["seen"])) + " AGO" if st["snap"] else "NO STATUS YET"),
        ("BATT", "%d%%%s" % (badge.battery_level(), " USB" if badge.usb_connected() else "")),
        ("UP", ago((time.time() - BOOT_S) * 1000)),
        ("MEM", "%dK FREE" % (gc.mem_free() // 1024)),
        ("BUILD", VERSION.upper()),
    )
    screen.font = LABEL_FONT
    for i, (k, v) in enumerate(rows):
        y = LOG_TOP + 19 + i * 11
        screen.pen = rgb(CLAY)
        screen.text(k, 18, y)
        screen.pen = TEXT
        screen.text(fit(v, W - 90), 70, y)


def draw_request(snap):
    tool, detail = buddy.request(snap)
    screen.font = TITLE_FONT
    chroma_text(fit(tool.upper(), W - 40), 18, LOG_TOP + 20, rgb(IVORY), 1)
    screen.font = LOG_FONT
    screen.pen = rgb(CLAY, 30)
    screen.rectangle(18, LOG_TOP + 58, W - 36, 18)
    screen.pen = rgb(CLAY)
    screen.rectangle(18, LOG_TOP + 58, 2, 18)
    screen.pen = color.rgb(240, 238, 230)
    screen.text(fit(detail, W - 50), 25, LOG_TOP + 61)
    screen.font = LABEL_FONT
    screen.pen = rgb(CLAY)
    screen.text("> APPROVE IN CLAUDE DESKTOP", 18, LOG_TOP + 90)


BARCODE = (1, 2, 1, 3, 1, 1, 2, 1, 3, 2, 1, 1, 2, 3, 1, 2, 1, 1, 3, 1)


def footer(snap, accent):
    screen.font = LABEL_FONT
    y = H - 18
    screen.pen = rgb(accent)
    screen.text("TOK/DAY", 10, y)
    screen.pen = TEXT
    screen.text(buddy.short(snap.get("tokens_today", 0)).upper() if snap else "-", 12 + screen.measure_text("TOK/DAY ")[0], y)
    x = 128
    screen.pen = rgb(accent, 150)
    for w in BARCODE:
        screen.rectangle(x, y, w, 9)
        x += w + 1
    tag = "TUFTY-" + NAME[-4:]
    screen.pen = rgb(GREY)
    screen.text(tag, W - 10 - screen.measure_text(tag)[0], y)


def leds(word):
    if word == "attention":
        badge.caselights(1 if badge.ticks // 150 % 2 else 0)  # strobe
    else:
        badge.caselights({"busy": 0.2, "idle": 0.05}.get(word, 0))


def draw(online, now):
    snap = st["snap"] or {}
    word = buddy.state(snap) if online else "offline"
    attention = word == "attention"
    accent = CLAY if online else GREY

    screen.pen = BG
    screen.clear()
    if attention:
        hazard_frame()
    grid(accent)

    # header bar with an angled end, then the clock
    screen.pen = rgb(CLAY if attention else (OAT if online else (61, 61, 58)))
    screen.shape(poly((0, 10), (226, 10), (208, 28), (0, 28)))
    screen.font = LABEL_FONT
    screen.pen = BG
    screen.text(fit("CLAUDE//LINK > " + (st["owner"] or "YOU").upper(), 190), 10, 14)
    screen.font = TITLE_FONT
    clk = now_clock(now)
    screen.pen = rgb(accent)
    screen.text(clk, W - 10 - screen.measure_text(clk)[0], 6)
    screen.font = LABEL_FONT
    sync = "SYNCED" if st["sync"] else "NO SYNC"
    screen.text(sync, W - 10 - screen.measure_text(sync)[0], 30)

    # status title and session blocks
    screen.font = TITLE_FONT
    title = {"busy": "EXECUTING", "idle": "STANDBY", "attention": "AUTH REQ"}.get(word, "LINK LOST")
    chroma_text(title, 10, 38, rgb(IVORY if attention else CLAY), 3 if word == "offline" else 2)
    total = min(snap.get("total", 0), 8)
    lit = snap.get("waiting") or snap.get("running", 0)
    for i in range(max(total, 1)):
        x = 10 + i * 17
        lit_c = IVORY if attention else accent
        screen.pen = rgb(lit_c) if (online and i < lit) else rgb(lit_c, 50)
        screen.shape(poly((x + 4, 70), (x + 18, 70), (x + 14, 76), (x, 76)))
    screen.font = LABEL_FONT
    screen.pen = rgb(accent)
    if online:
        sess = "%d %s / %d SESS" % (lit, "WAIT" if attention else "RUN", snap.get("total", 0))
    else:
        sess = "NO STATUS 30S" if conn is not None else ("PAIR: " + NAME if not snap else "NO LINK")
    screen.text(sess, 22 + max(total, 1) * 17, 69)

    if attention:  # a prompt always wins over the info screen and scrollback
        panel(CLAY, "INCOMING REQUEST", "PRIORITY 1")
        draw_request(snap)
    elif ui["info"]:
        panel(accent, "SYSTEM INFO", "B: CLOSE")
        draw_info(now)
    elif ui["scroll"]:
        rows, _ = log_rows()
        older = max(0, len(history) - ui["scroll"] - rows)
        panel(accent, "SCROLLBACK", ("+%d NEW  " % ui["new"] if ui["new"] else "") + "^ %d OLDER" % older)
        draw_log(snap, online)
    else:
        panel(accent, "DATA STREAM" if online else "LAST BUFFER", "RX" if online else "STALE")
        draw_log(snap, online)

    footer(snap, accent)

    if online and not attention:
        screen.bloom(170, 140, 3)  # high threshold keeps Clay saturated
    if not online:
        screen.noise(0.15, 60)
    screen.vignette(0.5)
    leds(word)


def buttons(now):
    # A (approve) and C (deny) are reserved until the firmware supports encrypted pairing.
    if badge.pressed(BUTTON_B):
        ui["info"] = not ui["info"]
        ui["info_at"] = now
    rows, _ = log_rows()
    if badge.pressed(BUTTON_UP):
        ui["scroll"] = min(ui["scroll"] + 1, max(len(history) - rows, 0))
        ui["scroll_at"] = now
    if badge.pressed(BUTTON_DOWN):
        ui["scroll"] = max(ui["scroll"] - 1, 0)
        ui["scroll_at"] = now
    if ui["info"] and time.ticks_diff(now, ui["info_at"]) > INFO_MS:
        ui["info"] = False
    if ui["scroll"] and time.ticks_diff(now, ui["scroll_at"]) > SCROLL_MS:
        ui["scroll"] = 0
    if not ui["scroll"]:
        ui["new"] = 0


def update():
    global inbox
    while rx_q:
        inbox += rx_q.pop(0)
    lines, inbox = buddy.take_lines(inbox)
    now = time.ticks_ms()
    for line in lines:
        try:
            msg = json.loads(line)
            reply = buddy.apply(msg, st, now, status_data)
            if reply:
                send(reply)
            if st["snap"] is msg:  # a valid snapshot was just stored
                added = buddy.merge(history, msg.get("entries", []))
                if ui["scroll"]:  # keep the scrolled view on the same lines
                    rows, _ = log_rows()
                    ui["scroll"] = min(ui["scroll"] + added, max(len(history) - rows, 0))
                    ui["new"] += added
        except Exception as e:  # never let one bad message from the open link kill the app
            print("dropped message:", repr(e))

    buttons(now)

    online = conn is not None and st["snap"] is not None and time.ticks_diff(now, st["seen"]) < STALE_MS
    draw(online, now)


ble.irq(irq)
advertise()
run(update)
