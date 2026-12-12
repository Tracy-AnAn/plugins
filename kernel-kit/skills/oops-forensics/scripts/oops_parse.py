#!/usr/bin/env python3
"""oops-parse: turn raw kernel oops/panic text into structured findings.

Reads a dmesg/serial-captured crash artifact, classifies the bug type,
extracts the faulting frame (PC), call trace, fault address, and taint
flags, then emits a symbolization command list (faddr2line/addr2line).
With --execute, runs the commands and folds their output into the report.

Stdlib only. Exits 0 when an oops was recognized, 1 otherwise.

Usage:
  oops-parse.py <artifact.txt> [--vmlinux PATH] [--module NAME=PATH]...
                [--json PATH] [--execute]
"""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

# ---------------------------------------------------------------------------
# Classification table: (regex on the header/first lines, bug type, family)
# Ordered most-specific first: KASAN/lockdep/lockup signatures must win over
# the generic BUG:/WARNING: catch-alls.
# ---------------------------------------------------------------------------
SIGNATURES = [
    (r"BUG:\s*KASAN:\s*(use-after-free|slab-use-after-free)", "kasan-use-after-free", "memory"),
    (r"BUG:\s*KASAN:\s*(slab-out-of-bounds|buffer-out-of-bounds)", "kasan-out-of-bounds", "memory"),
    (r"BUG:\s*KASAN:\s*(double-free|invalid-free)", "kasan-double-free", "memory"),
    (r"BUG:\s*KASAN:\s*[\w-]+", "kasan-other", "memory"),
    (r"list_del corruption|list_add corruption", "list-corruption", "memory"),
    (r"slab_start|Object .*@.*wrong object", "slab-corruption", "memory"),
    (r"watchdog:\s*BUG:\s*soft lockup", "soft-lockup", "lockup"),
    (r"watchdog:\s*BUG:\s*hard lockup", "hard-lockup", "lockup"),
    (r"INFO:\s*task\s+\S+\s+blocked for more than", "hung-task", "lockup"),
    (r"possible circular locking dependency", "lockdep-circular-dependency", "locking"),
    (r"possible deadlock", "lockdep-deadlock", "locking"),
    (r"inconsistent \{(\w+)\}-\{(\w+)\} ordering", "lockdep-lock-order", "locking"),
    (r"DEBUG_LOCKS_WARN|DEBUG_ATOMIC_SLEEP", "lockdep-sleep-in-atomic", "locking"),
    (r"sleeping function called from invalid context", "sleep-in-atomic", "locking"),
    (r"scheduling while atomic", "sleep-in-atomic", "locking"),
    (r"BUG:\s*unable to handle kernel NULL pointer dereference", "null-deref", "memory"),
    (r"BUG:\s*kernel NULL pointer dereference", "null-deref", "memory"),
    (r"BUG:\s*unable to handle kernel paging request", "paging-request", "memory"),
    (r"general protection fault.*(\d+)\[#", "general-protection-fault", "memory"),
    (r"Oops:\s*(\w+)\s*\[#\d+", "oops-generic", "memory"),
    (r"kernel BUG at", "kernel-bug", "assertion"),
    (r"WARNING: CPU:", "kernel-warning", "assertion"),
    (r"kernel BUG at (?!.*spin)", "kernel-bug", "assertion"),
    (r"WARNING: possible", "lockdep-suspect", "locking"),
    (r"kernel panic - not syncing", "panic", "fatal"),
]

# Frame:  symbol+0xoffset/0xsize [module]   (symbolized)
#         0xffffffffc01234a0                (raw address)
# Lines may carry an optional leading context tag like [<020>].
RAW_ADDR_RE = re.compile(r"^\s*(?:\[[^\]]+\]\s+)?(0x[0-9a-f]{8,})\s*$")

