# tufty

Prototype: a Pimoroni Tufty 2350 as a [Claude Desktop Hardware Buddy](https://github.com/anthropics/claude-desktop-buddy).
The badge speaks the buddy BLE protocol directly (Nordic UART Service, newline-delimited JSON)
and shows what your Claude sessions are doing.

```
apps/claude_buddy/   badge app, mirrors /system/apps/claude_buddy on the badge
  __init__.py        BLE peripheral + drawing (Badgeware APIs)
  buddy.py           protocol logic, no badge deps; `make test` runs its self-check on the Mac
```

## Screen

An amber phosphor terminal (scanlines, bloom glow, vignette), drawn only from what Claude
Desktop sends over BLE. Design canvas: a private design canvas (direction B).

| Header | When | Screen | Rear LEDs |
|---|---|---|---|
| `// IDLE` | connected, nothing running | log of recent `entries` | very dim |
| `// BUSY` | `running > 0` | log of recent `entries`, blinking cursor | dim amber |
| `// WAIT` | `waiting > 0`, permission prompt | inverted amber: tool and command | pulsing |
| `// NO CARRIER` | no link, or no status for 30 s | dimmed last log | off |

Header shows the owner name and a clock set from the desktop's time sync; footer shows session
counts and tokens today. Code fences and blank lines are dropped from the log.

Only Claude Desktop's **Code tab** sessions are reported over Hardware Buddy; Chat and Cowork
are not, so they always look idle.

## Use

Needs `mpremote` (`uv tool install mpremote`) and the badge on USB (data cable, badge awake).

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

Badgeware firmware (v3.1.1 through the v4.0.0 IDE pre-releases) builds MicroPython without
`MICROPY_PY_BLUETOOTH_ENABLE_PAIRING_BONDING`, so the badge can't do LE Secure Connections
pairing. Anyone within BLE range can sniff session counts and message lines. The status ack
reports `"sec": false`.

Because of that, approving or denying permission prompts from the badge is deliberately
not implemented. Plan: enable pairing in [pimoroni/badger2350](https://github.com/pimoroni/badger2350)
and send that upstream as a PR before adding approvals.

Not implemented: folder push (refused by not acking `char_begin`), turn events (ignored).
