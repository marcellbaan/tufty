import gc
import os
import sys
import time

import wifi

sys.path.insert(0, "/system/apps/rackbuddy")
os.chdir("/system/apps/rackbuddy")

try:
    import requests
except ImportError:
    import urequests as requests

import config  # noqa: E402
import prom  # noqa: E402

badge.mode(HIRES)
W, H = screen.width, screen.height

BG = color.rgb(20, 20, 19)
TEXT = color.rgb(250, 249, 245)
DIM = (115, 114, 108)
LEVEL = {"ok": (120, 200, 140), "warn": (230, 170, 60), "crit": (225, 80, 70)}
TITLE_FONT = font.futile
LABEL_FONT = font.ark

TOP, GAP = 30, 6
COLS, ROWS = 2, 3
TW = (W - GAP * (COLS + 1)) // COLS
TH = (H - TOP - GAP * ROWS) // ROWS
PANELS = config.PANELS[: COLS * ROWS]

# one dict per metric: its samples over the window (oldest first), None = no data
tiles = [{"vals": None} for _ in PANELS]
PAGES = ["grid", "spark"] + list(range(len(PANELS))) + ["badge"]  # one detail page per metric in between
ui = {"page": 0, "host": 0}
net = {"msg": "STARTING", "ok_at": None, "next": 0, "off": None}


def rgb(c, a=255):
    return color.rgb(c[0], c[1], c[2], a)


def get(path):
    url = config.PROM_URL + path
    try:
        r = requests.get(url, timeout=3)
    except TypeError:  # older urequests has no timeout argument
        r = requests.get(url)
    try:
        return r.json()
    finally:
        r.close()


def refresh():
    """One blocking pass over every tile; the screen freezes for up to ~3 s per dead request."""
    if net["off"] is None:  # Prometheus' clock, minus our uptime, so no NTP is needed
        t = prom.server_time(get("/api/v1/query?query=time()"))
        if t is None:
            raise ValueError("no time()")
        net["off"] = t - time.ticks_ms() // 1000
    end = net["off"] + time.ticks_ms() // 1000
    sel = prom.selector(config.HOSTS[ui["host"]][1])
    good = 0
    for p, t in zip(PANELS, tiles):
        q = p["q"].replace("$SEL", sel)
        vals = prom.values(get(prom.range_path(q, end - config.WINDOW_S, end, config.STEP_S)))
        if vals:
            good += 1
        t["vals"] = vals  # None when the query matched nothing: say so rather than show stale data
    net["msg"] = "OK" if good == len(PANELS) else "%d/%d" % (good, len(PANELS))
    if good:
        net["ok_at"] = time.ticks_ms()


def poll(now):
    if not wifi.connect():  # firmware helper, called every frame like Pimoroni's own apps; reads /system/secrets.py
        net["off"] = None
        net["msg"] = "WIFI..."
        return
    if time.ticks_diff(now, net["next"]) < 0:
        return
    net["next"] = time.ticks_add(now, config.REFRESH_S * 1000)
    try:
        refresh()
    except Exception as e:  # unreachable host, bad JSON, proxy error page: keep running
        net["off"] = None
        net["msg"] = "PROM ERR"
        print("refresh failed:", repr(e))


def fit(text, width):
    if screen.measure_text(text)[0] <= width:
        return text
    while text and screen.measure_text(text + "...")[0] > width:
        text = text[:-1]
    return text + "..."


def tone(p, t, stale):
    """(colour, level) of a metric: grey when stale or empty."""
    v = t["vals"][-1] if t["vals"] else None
    if v is None:
        return DIM, None
    lv = prom.level(v, p)
    return (DIM if stale else LEVEL[lv]), lv


def value_pen(lv, stale):
    return rgb(DIM) if lv is None or stale else TEXT


def p_range(p):
    return p.get("min", 0), p.get("max")


def battery_color(pct):
    return LEVEL["ok"] if pct > 40 else LEVEL["warn"] if pct > 15 else LEVEL["crit"]


def value_text(p, t):
    return p["fmt"] % t["vals"][-1] if t["vals"] else "--"


