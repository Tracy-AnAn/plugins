---
name: dpdk-pmd-best-practices
description: "DPDK PMD best practices: compiled contracts for burst-path discipline, mbuf lifetime, mempool caches, ring sync modes, memory/IOVA, ethdev registration, and cross-version guards. Use when reading or editing DPDK PMD C sources — before writing rx/tx burst code, mbuf handling, or device registration."
paths: ["**/*.c", "**/*.h"]
disable-model-invocation: true
---

# DPDK PMD best practices

DPDK runs a userspace polling model: lcores spin, the data path never sleeps, and hardware visibility is ordered by explicit barriers — a different world from kernel module code (that domain lives in the **kernel-kit** plugin). The tables hold the common case; per the **kernel-source-evidence** principle, any doubt about a specific `rte_*` API is settled at its definition site in the pinned DPDK tree, and vendor register/errata behavior comes from repo datasheet extracts, never recall.

## Hot path (rx/tx burst)

| Rule | Summary |
|------|---------|
| Burst paths never block | `rx_burst`/`tx_burst` run on polling lcores: no syscalls, no blocking locks, no `rte_delay`, no hot-path logging (debug-gated only). Scarcity is signalled by returning fewer packets, never by waiting. |
| Per-queue state is lockless | Per-queue (per-lcore) structures are single-writer/single-reader; anything shared across lcores is atomic or pre-partitioned. A contended per-packet lock is a design bug, not an implementation detail. |
| Completion before free | Tx descriptors are released only after the completion/done bit is verified (CPL ring first). Speculative free loses frames on reset; late free stalls the ring. |
| Doorbell ordering | `rte_io_wmb()` between payload writes and the doorbell write — the NIC must observe descriptors before the kick. IO visibility (`rte_io_*`) is a different barrier class than CPU visibility (`rte_smp_*`). |

## mbuf lifetime

| Rule | Summary |
|------|---------|
| One owner per stage | TX-owned until driver free (or deferred via a fallback/free queue); RX-owned until handed to the application. Double-free or late free corrupts the pool far away from the bug site. |
| Indirect mbufs pin parents | `rte_pktmbuf_attach` shares data with refcounts — the parent stays alive until all attached children are freed. |
| Offload flags travel with prep | Checksum/segmenation offloads set on the mbuf (`ol_flags`) must match what prep/parse actually verified; stale flags send corrupt frames happily. |

## mempool & rings

| Rule | Summary |
|------|---------|
| Cache is single-consumer | Per-lcore mempool caches are not thread-safe; `rte_mempool_get/put` with cache is per-lcore only. Cross-lcore use takes the cache-less path and is slower by design. |
| Ring sync mode is an invariant | `SP/SC` rings break silently if a second producer appears — assert the single-producer invariant; `MP/MC` costs more; `RT/HT` variants trade memory ordering flexibility. Choose and document. |
| Ring APIs match the mode | The `_sp_`/`_sc_`/`_mp_`/`_mc_` function variants must match the ring's declared mode — a mismatch compiles and corrupts. |

## Memory & IOVA

| Rule | Summary |
|------|---------|
| Memory classes | `rte_malloc` (sw lifetime, heap) vs `rte_memzone_reserve` (IOVA-visible, DMA-able, named, never freed casually). Pick by lifetime and visibility, not convenience. |
| virt ≠ IOVA | DMA addresses via `rte_malloc_virt2iova`/`rte_mem_virt2iova`; assuming identity mapping passes on some setups and breaks with vfio/iommu. |
| Hugepages are a PMD prerequisite | DMA memory lives in hugepages reserved at EAL init; a silent 4K fallback breaks IOVA mapping — check `--huge-dir` and vfio config when DMA fails. |

## ethdev registration & versions

| Rule | Summary |
|------|---------|
| Registration triplet | `RTE_PMD_REGISTER_PCI` + `RTE_PMD_REGISTER_PCI_TABLE` + `RTE_PMD_REGISTER_KMOD_DEP` — missing table/kmod-dep entries mean the PMD never probes or modprobe breaks. |
| Probe/remove context | `probe` runs on the device thread: may sleep, must not poll forever; `remove` must tolerate queues still configured — full close ordering matters (`dev_stop` → `dev_close` → `dev_uninit`). |
| Version guards follow the tree's pattern | Check `RTE_VERSION >= RTE_VERSION_NUM(...)` guards at existing call sites before changing an API call; the guard layout is a build contract, not a suggestion (`-Wall -Werror` builds fail on drift). |
| ABI map discipline | Symbol additions/changes go through `version.map` per ABI major; exporting a symbol without a map entry fails the link — check the map when introducing helpers other drivers may use. |
