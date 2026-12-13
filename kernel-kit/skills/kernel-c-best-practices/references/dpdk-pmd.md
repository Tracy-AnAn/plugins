# DPDK PMD specifics: bursts, mbufs, mempools, rings

| Rule | Summary |
|------|---------|
| Burst paths never block | `rx_burst`/`tx_burst` run on polling lcores: no syscalls, no blocking locks, no `rte_delay`, no logging on the hot path (debug-gated only). Scarcity is signalled by returning fewer packets, not by waiting. |
| Per-queue state is lockless | Per-queue (per-lcore) data structures are single-writer/single-reader; anything shared across lcores is atomic or pre-partitioned. Contended per-packet locks are a design bug. |
| mbuf ownership discipline | An mbuf is owned by exactly one stage: TX-owned until the driver frees it (or defers via a fallback/free queue); RX-owned until handed to the application. Double-free or late free of a pooled mbuf corrupts the pool. |
| Tx completion is not optional | Hardware descriptors freed only after the completion/done bit is verified (CPL ring first-class in this driver family); speculative free loses frames on reset. |
| Indirect/attached mbufs | `rte_pktmbuf_attach` shares data with refcounts — the parent stays pinned until all children are freed; never `rte_pktmbuf_free` the parent while a child exists. |
| mempool cache is single-consumer | Per-lcore mempool caches are not thread-safe; `rte_mempool_get/put` with cache is per-lcore only. Cross-lcore get/put uses the cache-less path and is slower by design. |
| `rte_ring` sync modes | Choose producer/consumer sync mode (`MP/MC`, `SP/SC`, `RT/HT` variants) deliberately; SP/SC rings break silently if a second producer is added later — assert the invariant. |
| Memory classes | `rte_malloc` (sw lifetime, heap) vs `rte_memzone_reserve` (IOVA-visible, device-DMA-able, named, never freed casually). DMA addresses via `rte_malloc_virt2iova`/`rte_mem_virt2iova` — never assume virt == IOVA. |
| Hugepage model | PMD DMA memory must live in hugepages reserved at EAL init; falling back to 4K pages silently breaks IOVA mapping on some setups — check `--huge-dir`/vfio config when DMA fails. |
| Version guards | 21.11 vs 24.11: `RTE_LOG` API changed (macro-guarded in `aim_logs.h`), ethdev driver registration moved to `ethdev_driver.h`, `bus_pci_driver.h` split — follow the existing `RTE_VERSION >= RTE_VERSION_NUM(22,11,0,0)` guard pattern in this driver. |
| Registration boilerplate | `RTE_PMD_REGISTER_PCI(net_aim, ...)` + `RTE_PMD_REGISTER_PCI_TABLE` + `RTE_PMD_REGISTER_KMOD_DEP` — a PMD missing the table/kmod-dep entries probes never or breaks modprobe. |

This driver's own contracts (CPL/event rings, VSI allocation, mailbox/VF protocol) live in the repo docs and `aim_hw.h` — they outrank anything generic here.
