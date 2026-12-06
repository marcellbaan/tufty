# Tufty badge apps

Two apps for the [Pimoroni Tufty 2350](https://shop.pimoroni.com) badge:

- **[RackBuddy](#rackbuddy)**: a Prometheus / VictoriaMetrics display for your rack.
- **[ClaudeBuddy](#claudebuddy)**: a desk display for what your Claude Code sessions are doing,
  built on [Claude Desktop's Hardware Buddy](https://github.com/anthropics/claude-desktop-buddy).

Not an official Anthropic or Pimoroni project.

## What you need

- A Tufty 2350 running Pimoroni's Badgeware firmware (tested on v3.1.1).
- A USB-C **data** cable (charge-only cables won't show the badge as a drive).
- For RackBuddy: [uv](https://docs.astral.sh/uv/) (see [Development](#development)) and a
  Prometheus or VictoriaMetrics server reachable from the badge's Wi-Fi.
- For ClaudeBuddy: Claude Desktop for macOS or Windows with **Developer Mode** on (the Hardware
  Buddy bridge only exists there).

## RackBuddy

Stick the badge on your rack and it shows up to six Prometheus queries (the ones behind your
Grafana panels) as tiles with a number and a 15-minute sparkline; amber/red at your thresholds.
The app lives in `apps/rackbuddy`.

A 3D-printable rack-side case for the badge: [RackBuddy: rugged rack side case](https://www.printables.com/model/1943377-rackbuddy-rugged-rack-side-case-for-the-pimoroni-t) on Printables.

1. Wi-Fi comes from the badge's own `secrets.py` (the same one Pimoroni's apps use).
2. Set `PROM_URL`, `HOSTS` and `PANELS` (PromQL, format, thresholds) in
   `apps/rackbuddy/config_local.py`, which overrides `config.py` and stays out of git.
3. `make deploy APP=rackbuddy`, then open **RackBuddy** from the menu.

**UP / DOWN** page through a tile grid, a sparkline list, one detail graph per metric (with
warn/crit lines and min/avg/max) and a badge page (battery, memory, flash, power, uptime, Wi-Fi).
**A / C** switch machine (`HOSTS` in `config.py`; queries use `$SEL` for the matcher). A battery
gauge is always in the header.

It queries Prometheus' HTTP API directly over plain HTTP, read-only, so Prometheus must be
reachable from the badge's network. A refresh takes a moment and the screen pauses while it runs.

## ClaudeBuddy

A cyberpunk HUD in Claude's colours that shows what your Claude Code sessions are doing, over
Bluetooth LE. The app lives in `apps/claude_buddy`.

It is read-only: the badge shows status, it does not approve or deny anything (see
[Limits](#limits)).

### Install

No tools needed:

1. Plug the badge into your computer and **double-tap RESET** on the back. It mounts as a drive
   called `TUFTY`.
2. Copy the `apps/claude_buddy` folder from this repo into the `apps` folder on that drive.
3. Eject the drive and tap RESET. Open **ClaudeBuddy** from the badge menu.

### Pair with Claude Desktop

1. In Claude Desktop: **Help → Troubleshooting → Enable Developer Mode**.
2. **Developer → Open Hardware Buddy… → Connect**, and pick `Claude-Tufty-XXXX` (until it's
   paired, the badge shows `PAIR: Claude-Tufty-XXXX` under its title). Allow Bluetooth access when asked.
3. Start a task in Claude Desktop's **Code** tab. The badge follows along.

After the first pairing, Claude Desktop reconnects in the background on its own.

### What it shows

| Title | When | Screen | Rear LEDs |
|---|---|---|---|
| `STANDBY` | connected, nothing running | recent transcript lines | very dim |
| `EXECUTING` | a session is working | recent transcript lines, newest highlighted | dim |
| `AUTH REQ` | a session waits for your permission | hazard frame, the tool (and command, when Claude Desktop sends it) | strobe |
| `LINK LOST` | no link, or no status for 30 s | grey grid, static, last lines kept | off |

The header shows your first name (sent by Claude Desktop) and a clock synced from your
computer. Slanted blocks show your sessions (lit = running or waiting). The footer shows
output tokens today. Approve or deny prompts in Claude Desktop itself.

### Buttons

| Button | Does |
|---|---|
| B | info screen: Bluetooth name, link, encryption, last status, battery, uptime, memory, build |
| UP / DOWN | scroll back through the last 50 transcript lines; returns to live after 15 s |
| A / C | unused |
| HOME / RESET | badge firmware: back to menu / reset |

A permission prompt always takes over the screen, whatever view is open.

### Limits

- **Code tab only.** Claude Desktop's Hardware Buddy reports Code tab sessions. Chat and Cowork
  aren't reported, so they always look idle. Terminal Claude Code isn't reported either.
- **Commands may be missing.** For some tools (for example MCP terminal tools) Claude Desktop
  sends only the tool name, not the command, so the prompt screen shows the tool alone.
- **The Bluetooth link is not encrypted.** The Badgeware firmware can't do BLE pairing: its
  MicroPython build has pairing compiled out, and MicroPython's BTstack backend can't display a
  passkey or store bonds yet. Anyone in Bluetooth range can read what the badge receives
  (session counts and recent transcript lines) or connect to it; malformed messages are ignored.
  The badge reports itself as unencrypted to Claude Desktop. Because of this, approving prompts
  from the badge is deliberately not implemented.
- The Hardware Buddy bridge is a developer feature of Claude Desktop, not an officially
  supported product feature, and may change.

Protocol: [Hardware Buddy BLE reference](https://github.com/anthropics/claude-desktop-buddy/blob/main/REFERENCE.md)
(Nordic UART Service, newline-delimited JSON). Folder push is refused and turn events are
ignored. Two earlier looks are in the git history: a neon cyberpunk HUD (`ab6d80f`) and an
amber phosphor terminal (`bcebfea`).

## Development

Needs [uv](https://docs.astral.sh/uv/) and the badge on USB. The Makefile runs everything
through `uv run`, which installs the pinned dev tools (`mpremote`) into `.venv` on first use.
The badge apps themselves have no dependencies beyond the Badgeware firmware.

```
make test                     # self-checks for both apps, on your computer
make deploy APP=rackbuddy     # copy an app to the badge (default APP: claude_buddy)
make run APP=rackbuddy        # deploy, start it, stream its output (Ctrl-C to stop)
make repl                     # MicroPython prompt on the badge
```

`make deploy` remounts the badge's `/system` partition writable for the copy (the firmware
mounts it read-only so disk mode can export it); the next reset makes it read-only again.

```
pyproject.toml       uv project: pinned dev tools (mpremote); uv.lock is committed
Makefile             test / deploy / run / repl
apps/rackbuddy/      the RackBuddy badge app
  __init__.py        Wi-Fi polling, buttons and drawing (Badgeware APIs)
  config.py          PROM_URL, HOSTS, PANELS; override in config_local.py (git-ignored)
  prom.py            Prometheus API helpers with no badge dependencies; `make test` runs its self-check
apps/claude_buddy/   the ClaudeBuddy badge app (mirrors /system/apps/claude_buddy on the badge)
  __init__.py        Bluetooth peripheral, buttons and drawing (Badgeware APIs)
  buddy.py           protocol logic with no badge dependencies; `make test` runs its self-check
```

## License

The code is [MIT](LICENSE). The 3D-printable enclosure is published separately on Printables under CC-BY-SA.
