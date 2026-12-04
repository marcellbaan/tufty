# tufty

Prototype: a Pimoroni Tufty 2350 as a [Claude Desktop Hardware Buddy](https://github.com/anthropics/claude-desktop-buddy).
The badge speaks the buddy BLE protocol directly (Nordic UART Service, newline-delimited JSON)
and shows what your Claude sessions are doing.

```
pyproject.toml       uv project: pinned dev tools (mpremote); uv.lock is committed
Makefile             test / deploy / run / repl, all via `uv run`
apps/claude_buddy/   badge app, mirrors /system/apps/claude_buddy on the badge
  __init__.py        BLE peripheral + drawing (Badgeware APIs)
  buddy.py           protocol logic, no badge deps; `make test` runs its self-check on the Mac
```

## Screen

A cyberpunk HUD in Claude's palette (Slate background, Ivory text, Clay accent, Oat header,
Sky/Oat colour-split titles), drawn only from what Claude Desktop sends over BLE. Design canvas:
a private design canvas (direction K). Earlier themes are in git history:
neon cyberpunk (direction I) at `ab6d80f`, amber phosphor terminal (direction B) at `bcebfea`.

| Title | When | Screen | Rear LEDs |
|---|---|---|---|
| `STANDBY` | connected, nothing running | data stream of recent `entries` | very dim |
| `EXECUTING` | `running > 0` | data stream, newest line in yellow | dim |
| `AUTH REQ` | `waiting > 0`, permission prompt | hazard frame, tool and command | strobe |
| `LINK LOST` | no link, or no status for 30 s | grey grid, static, last buffer | off |

Header shows the owner name and a clock set from the desktop's time sync; slanted blocks show
sessions (lit = running or waiting); footer shows tokens today. Code fences and blank lines are
dropped from the log. About 22–29 fps at 320×240.

## Buttons

| Button | Does |
|---|---|
| A / C | reserved for approve / deny, once the firmware supports encrypted pairing |
| B | info screen: BLE name, link, encryption, last status age, battery, uptime, memory, build (closes after 30 s) |
| UP / DOWN | scroll the badge's own 50-line history; `+N NEW` while scrolled, back to live after 15 s |
| HOME / RESET | firmware: menu / reset |

A permission prompt always takes over the screen, whatever view is open.

Only Claude Desktop's **Code tab** sessions are reported over Hardware Buddy; Chat and Cowork
are not, so they always look idle.

## Use

Needs [uv](https://docs.astral.sh/uv/) and the badge on USB (data cable, badge awake). The Makefile runs
everything through `uv run`, which installs the pinned dev tools (`mpremote`) into `.venv` on first use.
The badge app itself has no Python dependencies: it runs on the Badgeware MicroPython firmware.

```
make test     # protocol self-check on the Mac
make deploy   # copy the app to the badge
make run      # deploy, start it, stream output (Ctrl-C to stop)
```

Then in Claude Desktop: Help → Troubleshooting → Enable Developer Mode, then
Developer → Open Hardware Buddy… → Connect → pick `Claude-Tufty-XXXX`.
After a reset the app is also in the badge menu as "Claude Buddy".

`make deploy` remounts the badge's `/system` partition writable (the firmware mounts it
read-only for disk mode). Disk mode still works as a fallback: double-tap RESET and copy
`apps/claude_buddy` into `apps/` on the TUFTY drive.

## Security: the link is NOT encrypted

Badgeware firmware for the Tufty ([pimoroni/tufty2350](https://github.com/pimoroni/tufty2350), v3.1.1)
builds MicroPython without `MICROPY_PY_BLUETOOTH_ENABLE_PAIRING_BONDING`, so the badge can't pair.
Anyone within BLE range can sniff session counts and transcript lines, or connect and write to the
badge (malformed writes are ignored). The status ack reports `"sec": false`.

Turning the flag on is not enough: MicroPython's BTstack backend can't show a passkey and keeps
bonds in RAM only. The open upstream attempts
([micropython#17469](https://github.com/micropython/micropython/pull/17469),
[#14291](https://github.com/micropython/micropython/pull/14291)) aren't a viable path (one is
unreviewed generated code, the other abandoned), so there is no fix on the horizon. Real pairing
would mean writing and upstreaming a proper BTstack pairing implementation for MicroPython.

Approving or denying permission prompts from the badge (A / C) is deliberately left out.

Not implemented: folder push (refused by not acking `char_begin`), turn events (ignored).
