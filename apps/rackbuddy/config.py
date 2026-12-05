# Edit me (or override values in config_local.py, which git ignores), then `make deploy APP=rackbuddy`. Wi-Fi comes from /system/secrets.py on the badge.

PROM_URL = "http://192.168.1.10:8428"  # plain http on your LAN; the badge has no TLS to spare
REFRESH_S = 10
WINDOW_S = 900  # sparkline history
STEP_S = 30

# Machines to choose from, as (name, node_exporter `instance` label); None = every machine.
# A / C on the badge switch between them; the first is shown at start. Queries use `$SEL`
# for the matcher, e.g. node_load1{$SEL} or node_cpu_seconds_total{mode="idle",$SEL}.
HOSTS = [
    ("server", "192.168.1.10:9100"),
    ("nas", "192.168.1.11:9100"),
    ("all", None),
]

# Up to 6 tiles (2 x 3). Each query must return ONE series (wrap in avg()/sum()/max()); the
# big number is its latest sample, the sparkline the last WINDOW_S. warn/crit: tile turns
# amber/red at or above them. min/max: sparkline range (no max = autoscale). Samples assume
# node_exporter:
PANELS = [
    {"label": "CPU", "q": '100 - avg(rate(node_cpu_seconds_total{mode="idle",$SEL}[1m])) * 100',
     "fmt": "%.0f%%", "min": 0, "max": 100, "warn": 70, "crit": 90},
    {"label": "MEM", "q": "100 * (1 - sum(node_memory_MemAvailable_bytes{$SEL}) / sum(node_memory_MemTotal_bytes{$SEL}))",
     "fmt": "%.0f%%", "min": 0, "max": 100, "warn": 80, "crit": 95},
    {"label": "TEMP", "q": "max(node_hwmon_temp_celsius{$SEL})",
     "fmt": "%.0fC", "min": 20, "max": 90, "warn": 65, "crit": 80},
    {"label": "NET IN", "q": 'sum(rate(node_network_receive_bytes_total{device!~"lo|veth.*|docker.*",$SEL}[1m])) * 8 / 1e6',
     "fmt": "%.1f Mb/s", "min": 0},
    {"label": "DISK", "q": '100 - 100 * sum(node_filesystem_avail_bytes{mountpoint="/",$SEL}) / sum(node_filesystem_size_bytes{mountpoint="/",$SEL})',
     "fmt": "%.0f%%", "min": 0, "max": 100, "warn": 80, "crit": 90},
    # no $SEL: scrape targets up across the whole cluster, whatever machine is selected
    {"label": "UP", "q": "count(up == 1)",
     "fmt": "%d TGT", "min": 0},
]

try:
    from config_local import *  # noqa: F401,F403  (your own PROM_URL / HOSTS / PANELS)
except ImportError:
    pass