RIP_RE = re.compile(
    r"RIP:\s*[0-9a-f]{4}:([_\w.]+)\+(0x[0-9a-f]+)/(0x[0-9a-f]+)(?:\s+\[([_\w]+)\])?"
)
RIP_RAW_RE = re.compile(r"RIP:\s*[0-9a-f]{4}:(0x[0-9a-f]+)")
CR2_RE = re.compile(r"^CR2:\s*(?:0x)?([0-9a-f]+)", re.M)
FAULT_ADDR_RE = re.compile(r"(?:NULL pointer dereference|paging request), address:\s*(?:0x)?([0-9a-f]+)")
ERROR_CODE_RE = re.compile(r"#PF: error_code:\s*(0x[0-9a-f]+)")
ACCESS_RE = re.compile(r"#PF: (supervisor|user) (read|write|instruction) access in (kernel|user) mode")
COMM_RE = re.compile(r"CPU:\s*(\d+)\s+PID:\s*(\d+)\s+Comm:\s+(\S+)")
TAINT_RE = re.compile(r"Tainted:\s*([A-Z ]+?)\s+\d")
KERNEL_RE = re.compile(r"Linux version\s+(\S+)|\s(\d+\.\d+\.\d+\S*)\s+#\d+")
MODULES_LINE_RE = re.compile(r"^Modules linked in:(.*)$", re.M)
EIP_IN_MODULE_RE = re.compile(r"^(?:\[[^\]]+\]\s+)?([_\w.]+)\+(0x[0-9a-f]+)/(0x[0-9a-f]+)(?:\s+\[([_\w]+)\])?\s*$")

CALL_TRACE_STARTS = ("Call Trace:", "call trace:")
TRACE_END_MARKERS = ("Code:", "RSP:", "CR2:", "---[ end trace", "Modules linked in:")

# dmesg/serial timestamps: "[ 1234.567890] " or "[12345.678] "
TIMESTAMP_RE = re.compile(r"^\[\s*\d+\.\d+\]\s?")


def classify(text):
    """Return (bug_type, family, match) from the strongest matching signature."""
    head = text[:6000]
    for pattern, bug_type, family in SIGNATURES:
        m = re.search(pattern, head)
        if m:
            return bug_type, family, m
    return "unclassified", "unknown", None


def decode_taint(flags):
    """Decode the subset of taint flags relevant to driver debugging."""
    known = {
        "G": "proprietary module loaded",
        "O": "out-of-tree module loaded",
        "E": "unsigned module loaded",
        "B": "system experienced bad page / memory corruption",
        "U": "user requested taint",
        "M": "module was machine-checked",
        "H": "hardware-dependent test",
        "W": "prior kernel warning",
        "C": "staging driver loaded",
        "I": "workaround for broken platform firmware",
        "S": "SUSPEND/resume bug",
        "P": "policy violation (e.g., verified boot)",
    }
    return {f: known[f] for f in flags if f in known}


def parse_frames(lines, start_idx):
    """Collect call-trace frames from start_idx until an end marker."""
    frames, raw_addrs = [], []
    in_task = False
    for line in lines[start_idx:]:
        stripped = line.strip()
        if any(stripped.startswith(t) for t in TRACE_END_MARKERS):
            break
        if stripped.startswith("<TASK>"):
            in_task = True
            continue
        if stripped.startswith("</TASK>"):
            in_task = False
            continue
        if not stripped or stripped in ("Stack:",):
            continue
        m = EIP_IN_MODULE_RE.match(stripped)
        if m:
            frames.append(
                {
                    "symbol": m.group(1),
                    "offset": m.group(2),
                    "size": m.group(3),
                    "module": m.group(4) or None,
                    "context": "interrupt/softirq" if not in_task else "task",
                }
            )
            continue
        m = RAW_ADDR_RE.match(stripped)
        if m:
            raw_addrs.append(m.group(1))
    return frames, raw_addrs


def find_call_trace(lines):
    for i, line in enumerate(lines):
        if line.strip() in CALL_TRACE_STARTS or line.strip().lower() == "call trace:":
            return i
    return None


def build_symbolize_cmds(pc, frames, vmlinux, modules, raw_addrs=()):
    """One faddr2line command per distinct frame, symbols first, raw addrs last."""
    cmds = []
    if not vmlinux and not modules:
        return cmds

    def cmd_for(frame):
        target = frame["symbol"] + "+" + frame["offset"] + "/" + frame["size"]
        if frame.get("module") and frame["module"] in modules:
            return ["faddr2line", modules[frame["module"]], target]
        if vmlinux:
            return ["faddr2line", vmlinux, target]
        return None

    if pc:
        c = cmd_for(pc)
        if c:
            cmds.append({"role": "faulting-frame", "cmd": c})
    seen = set()
    for f in frames:
        key = (f["symbol"], f["offset"], f["module"])
        if key in seen:
            continue
        seen.add(key)
        c = cmd_for(f)
        if c:
            cmds.append({"role": "trace-frame:" + f["symbol"], "cmd": c})
    for addr in list(raw_addrs)[:8]:
        if vmlinux:
            cmds.append(
                {"role": "raw-addr:" + addr, "cmd": ["addr2line", "-e", vmlinux, "-f", "-i", addr]}
            )
    return cmds


