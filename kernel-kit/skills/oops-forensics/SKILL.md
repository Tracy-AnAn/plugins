---
name: oops-forensics
description: "Kernel crash forensics. Parse and symbolize oops/panic output, decode call traces with faddr2line/addr2line, triage capture channels (serial console, netconsole, dmesg residue, kdump vmcore), and classify NULL deref / use-after-free / sleep-in-atomic / lockdep splat / soft lockup into hypothesis sets. Use for /oops-forensics, when dmesg or a serial log shows a kernel oops, panic, BUG, WARNING, KASAN report or watchdog lockup, when a vmcore needs an autopsy, or when a driver module crashed the box."
---

# Oops forensics

**You own the diagnosis from the crash artifact. The deliverable is a cited forensics report, not a fix.** Route: this is the "right tool" behind poteto-mode's Trace forensics playbook when the artifact is a kernel crash. Hand back to Bug fix or Perf once the cause is known.

## Doctor first

Before parsing anything, inventory the levers. Missing ones become explicit caveats in the report, not silent assumptions:

| Lever | Check | Why it matters |
|---|---|---|
| Symbolized kernel | `vmlinux` with `CONFIG_DEBUG_INFO=y` present | No symbols, no diagnosis — a frame you cannot map to source is not a finding |
| Module with debug info | matching `.ko` (or build dir) for each involved module | `faddr2line` needs it for module frames |
| kdump + crash | `kdumpctl status`, `/var/crash/` non-empty, `crash` installed | Panic-class bugs leave a vmcore; dmesg residue may be lost |
| Capture channel | serial console reachable? netconsole configured? | Panic often kills the network path — netconsole must ride a NIC the crashed driver does not own |
| Tools | `faddr2line`, `addr2line`, `crash`, `dmesg` | Install state is a report caveat |

## Procedure

1. **Triage the capture channel** — most reliable first: serial console log > netconsole buffer > dmesg residue (`dmesg -T`) > vmcore. Panic can destroy dmesg; if the crash is reproducible and the machine survives (WARNING-level), capture fresh with the channel that survives the crash. If only a vmcore exists, jump to step 5.
2. **Save the raw artifact to disk** — never parse from a scrolling terminal. Note the kernel version, machine, and whether the kernel is a debug build (`lockdep`/`KASAN`/`KCSAN` change what a splat means: their presence is itself a finding, their absence means those bug classes are invisible).
3. **Parse and symbolize with the script**: `python3 scripts/oops_parse.py <artifact> --vmlinux <vmlinux> --module <name>=<ko.path> [--execute]`. It classifies the bug type, extracts PC/LR and call trace, decodes taint flags, and emits `faddr2line` commands. Review every symbolized frame yourself — the script resolves; you attribute.
4. **Discriminate the type and pick the hypothesis set**:

| Splat signature | Type | First hypotheses |
|---|---|---|
| `NULL pointer dereference`, small `CR2` (page-zero-ish), fault addr matches a struct offset | Null deref | Unchecked allocation/lookup return before use; teardown race (IRQ vs remove); wrong error-path order |
| `unable to handle kernel paging request`, wild address; `general protection fault` | UAF / wild pointer | Missing spinlock around shared queue; IRQ handler racing `free_irq` teardown; use-after-free of descriptor/skb |
| `sleeping function called from invalid context`, `scheduling while atomic` | Sleep-in-atomic | Allocation with `GFP_KERNEL` in IRQ/softirq/spinlocked context — trace the caller chain to find the atomic region |
| `possible circular locking dependency`, `inconsistent lock state` | Lockdep splat | Lock order inversion between data path and control path (xmit vs ethtool config is the classic) |
| `soft lockup - CPU#N stuck`, `hung task` | Lockup | Unbounded loop/poll with interrupts or preemption off; deadlock livelock; slow device timeout in a busy-wait |
| `KASAN: use-after-free / slab-out-of-bounds` | UAF / overflow (KASAN build) | Trust the KASAN report's free/alloc stacks — they cite both sides of the bug |

5. **Deep dive if a vmcore exists**: `crash vmlinux vmcore`, then `bt <pid>` / `ps` / `mod` / `kmem -s`. Read-only commands; keep the session transcript in the report.
6. **Write the forensics report**: splat signature and type, symbolized faulting frame (file:symbol:line), call path reduced to the driver-owned frames, hypothesis set ranked, and the next verification step (a kprobe on the suspect site, a reproduction, or a premise test). Suspect commit range from `git log` on the touched symbols when history is available.

## Safety

- Everything here is **read-only forensics**: declare `throughput checkpoint: n/a, read-only forensics` in the reply.
- Reproducing the crash or reloading the driver is **not** part of this skill — that is a state-changing operation on possibly-shared hardware; it needs the project's irreversible-action gate (flash/power-cycle/EEPROM/DT = human confirms).
- Never `insmod` anything on the developer's daily machine. Crashes happen on the DUT/VM the project designates.

**Reply:** the artifact and channel used, the splat signature and classified type, the symbolized faulting frame (file:symbol:line), the reduced call path, the ranked hypotheses, artifact paths, and whether a vmcore confirmed it. No fix unless asked.
