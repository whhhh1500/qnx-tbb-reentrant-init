# Devpost submission draft

**Track:** Open-Source Contribution & Ports
**Project name:** Unfreezing oneTBB on QNX 8.0
**Tagline:** A re-entrancy-safe allocator start-up for oneTBB, so QNX programs that load TBB from library constructors start instead of hanging before `main()`.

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
- **Port integration:** a change for `qnx-ports/build-files/ports/oneTBB` that applies the patch during the
  normal `make install`, plus the same fix as pull requests to `qnx-ports/oneTBB` and upstream `uxlfoundation/oneTBB`.
- **A regression test** for upstream (`test_allocator_reentrant_init`, Linux): it loads a stand-in `libtbbmalloc`
  whose constructor allocates through TBB. Without the fix it times out; with it, it passes.
- **A QEMU validation script** (`scripts/qemu_validate.sh`) that builds stock and patched TBB with the QNX toolchain
  and runs both on a QNX 8.0 x86_64 QEMU target.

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

## Results

QNX 8.0 on x86_64 under QEMU (QNX SDP 8.0.0.00141, qcc 12.2.0, `mkqnximage`, `qemu-system-x86_64` without KVM), built
with the `qnx-ports/build-files/ports/oneTBB` recipe on `qnx-ports/oneTBB` `qnx-v2022.3.0-rc1`:

| Program | stock oneTBB | patched oneTBB |
|---|---|---|
| `two_ctors`: two libraries allocate through TBB in constructors, real `libtbbmalloc` (the #344 scenario) | **hangs** before `main` | exit 0 |
| `shim_main`: stand-in `libtbbmalloc` with an allocating constructor | **hangs** | exit 0, `allocator=malloc` |
| `normal_path`: no re-entry | exit 0, `allocator=scalable` | exit 0, `allocator=scalable` |

Raw output is in `logs/`. On Linux x86_64 (GCC 14.2) the same reproducer hangs on both the QNX port branch and upstream
master 3006bfc714 and exits 0 when patched; upstream `test_allocators`, `test_tbb_header`, `test_malloc_compliance`
and the new `test_allocator_reentrant_init` pass (Release; Debug for the allocator, dynamic-link and malloc tests).

**Not done:** the oneTBB test suite on the QNX target, aarch64le, and the reporter's original OpenUSD setup on a
Raspberry Pi 4.

## Pull requests and issue

- uxlfoundation/oneTBB#2306: https://github.com/uxlfoundation/oneTBB/pull/2306 (fix and regression test)
- qnx-ports/oneTBB#1: https://github.com/qnx-ports/oneTBB/pull/1 (same fix on `qnx-v2022.3.0-rc1`)
- qnx-ports/build-files#344: https://github.com/qnx-ports/build-files/issues/344#issuecomment-7366225669
  (reproduction and QEMU results)

## Challenges

- The bug lives in the gap between two "correct" pieces: `std::call_once` is fine and the QNX loader may legitimately
  run constructors inside `dlopen`. The fix has to work with both, without changing the loader.
- Falling back to `malloc` only for the nested call is not enough. If the outer call then switches to `libtbbmalloc`,
  blocks from the nested call would later be freed by the wrong allocator. The shim checks for exactly that.
- Getting a QNX SDP 8.0 toolchain and QEMU target running on a headless box without KVM: the stock image has no
  libgomp, libc++ or libgcc_s, so the validation script copies them to the target next to the test programs.

## Accomplishments

- A fix for a real, reported start-up hang that blocks OpenUSD and anything else that touches TBB from a constructor.
- A portable reproducer that turns a QNX-only loader behaviour into a Linux test.
- An integration that fits how the QNX ports are already built.

## What I learned

How the QNX 8.0 dynamic loader orders constructors around `dlopen`, how oneTBB binds `libtbbmalloc` at run time, and
how the qnx-ports build-files recipes wrap CMake projects.

## What's next

- Get the pull requests reviewed and merged, then drop the patch step from build-files.
- Run the oneTBB test suite on QNX 8.0, and repeat the check on aarch64le.
- Follow-up: pick the allocator before calling `dlopen` (for example an `RTLD_NOLOAD` probe), so even processes that
  re-enter can keep `libtbbmalloc`.

## Built with

C++, oneTBB, QNX SDP 8.0 (qcc/q++), QNX build-files (recursive make + CMake), mkqnximage, QEMU, GCC, CMake, CTest.

## Links

- Code: https://github.com/whhhh1500/qnx-tbb-reentrant-init
- Upstream project: https://github.com/uxlfoundation/oneTBB (QNX port: https://github.com/qnx-ports/oneTBB)
- Issue: https://github.com/qnx-ports/build-files/issues/344
- Pull requests: https://github.com/uxlfoundation/oneTBB/pull/2306 and https://github.com/qnx-ports/oneTBB/pull/1
- Demo video: [YouTube URL, under 3 minutes]

## Submission form notes

- Category: Open-Source Contribution & Ports.
- Evidence of QNX use: `scripts/qemu_validate.sh` (qcc build with the QNX ports recipe, boot in QEMU, run on target),
  `logs/qemu_validate_run2.log`, `logs/qemu_results.txt`, `qnx-ports/` (build-files change), and the demo video.
- Project dates: the repository was created on 2026-12-01, inside the submission period; it is not a fork.
