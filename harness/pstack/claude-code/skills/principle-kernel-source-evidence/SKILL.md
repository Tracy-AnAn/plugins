---
name: principle-kernel-source-evidence
description: "Kernel driver work: every doubt about kernel behavior — API semantics, locking, memory barriers, lifecycle, register access — must be settled with direct evidence from kernel source (definition site, in-tree users, source comments), never from model memory. Apply before writing code that touches kernel APIs, before judging driver behavior, and whenever about to trust recall over the tree."
disable-model-invocation: true
---

# Kernel Source Evidence

For kernel driver work, model memory is the least reliable evidence: kernel code is a minority of training data, and vendor IP specifics are a vacuum. Any doubt — does this API sleep? what locks this path? what does it return on error? is this barrier needed? — must be settled from the kernel source tree:

1. Read the definition site (the function/lock/barrier implementation), not the header comment alone.
2. Read 2–3 in-tree users of the same pattern; call sites show the contract.
3. Cite file path + symbol for every claim that drove a decision.

Evidence order: source comment > in-tree usage > official docs > memory. Memory alone never counts. Vendor registers and errata come from the datasheet extracts kept in the repo, never from recall.

Anti-patterns: writing a register offset from recall; assuming sleep/atomic semantics; "I remember this function takes a lock".

Pairs with prove-it-works: source evidence settles what the kernel does; run-time verification settles what your driver did.
