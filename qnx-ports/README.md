# Integration drafts for the QNX ports

Ready-to-submit changes, kept here until they are validated on a QNX 8.0 target (see `../scripts/qemu_validate.sh`).
Nothing in this directory has been sent upstream yet.

## How the port is built today

`qnx-ports/build-files/ports/oneTBB` (build-files `main` at 44f0371) is a thin CMake wrapper. `common.mk` configures
the oneTBB checkout found at `$(QNX_PROJECT_ROOT)` (default `../oneTBB` next to `build-files`) with
`qnx.nto.toolchain.cmake`, and the per-CPU directories (`nto-aarch64-le`, `nto-x86_64-o`) only set
`CMAKE_SYSTEM_PROCESSOR`. The recipe applies no source patches. Its CI (`.github/workflows/oneTBB.yml`) checks out
`qnx-ports/oneTBB` at branch `qnx-v2022.3.0-rc1` (8249fbb, the commit named in issue #344) and builds for SDP 7.1 and 8.0.

Other ports in the same repository carry source patches next to their recipe and apply them from `common.mk` with
`patch -N` (for example `ports/glib` and `ports/cairo`), so a patch file in the port directory fits the existing layout.

## Option A (draft here): patch file in build-files

`build-files/0001-oneTBB-apply-source-patches-fix-start-up-deadlock.patch` (git format-patch, applies with `git apply`
to build-files 44f0371) adds:

- `ports/oneTBB/patches/0001-allocator-reentrant-safe-init.patch`: the fix, as a `-p1` patch against
  `qnx-ports/oneTBB@qnx-v2022.3.0-rc1` (1 file, `src/tbb/allocator.cpp`, +40/-3).
- `ports/oneTBB/common.mk`: a new `oneTBB_patch` step that `oneTBB_all` depends on. It applies every
  `patches/*.patch` to `$(QNX_PROJECT_ROOT)` in name order, skips a patch that is already applied (reverse dry-run),
  and stops the build if a patch neither applies nor is already applied. `APPLY_PATCHES=FALSE` turns it off.
- `ports/oneTBB/README.md`: a short "Patches" section.

The resulting files are also expanded under `build-files/ports/oneTBB/` for easy reading.

Checked on Linux without the QNX make system (stub `qconfig.mk`/`qmacros.mk`/`qtargets.mk`, target `oneTBB_patch`):
first run applies the patch, second run reports "already applied" and exits 0, `APPLY_PATCHES=FALSE` does nothing,
and a tree where the patch context does not match stops with an error. The full `make install` with qcc is
pending QEMU validation (needs SDP 8.0).

## Option B: commit on qnx-ports/oneTBB

`oneTBB/0001-Make-allocator-initialization-safe-against-same-thread-re-entry.patch` is the same change as a
`git format-patch` commit on `qnx-v2022.3.0-rc1`. If the maintainers prefer to keep build-files free of source
patches, this goes to `qnx-ports/oneTBB` instead and the build-files recipe stays unchanged.

## Option C: upstream

`../reentrant-init-upstream-master.patch` is the same fix rebased on `uxlfoundation/oneTBB` master (3006bfc714).
Stock master hangs in the Linux reproducer as well, so the fix is not QNX-specific; once it lands upstream and the
port is rebased, options A/B can be dropped.
