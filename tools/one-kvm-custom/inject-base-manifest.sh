#!/bin/bash
# 在构建机 test-612 上给现有底包写入 /usr/lib/one-kvm/base.json，并重压缩。
# 用法：inject-base-manifest.sh <model> <stamp> <source.img.xz> [kernel]
# 例：  inject-base-manifest.sh WXY-OEC 20261125 /root/oec-build/xxx.img.xz
#       inject-base-manifest.sh WXY-OEC 20261125 /root/oec-build/xxx.img.xz 6.1.174-rk35xx-runyf
# 底包不设版本号，按 “内核版本 + 构建日期” 标识。
# 不要在 192.168.8.5 / Zfile 目录里跑：临时文件会出现在网盘。
set -e

MODEL="${1:?model, e.g. WXY-OEC}"
STAMP="${2:?stamp, e.g. 20261125}"
SRC="${3:?source .img.xz}"
KERNEL="${4:-6.1.174-rk35xx-runyf}"
FILE_MODEL=$(printf '%s' "$MODEL" | tr 'A-Z' 'a-z')
WORK=/root/Repositories/local/kvm-products/build-host/oec-turbo/base-work

case "$STAMP" in
    [0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]) ;;
    *) echo "stamp 必须是 YYYYMMDD：$STAMP"; exit 1 ;;
esac
BUILT_AT="${STAMP:0:4}-${STAMP:4:2}-${STAMP:6:2}T00:00:00+08:00"

rm -rf "$WORK"
mkdir -p "$WORK"
cp "$SRC" "$WORK/orig.img.xz"
cd "$WORK"
xz -dk orig.img.xz

IMG="$WORK/orig.img"
L=$(losetup -Pf --show "$IMG")
trap 'umount /mnt/basep2 2>/dev/null || true; losetup -d "$L" 2>/dev/null || true' EXIT
mkdir -p /mnt/basep2
mount "${L}p2" /mnt/basep2

mkdir -p /mnt/basep2/usr/lib/one-kvm
cat > /mnt/basep2/usr/lib/one-kvm/base.json <<JSON
{
  "model": "${MODEL}",
  "kernel": "${KERNEL}",
  "built_at": "${BUILT_AT}",
  "build_id": "${STAMP}.manifest",
  "git_commit": "unknown",
  "git_dirty": false,
  "dtb_sha256": "unknown",
  "one_kvm_version": "0.2.9"
}
JSON
chmod 644 /mnt/basep2/usr/lib/one-kvm/base.json
cat /mnt/basep2/usr/lib/one-kvm/base.json

sync
umount /mnt/basep2
losetup -d "$L"
trap - EXIT

OUT="$WORK/${FILE_MODEL}-${KERNEL}-${STAMP}.img"
mv "$IMG" "$OUT"
xz -T0 -6 -f "$OUT"
ls -lh "$OUT.xz"
