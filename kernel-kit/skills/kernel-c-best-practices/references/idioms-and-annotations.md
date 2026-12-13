# Idioms & annotations: containers, error pointers, sparse

| Rule | Summary |
|------|---------|
| `container_of` for embedding | Backing objects embed a node/header and recover the parent via `container_of(ptr, type, member)` — never store a back-pointer that can go stale. |
| Safe list iteration | `list_for_each_entry` for read-only walks; `list_for_each_entry_safe` when the loop body deletes (keep `_safe` cursors). Deleting while iterating the unsafe macro corrupts the list. |
| `hlist` for hash tables | Hash-bucket chains use `hlist_head`/`hlist_node` (two-pointer head). Add/remove is O(1); re-dispatch via the node's `pprev`. |
| Error pointers as contract | Functions returning a pointer use `ERR_PTR(-errno)` for failure; callers check `IS_ERR(p)` before `PTR_ERR(p)`. Returning NULL from an ERR_PTR-contract function (or vice versa) without documenting is a caller trap. |
| `min_t`/`max_t` with explicit type | Typed `min_t(u32, a, b)` avoids the classic C comparison-promotion traps; `ARRAY_SIZE(arr)` for stack/static arrays only (wrong on pointers). |
| Section annotations | `__init` (probe-time only, freed after), `__exit` (module unload only), `__devinit`-era equivalents version-guarded. Data used only from `__init` code must itself be `__initdata` — otherwise section-mismatch. |
| `__user` discipline | Pointers to userspace memory are `__user`-annotated and touched only via `copy_from_user`/`copy_to_user`/`get_user`/`put_user`; return values checked; raw dereference is a bug sparse exists to catch. |
| `__iomem` discipline | MMIO pointers from `ioremap`/`pci_ioremap_bar` are `__iomem` and accessed via `readl/writel/ioread32/iowrite32` — never by direct dereference or `memcpy`. |
| Endian annotations | Wire/descriptor fields are `__le16`/`__le32`/`__le64` (`__bitwise`), converted at every crossing with `le32_to_cpu`/`cpu_to_le32`. Assigning a `__le32` to a plain integer compiles — and is wrong on big-endian. |
| `goto` for cleanup | Multi-resource functions unwind via numbered/labelled `goto` (kernel convention); keep labels per resource stage. The DPDK-side equivalent mirrors it without `goto`-shaming. |
| `BUILD_BUG_ON` for layout | Struct-layout assumptions (offsets the hardware ABI depends on) are asserted with `BUILD_BUG_ON`/`RTE_BUILD_BUG_ON`, so a silent layout change fails the build. |

Sparse runs through `make C=1/C=2` (kernel) — annotation bugs it finds are exactly the ones that compile clean on x86 and break elsewhere.
