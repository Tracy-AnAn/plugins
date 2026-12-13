---
name: kernel-c-review-checklist
description: "Review dimensions for kernel and DPDK driver C code: atomic-context violations, RCU pairing, memory-barrier placement, error-path correctness, sparse/type annotations, DPDK burst-path specifics. Use for /kernel-c-review-checklist, when reviewing kernel-module or DPDK PMD C code, or as the dimensions injected into interrogate/arena/swarm review briefs for driver code. Every finding must cite kernel or DPDK source evidence."
---

# Kernel-C review checklist

**Arms the reviewer, not the writer.** Two modes: walk each dimension against the diff in your own review, or paste the dimensions into a multi-model review brief (interrogate / arena / swarm) as the review rubric. Dimensions are findings *prompts*, not conclusions — a dimension that fires must be evidenced before it becomes a finding.

**Findings rule** (per the `kernel-source-evidence` principle): every finding cites kernel or DPDK source (file + symbol) that defines the violated contract. "Looks wrong" without a cited contract is a question, not a finding. Reviewers without source access are limited to dimensions they can evidence from the diff itself.

## Dimensions

### 1. Atomic context (kernel)
- sleeping calls inside spinlock, IRQ handler, softirq/tasklet, or RCU read-side critical section: `mutex_*`, `kmalloc(GFP_KERNEL)`, `msleep`/`schedule`, any `*_interruptible`
- allocation context matches the caller: `GFP_ATOMIC` in IRQ/softirq, `GFP_KERNEL` only where sleep is legal
- DPDK equivalent: blocking allocation or syscall inside an lcore polling loop / rx-burst path

### 2. RCU pairing
- `rcu_read_lock`/`rcu_read_unlock` paired on **all** exits (including error and goto paths)
- `rcu_dereference` used only inside a read-side section; publisher used `rcu_assign_pointer`
- every RCU-published pointer freed via `call_rcu`/`kfree_rcu` — plain `kfree` after publish is a UAF

### 3. Barriers & lockless sharing
- `smp_wmb()` (or `READ_ONCE/WRITE_ONCE`) between data write and doorbell/flag write that publishes it
- cross-thread flags read with `READ_ONCE`, never bare volatile
- lockless ring indices: producer/consumer update order matches the documented contract of the ring (kernel `kfifo`/DPDK `rte_ring` semantics — cite the implementation)

### 4. Error paths
- unwinding frees in reverse order of acquisition; shared error labels don't double-free
- partial-success states checked: did early exits leak the irq/vector/vsi allocated before the failure?
- `copy_from_user`-family return checked; `IS_ERR`/`PTR_ERR` vs NULL convention not mixed up

### 5. Annotations & types
- `__user` pointers only touched via `copy_*_user` family
- `__iomem` on MMIO dereferences (no raw pointer arithmetic on unmapped types)
- endian types (`__le16/32`, `__bitwise`) converted on every boundary crossing

### 6. DPDK PMD specifics
- rx/tx burst path: no blocking, no locks contended per-packet; per-queue state lockless or sharded
- mbuf ownership: deferred free / Tx fallback queue handled; nothing leaks on error burst return
- mempool cache semantics respected (single-consumer per cache); `rte_malloc` vs memzone choice fits lifetime

## Severity hints

| Dimension class | Default severity |
|---|---|
| 1 / 3 (atomic violation, barrier miss) | blocker — corruption or hang risk |
| 2 / 4 (RCU break, error-path leak/UAF) | high |
| 5 / 6 (annotation, PMD convention) | fix or justify in the MR |

## Injection into multi-model review

When running interrogate / arena / swarm on driver code: paste dimensions 1–6 and the findings rule into the reviewer brief verbatim, and state which source trees reviewers may consult (repo-local datasheet extracts, kernel/DPDK tree paths). Reviewers without source access review from the diff alone and mark unevidenced items as questions.
