# Concurrency: locks, atomics, RCU

| Rule | Summary |
|------|---------|
| Spinlock vs mutex by context | Code that can run in atomic context (IRQ, softirq, atomic sections) takes `spinlock_t`; code that may sleep takes `mutex`. A data structure touched from both gets a spinlock and short hold times. |
| irqsave by default | If the lock's data can be touched from IRQ context, `spin_lock_irqsave`/`_irqrestore` — plain `spin_lock` in process context deadlocks when the same lock is taken by the handler. Pair save/restore on every path (including gotos). |
| bh variant for softirq-only sharing | Data shared with softirq but not hardirq uses `spin_lock_bh`/`_bh`. Choosing the narrowest disabling variant is a correctness and latency decision, not style. |
| One-word state → atomics | A single counter or flag uses `atomic_t`/bitops (`atomic_inc`, `test_and_set_bit`). The moment two words form one invariant, atomics are wrong — take a lock. |
| RCU read side | `rcu_read_lock` … `rcu_dereference(p)` … unlock, paired on all exits; no sleeping inside. Readers hold no references that outlive the section. |
| RCU publish + retire | Writer: build new object → `rcu_assign_pointer(ptr, new)`; removal → `rcu_assign_pointer(ptr, NULL)` then `call_rcu`/`kfree_rcu`/`synchronize_rcu` before `kfree`. Plain `kfree` of an RCU-published object is a use-after-free on readers. |
| seqcount for fast counters | Frequently-written, rarely-read multi-word state uses `seqcount_t` (retry on odd sequence) rather than a full lock on the read path. |
| Per-CPU first | Truly per-CPU data uses per-CPU variables/area — no lock at all. Reach for shared locks only after per-CPU sharding fails. |
| Lock ordering | Two or more locks have a documented global order (e.g. queue lock → adapter lock); every path takes them in the same order. Lockdep on a debug kernel verifies; on a production kernel the order is enforced by review. |
| DPDK: C11 atomics | Use `__atomic` builtins / `rte_atomic` C11 types with explicit memory orders instead of the legacy `rte_atomic32` ops on new code (21.11 still has legacy APIs — version-guard when touching shared code). |

Verify, don't recall: lock granularity and RCU retirement details differ per subsystem — read the definition site and 2–3 in-tree users before trusting a contract (the **kernel-source-evidence** principle).
