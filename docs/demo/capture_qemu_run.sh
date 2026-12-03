#!/usr/bin/env bash
# capture_qemu_run.sh - re-run only steps 4-5 of scripts/qemu_validate.sh (boot the existing QNX 8.0 image, copy the
# already-built stock/patched binaries, run them) and record a timestamped transcript for the demo video.
# Usage: docs/demo/capture_qemu_run.sh [workdir]   (default /home/box/qnx-tbb-work, must already contain out-*/ and vm/)
set -uo pipefail
WORK=${1:-/home/box/qnx-tbb-work}
OUT=$(cd "$(dirname "$0")" && pwd)/capture
SSH_KEY=${SSH_KEY:-$HOME/.ssh/qnxvm_ed25519}; SSH_PORT=${SSH_PORT:-2222}; RUN_TIMEOUT=${RUN_TIMEOUT:-20}
TARGET_DIR=/data/tbb344
mkdir -p "$OUT"; T0=$(date +%s.%N)
log() { while IFS= read -r l; do printf "%7.1f %s\n" "$(awk -v a="$(date +%s.%N)" -v b="$T0" "BEGIN{print a-b}")" "$l"; done; }
cd "$WORK/vm"
ACCEL=(-cpu max); [ -w /dev/kvm ] && ACCEL=(-enable-kvm -cpu host)
rm -f output/qemu.pid
qemu-system-x86_64 -pidfile output/qemu.pid -nographic -serial "file:$OUT/serial.log" -monitor none -smp 2 "${ACCEL[@]}" -m 1G \
    -drive file=output/disk-qemu.vmdk,if=ide,id=drv0 \
    -netdev "user,id=net0,hostfwd=tcp:127.0.0.1:$SSH_PORT-:22" -device virtio-net-pci,netdev=net0 \
    -object rng-random,filename=/dev/urandom,id=rng0 -device virtio-rng-pci,rng=rng0 -kernel output/ifs.bin >qemu.out 2>&1 &
trap 'kill "$(cat "$WORK/vm/output/qemu.pid" 2>/dev/null)" 2>/dev/null || true' EXIT
SSHO=(-i "$SSH_KEY" -p "$SSH_PORT" -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=10 -o LogLevel=ERROR)
SSH=(ssh "${SSHO[@]}" root@127.0.0.1)
{
echo "\$ qemu-system-x86_64 ... -kernel output/ifs.bin   # QNX 8.0 x86_64 image from mkqnximage, TCG (no KVM)"
for _ in $(seq 60); do "${SSH[@]}" true 2>/dev/null && break; sleep 5; done
echo "\$ ssh root@qnx-target uname -a"
"${SSH[@]}" "uname -a; rm -rf $TARGET_DIR; mkdir -p $TARGET_DIR"
for v in stock patched; do
  scp -r -P "$SSH_PORT" -i "$SSH_KEY" -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR "$WORK/out-$v" "root@127.0.0.1:$TARGET_DIR/$v"
done
echo "\$ # copied stock and patched builds to $TARGET_DIR"
for v in stock patched; do for p in "real two_ctors" "real normal_path" "shim shim_main"; do
  set -- $p; rc=0
  echo "\$ ./$2      # $v oneTBB, timeout ${RUN_TIMEOUT}s"
  timeout "$RUN_TIMEOUT" "${SSH[@]}" "cd $TARGET_DIR/$v/$1 && LD_LIBRARY_PATH=$TARGET_DIR/$v/$1 ./$2" 2>&1 || rc=$?
  if [ "$rc" = 124 ]; then echo "RESULT $v/$2: HANG (no exit within ${RUN_TIMEOUT}s)"; "${SSH[@]}" "slay -f $2" >/dev/null 2>&1 || true
  else echo "RESULT $v/$2: exit $rc"; fi
done; done
} 2>&1 | log | tee "$OUT/transcript.txt"
