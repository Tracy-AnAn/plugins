# kernel-kit

Linux kernel driver development skills — the domain layer that [pstack](../pstack/README.md) leaves blank (its forensics playbooks speak cpuprofile and heap snapshots; this plugin speaks oops and ftrace).

## Skills

### oops-forensics

Crash forensics for when the box already exploded. Capture-channel triage (serial console > netconsole > dmesg residue > kdump vmcore), oops/panic parsing (`oops_parse.py`: registers, call trace, bug type, involved module → symbolization command list), type discrimination (NULL deref / use-after-free / sleep-in-atomic / lockdep splat / soft lockup → hypothesis sets), and a kdump/crash command playbook (`bt` / `ps` / `mod` / `kmem`). Output is a cited forensics report that hands back to a bug-fix flow — no fix unless asked.

```
python3 skills/oops-forensics/scripts/oops_parse.py oops.txt --vmlinux vmlinux --execute
```

### ktrace

Kernel observability for when nothing exploded yet but you need to see inside. Tool-selection decision tree: ftrace/trace-cmd (zero-dependency default) → bpftrace (dynamic probes) → perf (CPU profiling) → kmemleak/slabinfo (leaks) → lockdep/KASAN/KCSAN (compile-time facilities — debug kernel vs production kernel, don't hunt lockdep splats on a production build). All commands are declared read-only; heavy operations run on a DUT/VM, never the developer's daily machine. `trace-capture.py` standardizes an ftrace session (select events → capture N seconds → drop to disk → summarize) so every capture is replayable and diffable.

```
python3 skills/ktrace/scripts/trace_capture.py --events sched_switch,net_dev_xmit --seconds 5 --out trace.txt
```

Both skills open with a **doctor checklist**: symbolized vmlinux (`CONFIG_DEBUG_INFO=y`), DUT channel reachability, kdump+crash configured, serial/netconsole availability, tool install state. Inventory the levers before touching anything.

### kernel-c-review-checklist

Arms the reviewer, not the writer. Five review dimensions for kernel driver C code — atomic context, RCU pairing, barriers & lockless sharing, error paths, annotations — with severity hints and a findings rule: every finding cites the source contract it violates (pairs with pstack's `principle-kernel-source-evidence`, indexed since pstack 0.15.53). Use it as your own review walkthrough, or paste the dimensions into interrogate/arena/swarm reviewer briefs. (DPDK PMD review dimensions live in the sibling `dpdk-kit` plugin.)

### kernel-c-best-practices

The write-time counterpart: compiled contracts for the kernel C that "violates silently, crash later" — allocation (GFP/context), locking, RCU publish/retire, barriers & doorbells, error-path unwinding, idioms, sparse annotations. Path-gated to `*.c`/`*.h` so it activates when you touch driver sources, split into per-domain references (`references/memory.md`, `concurrency.md`, `context-and-barriers.md`, `idioms-and-annotations.md`). The tables hold the common case; per the `kernel-source-evidence` principle, specific doubts are still settled at the definition site. (DPDK PMD contracts live in the sibling `dpdk-kit` plugin.)

## Design notes

- Companion plugin to pstack: `runtime-forensics` needs a "control skill" for the live surface, `trace-forensics` needs the "right tool" for an existing artifact — on a kernel box, those are `ktrace` and `oops-forensics`. The playbooks' shape-based routing picks them up by description vocabulary (oops, panic, vmcore, ftrace, bpftrace, kmemleak, lockdep).
- Environment-specific facts (DUT topology, netconsole binding constraints, board gating rules) deliberately live in the driver repo's project rules, not here — this plugin stays domain-generic.
- Scripts are stdlib-only Python, unit-tested (`python3 -m unittest`), replayable by design.

## Out of scope (deliberately)

syzkaller fuzz infrastructure, LKP/0-day test farms, distro replacements for lockdep/KASAN — referenced, not built.
