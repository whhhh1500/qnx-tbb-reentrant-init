# Demo video script (target 2:40, hard limit 3:00)

Recording: terminal at 18-20 pt font, one pane per scene, no music needed. Scene 6 needs the QNX 8.0 QEMU
target; until then, record the other scenes and leave scene 6 as a placeholder.

| Time | Scene | On screen | Narration |
| --- | --- | --- | --- |
| 0:00-0:20 | 1. The problem | Issue #344 on GitHub, scroll to the backtrace (`pthread_cond_wait` in `std::__call_once`) | "On QNX 8.0, any program whose libraries allocate through oneTBB in a constructor can hang before main. Every OpenUSD tool hung at load. The only workaround was deleting libtbbmalloc." |
| 0:20-0:50 | 2. Root cause | Diagram or short code view: `cache_aligned_allocate` -> `call_once` -> `dlopen(libtbbmalloc)` -> other library's constructor -> `cache_aligned_allocate` -> `call_once` (waits on itself) | "TBB's first allocation opens libtbbmalloc inside a call_once. On QNX, that dlopen runs other libraries' pending constructors. If one of them allocates through TBB, the same thread waits for the call_once it is already inside. It never returns." |
| 0:50-1:15 | 3. Reproducer on Linux | `sh repro/run.sh b-stock/gnu_14.2_cxx11_64_release` -> `RESULT: HANG (timeout, deadlock)` | "glibc doesn't do this, so I built a fake libtbbmalloc whose constructor allocates through TBB. Stock oneTBB, from the QNX port branch and from upstream master, hangs." |
| 1:15-1:45 | 4. The fix | `git diff` of `src/tbb/allocator.cpp`, highlight the `thread_local` flag and the fallback | "The fix detects same-thread re-entry with a thread-local flag. The nested call gets the standard allocator, and the process settles on it, so no block is ever freed by the wrong allocator. Other threads still wait normally, and programs without re-entry still use libtbbmalloc." |
| 1:45-2:00 | 5. Fixed on Linux | `sh repro/run.sh b-fix/...` -> `main: OK, allocator=malloc`, `RESULT: exit 0`; ctest 3/3 passed | "Patched: it starts, exits cleanly, no allocator mismatch, and the upstream allocator tests pass." |
| 2:00-2:30 | 6. On QNX 8.0 (QEMU) | `scripts/qemu_validate.sh` output: `uname -a` on target, then `RESULT stock/two_ctors: HANG`, `RESULT patched/two_ctors: exit 0` [pending: record after validation] | "Here is the real thing on a QNX 8.0 QEMU target, built with qcc through the build-files recipe: stock hangs, patched starts." |
| 2:30-2:45 | 7. Shipping it | `qnx-ports/README.md`, the `common.mk` patch step, `make -C build-files/ports/oneTBB install` | "The fix is packaged for the QNX ports: build-files applies the patch automatically, and the same change is ready for qnx-ports/oneTBB and upstream." |
| 2:45-2:55 | 8. Close | Repository URL | "One small patch, and TBB-based software like OpenUSD can start on QNX again. Thanks for watching." |

Do not show numbers on screen that were not produced in the recording or listed in README.md.
