#!/usr/bin/env bash
# qemu_validate.sh - stock vs. patched oneTBB on a QNX 8.0 x86_64 QEMU target (qnx-ports/build-files#344).
#
# STATUS: run on QNX SDP 8.0 (8.0.0.00141) + mkqnximage x86_64 image under qemu-system-x86_64 (TCG); see logs/.
#
# What it does:
#   1. Builds oneTBB (qnx-ports/oneTBB, branch qnx-v2022.3.0-rc1) twice with qnx-ports/build-files/ports/oneTBB:
#      stock (APPLY_PATCHES=FALSE) and patched (the draft build-files change in qnx-ports/build-files/ of this repo).
#   2. Cross-compiles the reproducers in repro/ against each build.
#   3. Boots an x86_64 QEMU image with mkqnximage, copies both sets over ssh and runs them with a host-side timeout.
#   Expected: stock -> HANG (timeout) for two_ctors and shim_main; patched -> exit 0 for all three programs.
#
# Prerequisites (host: Ubuntu x86_64): QNX SDP 8.0 in $QNX_SDP (default ~/qnx800), cmake, git, patch,
#   qemu-system-x86 and the libvirt networking that mkqnximage expects, and an ssh key pair ($SSH_KEY / $SSH_KEY.pub).
#
# Usage: scripts/qemu_validate.sh [workdir]        (default workdir: ./qemu-work, created if missing)
set -euo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
WORK=$(mkdir -p "${1:-$REPO/qemu-work}" && cd "${1:-$REPO/qemu-work}" && pwd)
QNX_SDP=${QNX_SDP:-$HOME/qnx800}
SSH_KEY=${SSH_KEY:-$HOME/.ssh/qnxvm_ed25519}
SSH_PORT=${SSH_PORT:-2222}                # host port forwarded to the guest's sshd (QEMU user-mode networking)
RUN_TIMEOUT=${RUN_TIMEOUT:-20}          # seconds before a run on the target counts as a hang
JLEVEL=${JLEVEL:-4}
ONETBB_REF=qnx-v2022.3.0-rc1             # the branch the build-files CI uses (8249fbb at the time of writing)
ARCH=x86_64                              # QNX CPU name; qcc variant gcc_ntox86_64, CPUVARDIR x86_64
TARGET_DIR=/data/tbb344                  # scratch directory on the QNX target

die() { echo "error: $*" >&2; exit 2; }

# --- 0. environment ---------------------------------------------------------------------------------------------------
if [ -z "${QNX_HOST:-}" ] || [ -z "${QNX_TARGET:-}" ]; then
    [ -f "$QNX_SDP/qnxsdp-env.sh" ] || die "QNX SDP 8.0 not found (set QNX_SDP or source qnxsdp-env.sh first)"
    # shellcheck disable=SC1091
    . "$QNX_SDP/qnxsdp-env.sh" >/dev/null
fi
command -v qcc >/dev/null && command -v q++ >/dev/null || die "qcc/q++ not on PATH after qnxsdp-env.sh"
command -v mkqnximage >/dev/null || die "mkqnximage not on PATH"
[ -f "$SSH_KEY.pub" ] || die "ssh public key $SSH_KEY.pub not found"
echo "QNX_HOST=$QNX_HOST"; echo "QNX_TARGET=$QNX_TARGET"; qcc -V 2>&1 | head -n 3 || true

# --- 1. sources -------------------------------------------------------------------------------------------------------
cd "$WORK"
[ -d build-files ] || git clone --depth 1 https://github.com/qnx-ports/build-files.git
if ! grep -q APPLY_PATCHES build-files/ports/oneTBB/common.mk; then
    git -C build-files apply "$REPO"/qnx-ports/build-files/0001-oneTBB-apply-source-patches-fix-start-up-deadlock.patch
fi
for v in stock patched; do
    [ -d "oneTBB-$v" ] || git clone --depth 1 -b "$ONETBB_REF" https://github.com/qnx-ports/oneTBB.git "oneTBB-$v"
done

# --- 2. build both variants with the build-files recipe ---------------------------------------------------------------
build_tbb() {   # $1 = stock|patched, $2 = APPLY_PATCHES value
    make -C build-files/ports/oneTBB CPULIST=$ARCH clean
    make -C build-files/ports/oneTBB CPULIST=$ARCH install \
        QNX_PROJECT_ROOT="$WORK/oneTBB-$1" APPLY_PATCHES="$2" BUILD_TESTING=OFF JLEVEL="$JLEVEL" \
        USE_INSTALL_ROOT=1 INSTALL_ROOT_nto="$WORK/stage-$1"
}
build_tbb stock FALSE
build_tbb patched TRUE
grep -q initialization_in_progress oneTBB-patched/src/tbb/allocator.cpp || die "patch was not applied to oneTBB-patched"
! grep -q initialization_in_progress oneTBB-stock/src/tbb/allocator.cpp || die "oneTBB-stock is unexpectedly patched"

