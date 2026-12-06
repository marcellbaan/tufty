# Prometheus HTTP API helpers, free of badge APIs so they run on the Mac too (`make test`).
# The response comes from your LAN, not a trusted peer, but a proxy error page or a query
# that returns nothing must not crash the app: every parser returns None on odd input.

_SAFE = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_.~"


def quote(s):
    """Percent-encode for a URL query (MicroPython has no urllib.parse)."""
    return "".join(c if c in _SAFE else "".join("%%%02X" % b for b in c.encode()) for c in s)


def selector(instance):
    """Label matcher for the `$SEL` placeholder in a query: one machine, or None for all."""
    return 'instance=~".+"' if instance is None else 'instance="%s"' % instance.replace("\\", "\\\\").replace('"', '\\"')


def range_path(query, start, end, step):
    return "/api/v1/query_range?query=%s&start=%d&end=%d&step=%d" % (quote(query), start, end, step)


def values(resp):
    """Floats of the one series in a query_range response, or None. NaN/inf are dropped.

    More than one series means the query is missing an avg()/sum(): None beats showing a random one.
    """
    try:
        if resp["status"] != "success" or len(resp["data"]["result"]) != 1:
            return None
        out = []
        for _, v in resp["data"]["result"][0]["values"]:
            f = float(v)
            if f == f and abs(f) != float("inf"):
                out.append(f)
        return out or None
    except (KeyError, IndexError, TypeError, ValueError):
        return None


def server_time(resp):
    """Prometheus' own clock from `/api/v1/query?query=time()`, so the badge needs no NTP."""
    try:
        r = resp["data"]["result"]
        if r and isinstance(r[0], dict):  # VictoriaMetrics answers time() as a vector, Prometheus as a scalar
            r = r[0]["value"]
        return int(float(r[1]))
    except (KeyError, IndexError, TypeError, ValueError):
        return None


def level(v, panel):
    """'ok', 'warn' or 'crit': high is bad. Panels without thresholds are always 'ok'."""
    if v >= panel.get("crit", float("inf")):
        return "crit"
    return "warn" if v >= panel.get("warn", float("inf")) else "ok"


def scale(vals, lo, hi):
    """(lo, hi) to draw vals in: hi=None autoscales to the data, never zero-height."""
    hi = max(vals) if hi is None else hi
    return lo, max(hi, lo + 1e-9)


def y_of(v, h, lo, hi):
    """Pixel row for v in a graph h tall, y=0 on top, clamped into the graph."""
    return h - int(h * min(max((v - lo) / (hi - lo), 0), 1))


def points(vals, w, h, lo, hi):
    """Sparkline (x, y) pairs fitted into w x h, y=0 on top."""
    lo, hi = scale(vals, lo, hi)
    n = max(len(vals) - 1, 1)
    return [(i * w // n, y_of(v, h, lo, hi)) for i, v in enumerate(vals)]


if __name__ == "__main__":
    assert quote('100 - avg(rate(x{m="idle"}[1m]))') == "100%20-%20avg%28rate%28x%7Bm%3D%22idle%22%7D%5B1m%5D%29%29"
    assert quote("é") == "%C3%A9"
    assert selector(None) == 'instance=~".+"' and selector("10.0.0.1:9100") == 'instance="10.0.0.1:9100"'
    assert selector('a"b') == 'instance="a\\"b"'
    assert range_path("up", 10, 20, 5) == "/api/v1/query_range?query=up&start=10&end=20&step=5"

    ok = {"status": "success", "data": {"result": [{"values": [[1, "1.5"], [2, "NaN"], [3, "+Inf"], [4, "2"]]}]}}
    assert values(ok) == [1.5, 2.0]
    two = {"status": "success", "data": {"result": [ok["data"]["result"][0], ok["data"]["result"][0]]}}
    assert values(two) is None  # several series: ambiguous, show no data
    for bad in (None, 5, {}, {"status": "error"}, {"status": "success", "data": {"result": []}},
                {"status": "success", "data": {"result": [{"values": []}]}},
                {"status": "success", "data": {"result": [{"values": [[1, "x"]]}]}}):
        assert values(bad) is None, bad

    assert server_time({"data": {"result": [1435781451.78, "1435781451.78"]}}) == 1435781451
    assert server_time({"data": {"result": [{"metric": {}, "value": [1796500019, "1796499989.4"]}]}}) == 1796499989
    assert server_time({"data": {"result": []}}) is None and server_time("x") is None

    p = {"warn": 70, "crit": 90}
    assert [level(v, p) for v in (10, 70, 95)] == ["ok", "warn", "crit"] and level(1e9, {}) == "ok"

    assert points([0, 50, 100], 100, 20, 0, 100) == [(0, 20), (50, 10), (100, 0)]
    assert points([5, 5], 10, 10, 0, None) == [(0, 0), (10, 0)]  # autoscale to own max
    assert points([7], 10, 10, 0, 10) == [(0, 3)]  # single sample
    assert points([-5, 500], 10, 10, 0, 100) == [(0, 10), (10, 0)]  # clamped
    assert scale([3, 9], 0, None) == (0, 9) and scale([5], 5, None)[1] > 5
    assert y_of(70, 100, 0, 100) == 30
    print("ok")
