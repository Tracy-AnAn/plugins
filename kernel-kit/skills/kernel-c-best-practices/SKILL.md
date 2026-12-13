---
name: kernel-c-best-practices
description: "Kernel driver C best practices: compiled contracts for allocation (GFP/context), locking, RCU, memory barriers, error paths, idioms, and sparse annotations. Use when reading or editing kernel-module C sources — before writing code that allocates, locks, publishes pointers, or touches hardware."
paths: ["**/*.c", "**/*.h"]
disable-model-invocation: true
---

# Kernel-C best practices

Compiled contracts for the C contracts that "violate silently, crash later". The tables hold the common case; they do not replace evidence — per the **kernel-source-evidence** principle, any doubt about a specific API is settled at its definition site (file + symbol), and vendor registers come from repo datasheet extracts, never recall.

Pick the domain you are touching and read that reference in full before writing:

| You are about to… | Read |
|---|---|
| allocate, free, manage device lifetime | [references/memory.md](./references/memory.md) |
| add a lock, counter, or shared flag | [references/concurrency.md](./references/concurrency.md) |
| defer work, or write cross-thread reads/writes and doorbells | [references/context-and-barriers.md](./references/context-and-barriers.md) |
| use container_of, list_head, error pointers, section or sparse annotations | [references/idioms-and-annotations.md](./references/idioms-and-annotations.md) |

## The five that bite most often

1. **Allocation flag follows caller context**: sleeping allocation in atomic context is a latent deadlock, not a warning — `GFP_KERNEL` only where sleep is legal.
2. **Publishing is ordered**: data write, then barrier/`WRITE_ONCE`, then doorbell or `rcu_assign_pointer` — unordered publication is visible on some CPUs and not others.
3. **RCU-published pointers die by grace period**: plain `kfree` after `rcu_assign_pointer` is a use-after-free on readers.
4. **Error paths unwind in reverse and free once**: shared goto labels hide double-frees; partial-success states leak irqs/vsIs/queues allocated before the failure.
5. **Cross-thread flags are `READ_ONCE`/`WRITE_ONCE`**: bare volatile or unsynchronized reads work in test and tear in production.

Reviewing rather than writing? Use the `kernel-c-review-checklist` skill — same contracts, phrased as findings dimensions with severity hints.

DPDK PMD contracts (burst paths, mbuf ownership, mempool caches, rings, IOVA) live in the **dpdk-kit** plugin (`dpdk-pmd-best-practices`) — userspace polling model is a different domain with its own kit.
