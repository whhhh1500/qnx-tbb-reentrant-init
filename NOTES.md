# QNX Global Hackathon (p58): fix the oneTBB start-up deadlock on QNX 8.0 (qnx-ports/build-files#344)

## Problem (real need)
https://github.com/qnx-ports/build-files/issues/344 (2026-11-15). On QNX 8.0 a program hangs before main() when its shared libraries allocate through TBB in constructors and libtbbmalloc.so.2 can be found; every OpenUSD tool hangs at load. TBB's first allocation runs initialize_handler_pointers() inside std::call_once, and that calls dlopen("libtbbmalloc.so.2"). The QNX loader runs other libraries' pending constructors inside that dlopen. When one of those constructors allocates through TBB, the same thread re-enters the in-progress call_once and blocks forever. The only workaround today is to not ship libtbbmalloc.

## 2026-12-02 07:2x–07:5x UTC+8: Linux reproducer + fix, verified
- repro/: shim.cpp builds a fake libtbbmalloc.so.2 whose constructor allocates through TBB. That is exactly the QNX failure mode (a constructor running inside TBB's dlopen), and it reproduces on glibc without QNX. The shim aborts if it is ever asked to free a block it did not allocate. main.cpp also frees the block allocated during re-entry after init has finished. Run with `./run.sh <tbb lib dir>` (10 s timeout).
- Stock qnx-ports/oneTBB qnx-v2022.3.0-rc1 (built on Linux): **RESULT: HANG (timeout, deadlock)**, so the bug reproduces.
- reentrant-init.patch (src/tbb/allocator.cpp, ~94 lines of diff):
  - A thread_local initialization_in_progress flag detects same-thread re-entry.
  - The nested request is served by the standard allocator (std_cache_aligned_allocate / malloc). Nested frees made before the handlers are set go to the standard deallocator.
  - If re-entry happened, the outer init settles on the standard allocator even when dynamic_link succeeded, so every block is freed by the allocator that produced it (no mismatch).
  - Other threads still wait in call_once as before.
- Patched build: the shim constructor returns, main OK, allocator=malloc, exit 0, no MISMATCH abort. Without re-entry (normal real tbbmalloc) the scalable allocator is still used and the run is OK.
- Tradeoff: processes that hit the re-entry lose tbbmalloc instead of deadlocking (correct but slower). A follow-up could make the allocator choice before dlopen (e.g. RTLD_NOLOAD probe / weak symbols).

## Next
1. Get the QNX SDP 8.0 toolchain (myQNX account needs an interactive session) and verify on QNX 8.0 QEMU (x86_64) with the reporter's reproducer.
2. Make a new public repo (contest rule: created during the submission period, not a fork) containing the patch, the QNX build-files recipe and the reproducer. Open a PR to qnx-ports/oneTBB and reference it on #344. Consider also opening one upstream to uxlfoundation/oneTBB, since glibc can hit this too via the shim scenario.
3. Demo video under 3 minutes: hang vs fixed, on QNX QEMU.

## 2026-12-02 08:3x UTC+8: upstream uxlfoundation/oneTBB master (3006bfc714, 2026-12-01) also affected
- Stock upstream master built on Linux (gnu 14.2, Release): repro/run.sh => **RESULT: HANG (timeout, deadlock)**. The bug is not QNX-port-specific; upstream PR is justified.
- reentrant-init.patch applies cleanly to master (6 hunks, offset 1 line). Rebased diff: reentrant-init-upstream-master.patch.
- Patched master: repro => shim constructor returns, main OK, allocator=malloc, exit 0.
- Upstream ctest on patched master: test_allocators, test_tbb_header, test_malloc_compliance => 3/3 passed.
- repro/run.sh now takes TBB_INC env to point at another include dir.

## 2026-12-02 23:3x UTC+8: QNX Software Center 2.0.4 installed
- Installer: /home/box/qnx-setup-2.0.4-202501021438-linux.run (104701288 bytes). Makeself payload MD5 check OK (embedded 7b608ea1242f75cbd034b4af76c9f72a). Official listing size 99.85 MB.
- Must run with `--nox11` (box has DISPLAY but no xterm; otherwise Makeself does `exec $XTERM -title ...` and fails with "exec: -title: not found").
- Command: `bash /home/box/qnx-setup-2.0.4-202501021438-linux.run --nox11 --noprogress -- force-override disable-auto-start agree-to-license-terms /home/box/qnxinstall`
- Installed to /home/box/qnxinstall/qnxsoftwarecenter ; CLI: /home/box/qnxinstall/qnxsoftwarecenter/qnxsoftwarecenter_clt ; user config /home/box/.qnx
- License (serial recorded in the private ledger) already accepted and deployed in myQNX last hour; local `~/.qnx/license` is still empty until CLI sync.
- Next: `qnxsoftwarecenter_clt -syncLicenseKeys -activateAll -myqnx.user=... -myqnx.password=...` then `-mirror` and `-cleanInstall -destination /home/box/qnx800 -installBaseline com.qnx.qnx800`. Password is only in vault id 7279423; not in the Dec 1 密钥台账.7z and not in ~/.secrets. Copy to ~/.secrets/myqnx.env and pack the 7z when vault is readable, then install SDP.

## 2026-12-03 10:3x UTC+8: integration drafts and submission docs (no SDP yet)
- Read qnx-ports/build-files ports/oneTBB (main 44f0371): CMake wrapper, no source patches; CI builds qnx-ports/oneTBB@qnx-v2022.3.0-rc1 (8249fbb). glib/cairo ports apply patches from common.mk with `patch -N`.
- qnx-ports/: build-files format-patch (patches/0001 + common.mk `oneTBB_patch` step + README section; `git apply --check` OK on 44f0371), same fix as a qnx-ports/oneTBB commit. Patch step tested with stub QNX makefiles: apply / already-applied / APPLY_PATCHES=FALSE / conflict -> error.
- src/allocator.cpp in the repo was identical to allocator.orig.cpp (patched copy only lived in the ignored oneTBB tree); now holds the patched file.
- Re-ran today: qnx stock HANG, qnx patched exit 0 allocator=malloc, normal_path patched allocator=scalable, master stock HANG, master patched exit 0, ctest 3/3 passed. repro/two_ctors.cpp exits 0 on Linux with both builds (expected, glibc).
- README.md, DEVPOST_STORY.md, VIDEO_SCRIPT.md, scripts/qemu_validate.sh (unverified) added.
- Originality search (oneTBB / qnx-ports issues+PRs, forks, allocator.cpp history): no existing fix; nearest is oneTBB#797 (Windows DllMain LoadLibrary, open, unfixed).
