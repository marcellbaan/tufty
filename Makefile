PORT ?= $(firstword $(wildcard /dev/cu.usbmodem*))
MP = uv run mpremote connect $(PORT)
APP ?= claude_buddy  # make deploy APP=rackbuddy

.PHONY: test deploy run repl port

test:
	uv run python apps/claude_buddy/buddy.py
	uv run python apps/rackbuddy/prom.py

# Firmware mounts /system (FAT) read-only so disk mode can export it; remount it writable
# for the copy, mirroring modules/common/_boot_fat.py. The next reset mounts it read-only again.
REMOUNT = import vfs, rp2; f = rp2.Flash(); n = f.ioctl(4, 0) * f.ioctl(5, 0) - 1024 * 1024; vfs.umount('/system'); vfs.mount(vfs.VfsFat(rp2.Flash(start=0, len=n)), '/system')

port:
	@test -n "$(PORT)" || { echo "Tufty not found on USB: use a data cable and wake the badge"; exit 1; }

deploy: port
	rm -rf apps/$(APP)/__pycache__  # host-side bytecode, never for the badge
	git describe --always --dirty > apps/$(APP)/VERSION
	$(MP) exec "$(REMOUNT)" + fs cp -r apps/$(APP) :/system/apps/

# Deploy and start the app with its output and tracebacks streamed here; Ctrl-C to stop.
run: deploy
	$(MP) exec "launch('/system/apps/$(APP)')"

repl: port
	$(MP) repl
