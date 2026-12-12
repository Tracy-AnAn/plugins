#!/usr/bin/env python3
"""trace-capture: a standardized, replayable ftrace session.

Enable the requested events, size the buffer, clear, wait N seconds,
disable the events, dump the trace to disk, and print a per-event summary.
File operations go through a configurable tracefs root so the whole
session is testable and the artifact is replayable.

Stdlib only. Exit 0 on success, 2 on environment errors (tracefs missing,
unknown event), 1 on usage errors.

Usage:
  trace_capture.py --events e1,e2 --seconds N --out trace.txt
                   [--tracefs /sys/kernel/tracing] [--buffer-kb 8192]
                   [--cpu-mask HEX] [--timeout S]
"""

import argparse
import re
import sys
import time
from pathlib import Path

DEFAULT_TRACEFS_CANDIDATES = ("/sys/kernel/tracing", "/sys/kernel/debug/tracing", "/debug/tracing")

# Trace line:  <comm>-<pid>  [<cpu>]  <flags>  <timestamp>: <event>: <payload>
EVENT_LINE_RE = re.compile(r"^\s*\S.*?\s+(\d+\.\d+):\s+([\w.:]+):", re.M)


def find_tracefs(root=None):
    """Explicit root wins; otherwise probe the standard locations."""
    if root:
        if (Path(root) / "trace").exists() or (Path(root) / "events").is_dir():
            return Path(root)
        raise EnvironmentError(f"--tracefs {root} does not look like a tracefs (no events/, no trace)")
    for cand in DEFAULT_TRACEFS_CANDIDATES:
        if (Path(cand) / "events").is_dir():
            return Path(cand)
    raise EnvironmentError(
        "tracefs not found; mount with: mount -t tracefs none /sys/kernel/tracing"
    )


def resolve_events(tracefs, events):
    """Map event names to enable files; collect unknown ones.

    Both forms resolve: dotted ``net.net_dev_xmit`` (subsystem.event) and the
    bare ``net_dev_xmit`` users habitually type — the bare form globs
    ``events/*/name`` and takes the first match.
    """
    known, unknown = {}, []
    for name in events:
        if "." in name:
            enable = tracefs / "events" / name.replace(".", "/") / "enable"
            if enable.parent.is_dir():
                known[name] = enable
                continue
        else:
            matches = sorted((tracefs / "events").glob(f"*/{name}/enable"))
            if matches:
                known[name] = matches[0]
                continue
        unknown.append(name)
    return known, unknown


def write_file(path, content):
    with open(path, "w") as f:
        f.write(content)


def setup_capture(tracefs, buffer_kb=None, cpu_mask=None):
    """Set buffer size and CPU mask; clear the trace buffer."""
    if buffer_kb is not None:
        write_file(tracefs / "buffer_size_kb", str(buffer_kb))
    if cpu_mask is not None:
        write_file(tracefs / "tracing_cpumask", cpu_mask)
    clear_trace(tracefs)


def clear_trace(tracefs):
    write_file(tracefs / "trace", "")


def capture_session(tracefs, events, seconds, out, buffer_kb=None, cpu_mask=None,
                    sleep=time.sleep):
    """Run one standardized session. Returns the summary dict."""
    enable_map, unknown = resolve_events(tracefs, events)
    if unknown:
        raise LookupError("unknown events: %s (see %s/events/ for what exists)"
                          % (", ".join(unknown), tracefs))

    setup_capture(tracefs, buffer_kb, cpu_mask)
    try:
        for enable in enable_map.values():
            write_file(enable, "1")
        write_file(tracefs / "tracing_on", "1")
        started = time.monotonic()
        sleep(seconds)
        write_file(tracefs / "tracing_on", "0")
    finally:
        for enable in enable_map.values():
            write_file(enable, "0")

    raw = (tracefs / "trace").read_text(errors="replace")
    Path(out).write_text(raw)
    summary = summarize(raw)
    summary["events_requested"] = sorted(enable_map)
    summary["seconds_wall"] = round(time.monotonic() - started, 3)
    summary["artifact"] = str(out)
    return summary


def summarize(raw):
    """Count lines and time span per event name from a trace dump."""
    per_event, stamps = {}, []
    for m in EVENT_LINE_RE.finditer(raw):
        ts, name = m.group(1), m.group(2)
        e = per_event.setdefault(name, {"count": 0, "first": ts, "last": ts})
        e["count"] += 1
        e["last"] = ts
        stamps.append(float(ts))
    span = round(max(stamps) - min(stamps), 6) if stamps else 0.0
    return {
        "total_lines": sum(e["count"] for e in per_event.values()),
        "span_seconds": span,
        "per_event": per_event,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="Standardized ftrace session capture.")
    ap.add_argument("--events", required=True,
                    help="comma-separated tracepoint names, e.g. sched_switch,net_dev_xmit")
    ap.add_argument("--seconds", type=float, required=True)
    ap.add_argument("--out", required=True, help="path for the raw trace dump")
    ap.add_argument("--tracefs", default=None, help="tracefs root (default: probe standard paths)")
    ap.add_argument("--buffer-kb", type=int, default=None, help="buffer_size_kb")
    ap.add_argument("--cpu-mask", default=None, help="tracing_cpumask hex mask, e.g. 0f")
    args = ap.parse_args(argv)

    events = [e.strip() for e in args.events.split(",") if e.strip()]
    if not events:
        print("no events requested", file=sys.stderr)
        return 1

    try:
        tracefs = find_tracefs(args.tracefs)
    except EnvironmentError as e:
        print(str(e), file=sys.stderr)
        return 2

    try:
        summary = capture_session(tracefs, events, args.seconds, args.out,
                                  args.buffer_kb, args.cpu_mask)
    except LookupError as e:
        print(str(e), file=sys.stderr)
        return 2
    except (OSError, PermissionError) as e:
        print(f"capture failed: {e} (root on the DUT?)", file=sys.stderr)
        return 2

    import json
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