def line(pts, ox, oy, c, width=2):
    screen.pen = rgb(c, 200)
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        screen.shape(shape.line(ox + x0, oy + y0, ox + x1, oy + y1, width))


def draw_grid(stale):
    for i, (p, t) in enumerate(zip(PANELS, tiles)):
        x, y = GAP + i % COLS * (TW + GAP), TOP + i // COLS * (TH + GAP)
        c, lv = tone(p, t, stale)
        screen.pen = rgb(c, 28)
        screen.rectangle(x, y, TW, TH)
        screen.pen = rgb(c)
        screen.rectangle(x, y, 2, TH)
        screen.font = LABEL_FONT
        screen.text(p["label"].upper(), x + 8, y + 4)
        screen.font = TITLE_FONT
        screen.pen = value_pen(lv, stale)
        screen.text(fit(value_text(p, t), TW - 14), x + 8, y + 14)
        if t["vals"]:
            line(prom.points(t["vals"], TW - 12, 16, *p_range(p)), x + 6, y + TH - 22, c)


def draw_spark(stale):
    rh = (H - TOP - GAP) // len(PANELS)
    for i, (p, t) in enumerate(zip(PANELS, tiles)):
        y = TOP + i * rh
        c, lv = tone(p, t, stale)
        screen.pen = rgb(c, 28 if i % 2 else 12)
        screen.rectangle(GAP, y, W - 2 * GAP, rh - 2)
        screen.pen = rgb(c)
        screen.rectangle(GAP, y, 2, rh - 2)
        screen.font = LABEL_FONT
        screen.text(p["label"].upper(), GAP + 8, y + rh // 2 - 5)
        txt = fit(value_text(p, t), 90)
        screen.font = TITLE_FONT
        screen.pen = value_pen(lv, stale)
        screen.text(txt, W - GAP - 4 - screen.measure_text(txt)[0], y + 2)
        if t["vals"]:
            line(prom.points(t["vals"], 130, rh - 10, *p_range(p)), 70, y + 3, c, 1)


def draw_detail(p, t, stale):
    c, lv = tone(p, t, stale)
    screen.font = LABEL_FONT
    screen.pen = rgb(c)
    screen.text(p["label"].upper(), GAP + 2, TOP)
    screen.font = TITLE_FONT
    screen.pen = value_pen(lv, stale)
    screen.text(fit(value_text(p, t), W - 2 * GAP), GAP + 2, TOP + 10)
    vals = t["vals"]
    gx, gy, gw, gh = GAP + 2, TOP + 48, W - 2 * GAP - 4, H - TOP - 48 - 34
    screen.pen = rgb(c, 18)
    screen.rectangle(gx, gy, gw, gh)
    if not vals:
        return
    lo, hi = prom.scale(vals, *p_range(p))
    for key in ("warn", "crit"):  # threshold lines, when they fall inside the graph
        if key in p and lo <= p[key] <= hi:
            screen.pen = rgb(LEVEL[key], 120)
            screen.rectangle(gx, gy + prom.y_of(p[key], gh, lo, hi), gw, 1)
    line(prom.points(vals, gw, gh, lo, hi), gx, gy, c)
    screen.font = LABEL_FONT
    screen.pen = rgb(DIM)
    stats = "MIN %s  AVG %s  MAX %s" % tuple(p["fmt"] % v for v in (min(vals), sum(vals) / len(vals), max(vals)))
    screen.text(fit(stats, W - 2 * GAP), gx, gy + gh + 6)
    screen.text("%d MIN" % (config.WINDOW_S // 60), gx, gy + gh + 18)


def battery_icon(x, y):
    """Always-on battery gauge: outline, level fill, and a bolt-ish plus while on USB."""
    pct = badge.battery_level()
    c = battery_color(pct)
    screen.pen = rgb(DIM)
    screen.rectangle(x, y, 22, 11)
    screen.rectangle(x + 22, y + 3, 2, 5)
    screen.pen = BG
    screen.rectangle(x + 1, y + 1, 20, 9)
    screen.pen = rgb(c)
    screen.rectangle(x + 2, y + 2, max(1, 18 * pct // 100), 7)
    if badge.usb_connected():
        screen.pen = TEXT
        screen.rectangle(x + 9, y + 3, 4, 5)


def fmt_dur(s):
    return "%dD %dH" % (s // 86400, s % 86400 // 3600) if s >= 86400 else "%dH %02dM" % (s // 3600, s % 3600 // 60) if s >= 3600 else "%dM %02dS" % (s // 60, s % 60)


def draw_badge(now):
    free, used = gc.mem_free(), gc.mem_alloc()
    fs = os.statvfs("/system")
    f_total, f_used = fs[2] * fs[0], (fs[2] - fs[3]) * fs[0]
    pct = badge.battery_level()
    up = time.ticks_ms() // 1000
    ok = "NEVER" if net["ok_at"] is None else fmt_dur(time.ticks_diff(now, net["ok_at"]) // 1000) + " AGO"
    rows = (  # label, value, bar fraction (None = no bar), colour
        ("BATTERY", "%d%%" % pct, pct / 100, battery_color(pct)),
        ("MEMORY", "%dK FREE" % (free // 1024), used / (used + free), LEVEL["ok"]),
        ("FLASH", "%.1f / %.0f MB" % (f_used / 1e6, f_total / 1e6), f_used / f_total, LEVEL["ok"]),
        ("VOLTAGE", "%.2f V" % badge.battery_voltage(), None, None),
        ("POWER", "USB" if badge.usb_connected() else "BATTERY", None, None),
        ("UPTIME", fmt_dur(up), None, None),
        ("WI-FI", wifi.ip() if wifi.is_connected() else "OFFLINE", None, None),
        ("LAST DATA", ok, None, None),
    )
    screen.font = LABEL_FONT
    y = TOP
    for label, value, frac, c in rows:
        screen.pen = rgb(DIM)
        screen.text(label, GAP + 4, y)
        screen.pen = TEXT
        screen.text(value, W - GAP - 4 - screen.measure_text(value)[0], y)
        if frac is not None:
            screen.pen = rgb(DIM, 60)
            screen.rectangle(GAP + 4, y + 12, W - 2 * GAP - 8, 3)
            screen.pen = rgb(c)
            screen.rectangle(GAP + 4, y + 12, max(1, int((W - 2 * GAP - 8) * min(frac, 1))), 3)
            y += 8
        y += 20


def buttons(now):
    h = (badge.pressed(BUTTON_C) - badge.pressed(BUTTON_A)) % len(config.HOSTS)
    if h:  # A: previous machine, C: next; refetch at once and drop the old machine's data
        ui["host"] = (ui["host"] + h) % len(config.HOSTS)
        net["next"] = now
        net["ok_at"] = None
        for t in tiles:
            t["vals"] = None
    if badge.pressed(BUTTON_DOWN):
        ui["page"] = (ui["page"] + 1) % len(PAGES)
    if badge.pressed(BUTTON_UP):
        ui["page"] = (ui["page"] - 1) % len(PAGES)


def update():
    now = time.ticks_ms()
    poll(now)
    buttons(now)
    stale = net["ok_at"] is None or time.ticks_diff(now, net["ok_at"]) > 3 * config.REFRESH_S * 1000 + 5000

    screen.pen = BG
    screen.clear()
    screen.font = TITLE_FONT
    screen.pen = rgb(LEVEL["ok"] if not stale else DIM)
    screen.text("RACKBUDDY", GAP, 4)
    screen.font = LABEL_FONT
    battery_icon(W - GAP - 24, 8)
    tag = "%s %s  %d/%d" % (config.HOSTS[ui["host"]][0].upper(), net["msg"], ui["page"] + 1, len(PAGES))
    screen.text(tag, W - GAP - 32 - screen.measure_text(tag)[0], 10)

    page = PAGES[ui["page"]]
    if page == "grid":
        draw_grid(stale)
    elif page == "spark":
        draw_spark(stale)
    elif page == "badge":
        draw_badge(now)
    else:
        draw_detail(PANELS[page], tiles[page], stale)
    screen.vignette(0.3)


run(update)