def execute_cmds(cmds):
    """Run symbolization commands; return {role: stdout}. Never raises."""
    out = {}
    for c in cmds:
        try:
            r = subprocess.run(c["cmd"], capture_output=True, text=True, timeout=60)
            out[c["role"]] = r.stdout.strip() if r.returncode == 0 else (
                "FAILED rc=%d: %s" % (r.returncode, r.stderr.strip()[:200])
            )
        except FileNotFoundError:
            out[c["role"]] = "tool not found: %s" % c["cmd"][0]
        except subprocess.TimeoutExpired:
            out[c["role"]] = "timeout"
    return out


def parse(text):
    lines = [TIMESTAMP_RE.sub("", l) for l in text.splitlines()]
    flat = "\n".join(lines)
    bug_type, family, sig = classify(flat)

    pc = None
    m = RIP_RE.search(flat)
    if m:
        pc = {
            "symbol": m.group(1),
            "offset": m.group(2),
            "size": m.group(3),
            "module": m.group(4) or None,
        }
    else:
        m = RIP_RAW_RE.search(flat)
        if m:
            pc = {"raw_address": m.group(1)}

    ti = find_call_trace(lines)
    frames, raw_addrs = ([], [])
    if ti is not None:
        frames, raw_addrs = parse_frames(lines, ti + 1)

    comm = COMM_RE.search(flat)
    cpu, pid, proc = (comm.group(1), comm.group(2), comm.group(3)) if comm else (None, None, None)

    taint = None
    m = TAINT_RE.search(flat)
    if m:
        taint = {"flags": m.group(1).strip(), "decoded": decode_taint(m.group(1).strip())}

    kernel = None
    m = KERNEL_RE.search(flat)
    if m:
        kernel = m.group(1) or m.group(2)

    access = ACCESS_RE.search(flat)
    cr2 = CR2_RE.search(flat)
    fault_addr = FAULT_ADDR_RE.search(flat)
    err_code = ERROR_CODE_RE.search(flat)

    def norm_hex(g):
        return g if g.startswith("0x") else "0x" + g

    mods = []
    m = MODULES_LINE_RE.search(flat)
    if m:
        mods = [x for x in m.group(1).split() if x]

    report = {
        "bug_type": bug_type,
        "family": family,
        "kernel": kernel,
        "cpu": cpu,
        "pid": pid,
        "comm": proc,
        "taint": taint,
        "fault": {
            "address": norm_hex(fault_addr.group(1))
            if fault_addr
            else (norm_hex(cr2.group(1)) if cr2 else None),
            "error_code": err_code.group(1) if err_code else None,
            "access": f"{access.group(1)} {access.group(2)} in {access.group(3)} mode"
            if access
            else None,
        },
        "pc": pc,
        "call_trace": frames,
        "unresolved_addresses": raw_addrs,
        "modules_linked": mods,
    }
    report["_raw_addrs_for_cmds"] = raw_addrs
    return report


def main(argv=None):
    ap = argparse.ArgumentParser(description="Parse a kernel oops into a structured report.")
    ap.add_argument("artifact", help="oops text file (dmesg/serial capture)")
    ap.add_argument("--vmlinux", help="symbolized vmlinux path")
    ap.add_argument("--module", action="append", default=[],
                    metavar="NAME=PATH", help="module .ko path, repeatable")
    ap.add_argument("--json", dest="json_out", help="also write report JSON here")
    ap.add_argument("--execute", action="store_true",
                    help="run the generated faddr2line/addr2line commands")
    args = ap.parse_args(argv)

    text = Path(args.artifact).read_text(errors="replace")
    report = parse(text)
    raw_addrs = report.pop("_raw_addrs_for_cmds", [])

    modules = {}
    for spec in args.module:
        if "=" in spec:
            name, path = spec.split("=", 1)
            modules[name] = path

    cmds = build_symbolize_cmds(report.get("pc"), report.get("call_trace", []),
                                args.vmlinux, modules, raw_addrs)
    report["symbolize_commands"] = cmds

    if args.execute:
        report["symbols"] = execute_cmds(cmds)

    blob = json.dumps(report, indent=2)
    if args.json_out:
        Path(args.json_out).write_text(blob)
    print(blob)

    if report["bug_type"] == "unclassified" and not report.get("pc"):
        print("no oops signature found", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
