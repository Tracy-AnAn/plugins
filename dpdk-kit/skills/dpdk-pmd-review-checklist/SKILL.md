---
name: dpdk-pmd-review-checklist
description: "Review dimensions for DPDK PMD C code: burst-path blocking, mbuf ownership and Tx completion, mempool cache misuse, ring sync modes, ethdev API misuse, flow API, probe/hotplug, memory/IOVA. Use for /dpdk-pmd-review-checklist, when reviewing DPDK PMD C code, or as the dimensions injected into interrogate/arena/swarm review briefs for DPDK driver code. Every finding must cite DPDK source evidence."
---

# DPDK PMD review checklist

**Arms the reviewer, not the writer.** Walk the dimensions against the diff in your own review, or paste them into a multi-model review brief (interrogate / arena / swarm) as the review rubric for DPDK PMD code. (Kernel-module review dimensions live in the **kernel-kit** plugin, `kernel-c-review-checklist`.)

**Findings rule** (per the `kernel-source-evidence` principle): every finding cites DPDK source (file + symbol in the pinned DPDK tree) that defines the violated contract. "Looks wrong" without a cited contract is a question, not a finding. Reviewers without source access are limited to dimensions they can evidence from the diff itself.

## Dimensions

### 1. Burst-path discipline
- blocking calls, syscalls, contended locks, `rte_delay`, or hot-path logging inside `rx_burst`/`tx_burst`
- scarcity handling: returns fewer packets instead of waiting/spinning
- per-queue structures single-writer/single-reader; per-packet contended locks flagged as design bugs

### 2. mbuf ownership & Tx completion
- every mbuf has exactly one owner per stage; free paths can't double-free (shared error labels, reset paths)
- Tx descriptors freed only after completion verification; speculative free flagged
- `rte_pktmbuf_attach` parents outliving children; `ol_flags` consistent with what prep/parse verified

### 3. mempool & cache
- `rte_mempool_get/put` with cache used only per-lcore; cross-lcore misuse flagged
- pool population matches worst-case burst + in-flight mbufs (empty-pool under load)
- `rte_pktmbuf_free_bulk` opportunities vs per-packet frees on the free path

### 4. Ring sync modes
- declared mode (SP/SC, MP/MC, RT/HT) matches actual producer/consumer topology; SP/SC with a possible second producer is a blocker
- API variant (`_sp_`/`_mc_`…) matches the ring's mode

### 5. ethdev API & lifecycle
- callback context respected (slow-path vs data-path callbacks)
- device stop → close → remove ordering complete; queue setup only after configure
- xstats naming/reset semantics consistent; telemetry endpoints don't race with data path

### 6. flow API (rte_flow)
- `rte_flow_validate` before `create`; attribute conflicts (ingress/egress/transfer) checked
- flow destruction on device stop/close paths; memory of actions/attributes owned correctly

### 7. probe / hotplug / interrupts
- probe context: may sleep but must not poll indefinitely; remove tolerates configured queues
- MSI-X/vector release on remove; interrupt callbacks registered/unregistered symmetrically

### 8. Memory & IOVA
- memzone lifetime: never freed casually; IOVA addresses obtained via `rte_malloc_virt2iova`-family, identity-mapping assumptions flagged
- DMA memory actually inside hugepages (4K fallback breaks mapping silently)

## Severity hints

| Dimension class | Default severity |
|---|---|
| 1 / 2 (burst blocking, mbuf corruption) | blocker — data-path hang or pool corruption |
| 3 / 4 / 8 (pool exhaustion, ring mode break, IOVA) | high |
| 5 / 6 / 7 (lifecycle, flow, probe) | fix or justify in the MR |

## Injection into multi-model review

When running interrogate / arena / swarm on DPDK PMD code: paste dimensions 1–8 and the findings rule into the reviewer brief verbatim, and state which DPDK tree reviewers may consult (the pinned source tree, repo datasheet extracts). Reviewers without source access review from the diff alone and mark unevidenced items as questions.
