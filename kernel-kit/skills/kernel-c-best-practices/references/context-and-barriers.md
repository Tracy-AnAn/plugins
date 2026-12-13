# Context & barriers: deferred work, ordering, doorbells

| Rule | Summary |
|------|---------|
| Atomic context checklist | Inside spinlock / IRQ / softirq / tasklet / RCU read-side: no sleep (no `mutex`, `msleep`, `schedule`), no `GFP_KERNEL`, no blocking I/O, no long busy-loops. If you need any of those, defer. |
| Defer with the right primitive | Sleepable deferred work → `workqueue` (`INIT_WORK`/`queue_work`). Interrupt-acknowledging fast path → tasklet (atomic). New code prefers workqueues; threaded IRQs (`request_threaded_irq`) move sleepable handling out of the handler entirely. |
| Handlers stay minimal | An IRQ handler acknowledges and defers; it does not process packets. Long processing in hardirq context raises latency for everything on that line. |
| `WRITE_ONCE`/`READ_ONCE` for unlocked flags | Any variable written on one thread and read on another without a lock is accessed via `WRITE_ONCE`/`READ_ONCE` — this prevents torn access and compiler-introduced re-reads. |
| `volatile` is never the answer | `volatile` in kernel/DPDK code is a bug except for true MMIO accessors; ordering comes from barriers and atomics, not volatile. |
| Publish: data → barrier → pointer | Shared data must be fully written before the pointer/flag that publishes it: `WRITE_ONCE(x->field, v); smp_wmb(); WRITE_ONCE(ready, 1);` Consumer mirrors with `smp_rmb()`. |
| Doorbell ordering | `wmb()` between payload writes and the MMIO doorbell write, so the device observes payloads before the kick. MMIO accesses themselves are ordered by the accessor macros (`writel`/`rte_write32`), not by the C compiler's view. |
| `mmiowb()` before unlock | Spinlocks held across MMIO writes on weakly-ordered arches need `mmiowb()` before unlock, or another CPU's writes may slip past yours. Prefer helpers that embed it. |
| Barriers are single-CPU-ordered | `smp_*` barriers order CPU visibility, not device visibility; `wmb()/rmb()/mb()` and MMIO accessors order device interaction. Mixing them up passes x86 tests and fails on arm64. |
| DPDK: `rte_smp_*` / C11 | DPDK portable barriers: `rte_smp_wmb`/`rte_smp_rmb` (C11 `__atomic` with explicit memory order on new code); IOVA/device visibility via `rte_io_wmb`/`rte_io_rmb` before doorbell writes in PMDs. |

Anything surprising here is settled at the definition site of the API in question (file + symbol, per the **kernel-source-evidence** principle) — barrier contracts differ between kernel versions and DPDK versions.
