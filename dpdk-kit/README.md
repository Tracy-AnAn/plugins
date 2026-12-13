# dpdk-kit

DPDK PMD development skills — the userspace polling-model counterpart to [kernel-kit](../kernel-kit/README.md). DPDK lcores spin, the data path never sleeps, and hardware visibility is ordered by explicit barriers: a different runtime world with its own silent-failure contracts. This kit compiles them.

## Skills

### dpdk-pmd-best-practices

The write-time contracts, path-gated to `*.c`/`*.h` so they activate when you touch PMD sources: burst-path discipline, mbuf lifetime (ownership, indirect attach, offload flags), mempool cache semantics, ring sync modes, memory classes & IOVA (virt ≠ IOVA), ethdev registration triplet, probe/remove context, ABI map and cross-version guard discipline. The tables hold the common case; per the `kernel-source-evidence` principle (pstack), specific doubts are settled at the definition site in the pinned DPDK tree.

### dpdk-pmd-review-checklist

Arms the reviewer, not the writer. Eight review dimensions — burst-path blocking, mbuf ownership & Tx completion, mempool/cache misuse, ring sync modes, ethdev lifecycle, flow API, probe/hotplug/interrupts, memory/IOVA — with severity hints and a findings rule: every finding cites the DPDK source contract it violates. Use as your own review walkthrough, or paste the dimensions into interrogate/arena/swarm reviewer briefs when reviewing DPDK PMD code.

## Design notes

- Sibling plugin to kernel-kit by **platform**, not language: kernel modules (oops/ftrace/kdump domain) live in kernel-kit; userspace polling-model PMD work lives here. Both kits assume pstack's `kernel-source-evidence` principle as the shared evidence standard.
- Environment-specific facts (DPDK version pins, source-tree paths, driver-family guard conventions) live in the PMD repo's project rules — this plugin stays generic to any DPDK version.
- The team's kernel and DPDK driver repos share hardware: reviewing a full feature may need both kits' checklists injected.

## Out of scope (deliberately)

DPDK application frameworks, VPP/ODP, testpmd automation (planned as a future skill when the verification workflow is exercised) — referenced, not built.
