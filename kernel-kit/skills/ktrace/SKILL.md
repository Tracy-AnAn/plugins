---
name: ktrace
description: "Kernel observability for drivers: pick and run the right instrument — ftrace/trace-cmd, bpftrace, perf, kmemleak, lockdep/KASAN/KCSAN — to see inside a live driver or kernel path. Use for /ktrace, when a driver misbehaves without crashing (stalls, drops, latency spikes, leaks, sporadic counters), when asked to trace, profile, or observe kernel internals, or to decide which debug facility fits a symptom."
---

# Ktrace

**You own the observation. Pick the instrument by the question, capture a replayable artifact, and reduce it to a finding.** Route: this is the "control skill" behind poteto-mode's Runtime forensics playbook on a kernel surface. Hand a cited diagnosis back to Bug fix or Perf once the mechanism is known — do not fix inside this skill.

## Doctor first

Inventory the levers before capturing; missing ones steer the tool choice:

| Lever | Check | Consequence if absent |
|---|---|---|
| Debug facilities in the running kernel | `grep -E 'CONFIG_(FTRACE|FUNCTION_TRACER|KPROBES|BPF_SYSCALL|LOCKDEP|KASAN|KCSAN|KMEMLEAK)=' /proc/config.gz` (or boot config) | lockdep/KASAN bugs are **invisible** on a production kernel — say so instead of "no problem found" |
| Symbolized kernel + modules | vmlinux / `.ko` with `CONFIG_DEBUG_INFO=y` | perf/faddr2line output stays unsymbolized |
| tracefs mounted | `ls /sys/kernel/tracing` | mount it (`mount -t tracefs none /sys/kernel/tracing`) on the DUT |
| DUT channel | SSH/console to the device under test works | capture runs on the DUT, not on your workstation |
| Tools | `trace-cmd`, `bpftrace`, `perf`, `crash` installed | prefer ftrace events over a missing bpftrace |

**Dual-kernel strategy**: probing (ftrace/bpftrace/perf) works on any kernel; checkers (lockdep/KASAN/KCSAN/kmemleak) need a debug build. If the question is a race/leak and the DUT runs a production kernel, the finding is "need a debug-kernel run" — schedule it, don't fake it with probing alone.

## Tool selection decision tree

Ask: **what kind of question is this?**

| Question shape | Instrument | Start with |
|---|---|---|
| "Did this function run / how often / in what order / how long?" | ftrace function/events (`trace-capture.py`) | events for the subsystem (net: `net_dev_*`, `irq*`, `sched_switch`) |
| "What fires at a conditional site / aggregate across CPUs?" | bpftrace one-liner | `bpftrace -e 'kprobe:sym { @[...] = count(); }'` |
| "Where does CPU time go / what limits throughput?" | `perf top` / `perf record -g` | on-CPU first, then off-CPU needs a trace |
| "Is memory leaking / where are the pinned allocations?" | kmemleak (debug kernel) + `/proc/slabinfo` deltas | scan, then diff two samples |
| "Is it a lock-order/race bug?" | lockdep splats (debug kernel), KCSAN for data races | reproduce under the checker; a clean run proves nothing |
| "Does the HW register/DMA path behave?" | ftrace events of the subsystem + your driver's `trace_*()` points | add driver tracepoints if none exist |

Escalation order: **events → kprobes → code points**. Only add driver tracepoints when events can't answer — that is a code change, and it belongs to a bug-fix flow, not forensics.

## Procedure

1. **State the question as a measurable predicate** before touching a tool — "TX queue stalls >100ms on port 0 under 4k pps" beats "look at TX". A number you will capture needs a denominator (per `/explain-the-number`).
2. **Capture with the script** so the artifact is replayable: `python3 scripts/trace_capture.py --events <csv> --seconds <N> --out trace.txt [--buffer-kb 8192] [--cpu mask]`. It sets the events, clears the buffer, waits, dumps, and prints a per-event summary.
3. **Reduce in a subagent, keep the finding in the main thread** (guard-the-context-window): a multi-second capture across CPUs is bulk data; the main thread needs the anomaly windows and their stacks, nothing more.
4. **Read the reduction against the predicate**: does the capture show the stall, the gap, the counter movement? Find the boundary event before and after the anomaly — the mechanism lives between them.
5. **Prove the mechanism cheaply** when possible: narrow the event set or add one kprobe to confirm causality, not just correlation. If only a debug-kernel checker can decide it, say exactly which build and which checker, and stop.
6. **Cite**: artifact paths, event list, the reduced finding with timestamps, the mechanism, and the next verification step.

## Safety

- Every command in this skill is **read-only observation**; declare `throughput checkpoint: n/a, read-only forensics` in the reply.
- Runs on the **DUT or a disposable VM** — never on the developer's daily machine, and never with a module load attached (loading modules is a bug-fix flow action, gated by the project's irreversible-action rule).
- bpftrace programs must be finite and side-effect-free (counting/timestamping only). No probes that write to kernel memory.
- Long captures on a busy DUT can perturb timing (buffer pressure, tracefs I/O). Note capture overhead in the report when the question is latency-shaped.

**Reply:** the question predicate, the instrument chosen and why (decision-tree branch), artifact paths, the reduced finding with timestamps, how the mechanism was confirmed, and the next step. No fix unless asked.
