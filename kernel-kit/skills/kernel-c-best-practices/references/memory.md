# Memory: allocation, lifetime, error paths

| Rule | Summary |
|------|---------|
| GFP follows caller context | Task context that may sleep → `GFP_KERNEL`. Atomic context (spinlock, IRQ, softirq, tasklet, RCU read-side, polling loop) → `GFP_ATOMIC`. Never "fix" a might-sleep warning by switching to `GFP_ATOMIC` blindly — ask why the context is atomic. |
| `*realloc`-array variants | `kmalloc_array(n, size)` / `kcalloc(n, size)` — they overflow-check. Never `kmalloc(n * size)` for user-influenced `n`. |
| Zero what you hand out | Use `kzalloc`/`kcalloc` for structs exposed to copy-out or iteration; uninitialized padding leaks and uninitialised fields race. |
| Device lifetime → `devm_*` | Per-device buffers use `devm_kmalloc`/`devm_kzalloc` so teardown is automatic; anything freed on error paths manually must NOT be `devm_` (double-managed). |
| Large, may-fail → `kvzalloc` | Big tables use `kvzalloc`/`kvcalloc` (physically-contiguous not required, retries with vmalloc). Check for NULL — it can fail. |
| `kfree(NULL)` is safe | No `if (p) kfree(p)` guards needed; but a reassigned pointer without freeing the old value is a leak the checker will not catch. |
| Unwind in reverse | Error paths free/acquire-release in reverse order of acquisition; shared goto labels must not double-free. Name labels by the last acquired resource (`err_free_irq`, `err_free_vsi`). |
| Partial success is the bug | Audit every early exit between allocations: irq/vector/vsi/queue allocated before the failing call must be released on that exit. |
| `IS_ERR` vs NULL | Callers that return `ERR_PTR` are checked with `IS_ERR`/`PTR_ERR`; callers that return NULL are checked with `!p`. Mixing them crashes or hides the error. |
| Copy-out padding | Do not `copy_to_user` uninitialized struct fields or padding — zero the struct first (info leak). |
| DMA setup | `dma_map_single` return is checked with `dma_mapping_error`; unmap on every path incl. errors; streaming mappings are owned by the device until unmapped. |

DPDK equivalents: `rte_malloc`/`rte_zmalloc` for sw-lifetime memory, `rte_memzone_reserve` for IOVA-visible memory, `rte_pktmbuf_alloc` (bulk variants) from a pre-populated pool — allocation failure in the data path is handled by returning fewer packets, never by waiting.
