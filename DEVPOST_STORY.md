# Devpost submission draft

**Track:** Open-Source Contribution & Ports
**Project name:** Unfreezing oneTBB on QNX 8.0
**Tagline:** A re-entrancy-safe allocator start-up for oneTBB, so QNX programs that load TBB from library constructors start instead of hanging before `main()`.

> Draft. Placeholders in [brackets] are filled in after QEMU validation. Do not publish numbers that were not measured.

## Inspiration

oneTBB is the threading layer under a lot of C++ that people want on QNX: OpenUSD and OpenCV, for example.
In November 2026 a user reported in [qnx-ports/build-files#344](https://github.com/qnx-ports/build-files/issues/344)
that on QNX 8.0 every OpenUSD tool hung at load. The cause was in oneTBB, not in USD. The only workaround was to
delete `libtbbmalloc` from the target, which gives up TBB's scalable allocator for the whole application. The issue
had a clear backtrace and a reproducer but no fix, so I picked it up.

## What it does

The project fixes the deadlock in oneTBB itself and packages the fix for the QNX ports:

- **The fix:** a small change to `src/tbb/allocator.cpp` (+40/-3 lines). It detects when the thread that is
  initializing TBB's allocator re-enters that initialization from a library constructor. The nested request is served
  by the standard allocator instead of waiting forever on its own `std::call_once`.
- **Safety:** if re-entry happened, the whole process settles on the standard allocator, so every block is freed by
  the allocator that produced it. Other threads still wait for initialization as before. Processes without
  re-entry still use `libtbbmalloc`.
- **A reproducer that runs anywhere:** a fake `libtbbmalloc.so.2` whose constructor allocates through TBB recreates
  the QNX loader behaviour on plain Linux, so the bug and the fix can be tested in CI without QNX hardware.
- **Port integration:** a ready change for `qnx-ports/build-files/ports/oneTBB` that applies the patch during the
  normal `make install`, plus the same change as a commit for `qnx-ports/oneTBB` and a rebase on upstream
  `uxlfoundation/oneTBB` master.
- **A QEMU validation script** that builds stock and patched TBB with the QNX toolchain and runs both on a QNX 8.0
  x86_64 QEMU target.

## How I built it

1. Read the backtrace in #344: `pthread_cond_wait` inside `std::__call_once`, called from
   `initialize_cache_aligned_allocate_handler`. TBB's first allocation calls `dlopen("libtbbmalloc.so.2")` inside a
   `call_once`. On QNX that `dlopen` runs other libraries' pending constructors; one of them allocates through TBB on
   the same thread and waits for the `call_once` it is already inside.
2. Reproduced it without QNX. glibc does not run foreign constructors inside `dlopen`, so I made the constructor live
   in the library being opened: a fake `libtbbmalloc.so.2` that allocates through TBB in its constructor. Stock
   oneTBB from the QNX port branch hangs; the shim also aborts on any allocator mismatch, so a "fix" that only hides
   the hang would fail too.
3. Wrote the fix with a `thread_local` re-entry flag, so only the initializing thread changes behaviour.
4. Checked upstream: stock `uxlfoundation/oneTBB` master hangs in the same reproducer, so the bug is not specific to
   the QNX branch. The patch applies to master, and the allocator-related upstream tests pass.
5. Studied how build-files ports carry source patches (glib, cairo) and wrote the oneTBB recipe change in the same
   style, with an idempotent patch step and an opt-out switch.

## Results so far

Measured on Linux x86_64, GCC 14.2, Release builds:

- QNX port branch `qnx-v2022.3.0-rc1`: stock **hangs** (10 s timeout); patched **exits 0**, no allocator mismatch.
- Without re-entry, patched TBB still selects the **scalable** allocator (`libtbbmalloc`).
- Upstream master 3006bfc714: stock **hangs**; patched **exits 0**; upstream ctest `test_allocators`,
  `test_tbb_header`, `test_malloc_compliance`: **3/3 passed**.
- QNX 8.0 QEMU x86_64 (SDP 8.0, mkqnximage): stock `two_ctors` and `shim_main` **hang**; patched both **exit 0** (`allocator=malloc` for the shim); `normal_path` keeps `allocator=scalable` in both. [pending: oneTBB tests on target].

## Challenges

- The bug lives in the gap between two "correct" pieces: `std::call_once` is fine and the QNX loader may legitimately
  run constructors inside `dlopen`. The fix has to work with both, without changing the loader.
- Falling back to `malloc` only for the nested call is not enough. If the outer call then switches to `libtbbmalloc`,
  blocks from the nested call would later be freed by the wrong allocator. The shim checks for exactly that.
- Getting a QNX SDP 8.0 toolchain and QEMU target set up for validation.

## Accomplishments

- A fix for a real, reported start-up hang that blocks OpenUSD and anything else that touches TBB from a constructor.
- A portable reproducer that turns a QNX-only loader behaviour into a Linux test.
- An integration that fits how the QNX ports are already built.

## What I learned

How the QNX 8.0 dynamic loader orders constructors around `dlopen`, how oneTBB binds `libtbbmalloc` at run time, and
how the qnx-ports build-files recipes wrap CMake projects.

## What's next

- Finish validation on QNX 8.0 QEMU (x86_64), then aarch64le.
- Open the pull requests to `qnx-ports/build-files` (or `qnx-ports/oneTBB`) and upstream `uxlfoundation/oneTBB`, with
  the shim reproducer as a regression test.
- Follow-up: pick the allocator before calling `dlopen` (for example an `RTLD_NOLOAD` probe), so even processes that
  re-enter can keep `libtbbmalloc`.

## Built with

C++, oneTBB, QNX SDP 8.0 (qcc/q++), QNX build-files (recursive make + CMake), QEMU, GCC, CMake, Ninja, CTest.

## Links

- Code: [public repository URL, created for the submission]
- Issue: https://github.com/qnx-ports/build-files/issues/344
- Demo video: [YouTube URL, under 3 minutes]
