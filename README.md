# oneTBB start-up deadlock on QNX 8.0: re-entrancy-safe allocator initialization

Fix, reproducers and QNX port integration for
[qnx-ports/build-files#344](https://github.com/qnx-ports/build-files/issues/344): on QNX 8.0 a program that uses
oneTBB can hang before `main()` when its shared libraries allocate through TBB in constructors and
`libtbbmalloc.so.2` can be found. The reporter hit it with OpenUSD, where every USD tool hung at load. The only
workaround so far is to not ship `libtbbmalloc`, which gives up TBB's scalable allocator for the whole application.

## Problem

The first TBB allocation in a process sets up the allocator once:

```
cache_aligned_allocate()
  -> initialize_cache_aligned_allocate_handler()
    -> std::call_once(initialization_state, initialize_handler_pointers)
      -> dynamic_link("libtbbmalloc.so.2") -> dlopen()
```

On QNX 8.0, a `dlopen()` called while a library constructor is running also runs the constructors of other libraries
that have not been initialized yet (glibc does not do this). If one of those constructors allocates through TBB, it
enters the same `std::call_once` on the same thread while the first call is still in progress. `call_once` waits for
the in-progress call to finish, and that call is waiting for the nested constructor to return, so the thread
deadlocks. The backtrace in the issue ends in `pthread_cond_wait` inside `std::__call_once`, called from
`initialize_cache_aligned_allocate_handler`.

## Root cause

`initialize_handler_pointers()` is not re-entrant, and the code assumes nothing can allocate through TBB on the
initializing thread while `dlopen("libtbbmalloc")` runs. A loader that runs foreign constructors inside `dlopen`
breaks that assumption. The same pattern breaks any loader that runs user code inside `dlopen` (oneTBB issue
[#797](https://github.com/uxlfoundation/oneTBB/issues/797) describes a related hazard on Windows: `LoadLibrary`
called from `DllMain` through the same path).

## Fix

[`src/tbb/allocator.cpp`](src/allocator.cpp) (patch: [`reentrant-init.patch`](reentrant-init.patch), 1 file,
+40/-3 lines):

1. A `thread_local bool initialization_in_progress` is set while the initializing thread runs
   `initialize_handler_pointers()`. Only that thread can see it as `true`.
2. A nested allocation on that thread does not enter `std::call_once`. It is served by the standard allocator
   (`std::malloc` / `std_cache_aligned_allocate`) and records that re-entry happened.
3. If re-entry happened, the outer initialization uses the standard allocator too, even if `libtbbmalloc` was
   loaded. Blocks handed out during the nested call are then freed by the allocator that produced them; there is
   no malloc/scalable mismatch.
4. A free made by a nested constructor before the handlers are set goes to the matching standard deallocator.
5. Other threads still block in `std::call_once` exactly as before, and a process with no re-entry still uses
   `libtbbmalloc`.

Tradeoff: a process that hits the re-entry runs on the standard allocator instead of `libtbbmalloc`. That is the
same result as today's workaround, but automatic, limited to the processes that need it, and without a hang.

## Repository layout

| Path | Content |
| --- | --- |
| `reentrant-init.patch` | Fix against `qnx-ports/oneTBB@qnx-v2022.3.0-rc1` (8249fbb) |
| `reentrant-init-upstream-master.patch` | Same fix against `uxlfoundation/oneTBB` master 3006bfc714 |
| `src/allocator.orig.cpp`, `src/allocator.cpp` | `src/tbb/allocator.cpp` before and after |
| `repro/shim.cpp`, `repro/main.cpp`, `repro/run.sh` | Linux reproducer of the deadlock |
| `repro/two_ctors.cpp` | The #344 scenario (two libraries allocate in constructors, real `libtbbmalloc`), for QNX |
| `repro/normal_path.cpp` | No re-entry: checks that the scalable allocator is still selected |
| `qnx-ports/` | Integration drafts for `qnx-ports/build-files` and `qnx-ports/oneTBB` ([details](qnx-ports/README.md)) |
| `scripts/qemu_validate.sh` | Stock vs. patched run on a QNX 8.0 x86_64 QEMU target (verified on SDP 8.0, results in `logs/`) |

## Reproduce on Linux

glibc does not run pending constructors inside `dlopen`, so `repro/shim.cpp` recreates the QNX situation directly:
it builds a fake `libtbbmalloc.so.2` whose constructor allocates through TBB. That constructor runs inside TBB's
`dlopen`, which is the exact re-entry QNX produces. The shim aborts with `MISMATCH` if it is ever asked to free a
block it did not allocate, and `main.cpp` frees the block allocated during re-entry after initialization finished.

```sh
# from the root of this repository
git clone -b qnx-v2022.3.0-rc1 https://github.com/qnx-ports/oneTBB.git oneTBB-qnx-v2022.3.0-rc1
cmake -S oneTBB-qnx-v2022.3.0-rc1 -B b-stock -G Ninja -DCMAKE_BUILD_TYPE=Release -DTBB_TEST=OFF
cmake --build b-stock
sh repro/run.sh b-stock/gnu_*_release            # prints RESULT: HANG (timeout, deadlock)

git -C oneTBB-qnx-v2022.3.0-rc1 apply ../qnx-ports/oneTBB/0001-Make-allocator-initialization-safe-against-same-thread-re-entry.patch
cmake -S oneTBB-qnx-v2022.3.0-rc1 -B b-fix -G Ninja -DCMAKE_BUILD_TYPE=Release -DTBB_TEST=OFF
cmake --build b-fix
sh repro/run.sh b-fix/gnu_*_release              # prints main: OK, allocator=malloc / RESULT: exit 0
```

`run.sh` uses a 10 s timeout and takes `TBB_INC=<include dir>` when the headers are not in
`oneTBB-qnx-v2022.3.0-rc1/include`.

## Build and run on QNX 8.0

- QNX version: SDP 8.0 (`com.qnx.qnx800` 8.0.0.00141), non-commercial license. Target: QNX 8.0 x86_64 in QEMU
  (`mkqnximage --type=qemu --arch=x86_64`, `qemu-system-x86_64`). Toolchain: `qcc`/`q++` 12.2.0 (`-Vgcc_ntox86_64`).
- Host: Linux x86_64 with `cmake`, `git`, `patch`, `qemu-system-x86` and an ssh key pair (`~/.ssh/qnxvm_ed25519` by default).

```sh
. ~/qnx800/qnxsdp-env.sh
scripts/qemu_validate.sh [workdir]
```

The script clones `qnx-ports/build-files` and `qnx-ports/oneTBB` (`qnx-v2022.3.0-rc1`), applies the build-files change from
`qnx-ports/build-files/`, builds oneTBB twice (stock with `APPLY_PATCHES=FALSE`, patched), cross-compiles the programs in
`repro/`, boots the QNX image with user-mode networking, copies both builds to the target over ssh and runs them with a
20 s hang timeout. `logs/qemu_validate_run2.log` is the output of a full run.

Pull requests: [uxlfoundation/oneTBB#2306](https://github.com/uxlfoundation/oneTBB/pull/2306),
[qnx-ports/oneTBB#1](https://github.com/qnx-ports/oneTBB/pull/1); reproduction and results also posted on
[qnx-ports/build-files#344](https://github.com/qnx-ports/build-files/issues/344#issuecomment-7366225669).

## Test results

Host: Linux x86_64, GCC 14.2.0 (Debian 14.2.0-19), Release builds. Re-run on 2026-12-03; the patched qnx-ports build was also rebuilt from a clean clone with the commands above.

| Build | Linux reproducer (`repro/run.sh`) | Other checks |
| --- | --- | --- |
| qnx-ports/oneTBB `qnx-v2022.3.0-rc1`, stock | HANG (10 s timeout) | |
| qnx-ports/oneTBB `qnx-v2022.3.0-rc1`, patched | exit 0, `allocator=malloc`, no MISMATCH | `normal_path` with real `libtbbmalloc`: `allocator=scalable` |
| uxlfoundation/oneTBB master 3006bfc714, stock | HANG (10 s timeout) | |
| uxlfoundation/oneTBB master 3006bfc714, patched | exit 0, `allocator=malloc` | ctest `test_allocators`, `test_tbb_header`, `test_malloc_compliance`: 3/3 passed |

`repro/two_ctors.cpp` exits 0 on Linux with both stock and patched builds, as expected: glibc runs the two
constructors one after the other, outside TBB's `dlopen`. It is the program that should hang on QNX.

**QNX 8.0 QEMU validation (2026-12-03, verified).** Host: Debian 13, QNX SDP 8.0 (`com.qnx.qnx800` 8.0.0.00141, qcc 12.2.0),
qemu-system-x86_64 10.0 (TCG, no KVM), `mkqnximage --type=qemu --arch=x86_64` (QNX 8.0.0 x86pc). Built with the
`qnx-ports/build-files/ports/oneTBB` recipe on `qnx-ports/oneTBB` @ `qnx-v2022.3.0-rc1`, stock (`APPLY_PATCHES=FALSE`) and
patched, run via `scripts/qemu_validate.sh` (20 s hang timeout). Raw output: `logs/qemu_validate_run2.log`, `logs/qemu_results.txt`.

| Program on QNX 8.0 x86_64 | stock oneTBB | patched oneTBB |
|---|---|---|
| `two_ctors` (the #344 scenario: two libraries allocate via TBB in constructors, real `libtbbmalloc`) | **HANG** (never reaches `main`) | exit 0, `main: reached` |
| `normal_path` (no re-entry) | exit 0, `allocator=scalable` | exit 0, `allocator=scalable` |
| `shim_main` (fake `libtbbmalloc.so.2` whose constructor allocates) | **HANG** | exit 0, `allocator=malloc` |

Not yet done: the oneTBB test suite on the target, aarch64le, and the reporter's original setup (Raspberry Pi 4, OpenUSD).

## Related work (originality check, 2026-12-03)

Searched GitHub issues and pull requests in `uxlfoundation/oneTBB`, `qnx-ports/oneTBB` and `qnx-ports/build-files`
for: reentrant / re-entrant allocator, tbbmalloc dlopen deadlock, call_once deadlock or recursion,
`initialize_handler_pointers`, `dynamic_link` deadlock, constructor deadlock with tbbmalloc, hang in dlopen,
`cache_aligned_allocate` deadlock, and QNX pull requests. Also checked recent build-files pull requests, forks of
`qnx-ports/oneTBB`, and the history of `src/tbb/allocator.cpp` on upstream master.

- [qnx-ports/build-files#344](https://github.com/qnx-ports/build-files/issues/344) (open, no comments): the bug
  report this project fixes. It suggests untested directions (avoid `dlopen` under the `call_once` by linking
  `libtbbmalloc` directly with weak symbols, or fall back to `malloc` on QNX) but contains no patch. The fix here
  takes a different route: it keeps dynamic loading and `libtbbmalloc` for every process that does not re-enter,
  and handles only same-thread re-entry.
- [uxlfoundation/oneTBB#797](https://github.com/uxlfoundation/oneTBB/issues/797) (open): `LoadLibrary` of
  `tbbmalloc.dll` from `DllMain` through the same `initialize_handler_pointers` path on Windows. Related hazard,
  different platform and failure (crash), no fix merged.
- [uxlfoundation/oneTBB#1865](https://github.com/uxlfoundation/oneTBB/pull/1865) "Fix tests on QNX" and
  [#440](https://github.com/uxlfoundation/oneTBB/pull/440) "Add support for QNX Neutrino": QNX support, unrelated
  to allocator initialization.
- Upstream `src/tbb/allocator.cpp` history up to 8976636cbd (2026-09-23) has no change to the initialization path.
  No open or closed pull request in the three repositories, and no fork of `qnx-ports/oneTBB`, contains this fix.

Conclusion: no existing or duplicate fix was found. The reproducer, the patch and the build-files integration in this
repository were written independently for this project.

## License

oneTBB is licensed under Apache-2.0; the patches in this repository are offered under the same license.