# --- 3. cross-compile the reproducers ---------------------------------------------------------------------------------
CXX="q++ -Vgcc_nto$ARCH"
for v in stock patched; do
    LIB="$WORK/stage-$v/$ARCH/usr/local/lib"; INC="$WORK/stage-$v/usr/local/include"; OUT="$WORK/out-$v"
    [ -f "$LIB/libtbbmalloc.so.2" ] || die "no libtbbmalloc.so.2 in $LIB"
    rm -rf "$OUT"; mkdir -p "$OUT/real" "$OUT/shim"
    # (a) the #344 scenario: two libraries allocate through TBB in constructors, real libtbbmalloc present
    for n in 1 2; do $CXX -O1 -fPIC -shared -DREPRO_LIB=$n -I"$INC" "$REPO/repro/two_ctors.cpp" -L"$LIB" -ltbb -o "$OUT/real/librepro$n.so"; done
    $CXX -O1 -I"$INC" "$REPO/repro/two_ctors.cpp" -L"$OUT/real" -L"$LIB" -lrepro1 -lrepro2 -ltbb -o "$OUT/real/two_ctors"
    # (b) no re-entry: patched TBB must still select the scalable allocator
    $CXX -O1 -I"$INC" "$REPO/repro/normal_path.cpp" -L"$LIB" -ltbb -o "$OUT/real/normal_path"
    cp -P "$LIB"/libtbb.so* "$LIB"/libtbbmalloc.so* "$OUT/real/"
    # (c) the Linux reproducer: a fake libtbbmalloc.so.2 whose constructor allocates through TBB (dlopen is in libc on QNX)
    $CXX -O1 -fPIC -shared -I"$INC" "$REPO/repro/shim.cpp" -L"$LIB" -ltbb -Wl,-soname,libtbbmalloc.so.2 -o "$OUT/shim/libtbbmalloc.so.2"
    $CXX -O1 -I"$INC" "$REPO/repro/main.cpp" -L"$LIB" -ltbb -o "$OUT/shim/shim_main"
    cp -P "$LIB"/libtbb.so* "$OUT/shim/"
    # the stock QNX image ships none of oneTBB's C++ runtime dependencies (libgomp, libc++, libgcc_s): bring them along
    for d in real shim; do
        cp -L "$QNX_TARGET/$ARCH/lib/libgomp.so.1" "$QNX_TARGET/$ARCH/lib/libgcc_s.so.1" "$QNX_TARGET/$ARCH/usr/lib/libc++.so.2" "$OUT/$d/"
    done
done

# --- 4. boot the QEMU target ------------------------------------------------------------------------------------------
# mkqnximage builds the image; we start QEMU ourselves with user-mode networking (no root/bridge needed) and forward
# host port $SSH_PORT to the guest's sshd.
mkdir -p "$WORK/vm"; cd "$WORK/vm"
mkqnximage --type=qemu --arch=$ARCH --ssh-ident="$SSH_KEY.pub" --noprompt --build >"$WORK/mkqnximage.log" 2>&1
ACCEL=(-cpu max); [ -w /dev/kvm ] && ACCEL=(-enable-kvm -cpu host)
qemu-system-x86_64 -pidfile output/qemu.pid -nographic -serial "file:$WORK/vm/serial.log" -monitor none -smp 2 "${ACCEL[@]}" -m 1G \
    -drive file=output/disk-qemu.vmdk,if=ide,id=drv0 \
    -netdev "user,id=net0,hostfwd=tcp:127.0.0.1:$SSH_PORT-:22" -device virtio-net-pci,netdev=net0 \
    -object rng-random,filename=/dev/urandom,id=rng0 -device virtio-rng-pci,rng=rng0 -kernel output/ifs.bin \
    >qemu.out 2>&1 &
trap 'kill "$(cat "$WORK/vm/output/qemu.pid" 2>/dev/null)" 2>/dev/null || true' EXIT
SSHO=(-i "$SSH_KEY" -p "$SSH_PORT" -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=10 -o LogLevel=ERROR)
SSH=(ssh "${SSHO[@]}" root@127.0.0.1)
for _ in $(seq 60); do "${SSH[@]}" true 2>/dev/null && break; sleep 5; done
"${SSH[@]}" "uname -a; rm -rf $TARGET_DIR; mkdir -p $TARGET_DIR" | tee "$WORK/uname.txt"
for v in stock patched; do
    scp -r -P "$SSH_PORT" -i "$SSH_KEY" -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR "$WORK/out-$v" "root@127.0.0.1:$TARGET_DIR/$v"
done

# --- 5. run ------------------------------------------------------------------------------------------------------------
run_one() {   # $1 = stock|patched, $2 = real|shim, $3 = program
    local rc=0
    timeout "$RUN_TIMEOUT" "${SSH[@]}" "cd $TARGET_DIR/$1/$2 && LD_LIBRARY_PATH=$TARGET_DIR/$1/$2 ./$3" || rc=$?
    if [ "$rc" = 124 ]; then
        echo "RESULT $1/$3: HANG (no exit within ${RUN_TIMEOUT}s)"
        "${SSH[@]}" "slay -f $3" >/dev/null 2>&1 || true
    else
        echo "RESULT $1/$3: exit $rc"
    fi
}
for v in stock patched; do
    run_one "$v" real two_ctors
    run_one "$v" real normal_path
    run_one "$v" shim shim_main
done 2>&1 | tee "$WORK/results.txt"
echo "Results saved to $WORK/results.txt. Expected: stock two_ctors/shim_main HANG, everything else exit 0,"
echo "patched normal_path prints allocator=scalable."
