#!/usr/bin/env python3
"""把构建机上的 MAC 生成脚本统一改成 02 + 5 字节（40 bit）标准。

只改哈希和格式，不动各自的回退链和其它逻辑。
"""
import sys
from pathlib import Path

OLD_SUFFIX = """    SUF=$(printf '%s' "$CID" | md5sum | cut -c1-6 | tr 'a-f' 'A-F' | sed 's/../&:/g;s/:$//')
    printf '02:59:46:%s\\n' "$SUF" > "$FILE"
"""

NEW_SUFFIX = """    HASH=$(printf '%s' "$CID" | sha256sum | cut -d' ' -f1)
    SUF=$(printf '%s' "$HASH" | cut -c55-64 | sed 's/../&:/g;s/:$//' | tr 'a-f' 'A-F')
    printf '02:%s\\n' "$SUF" > "$FILE"
"""

OLD_CASE = '    case "$CID" in ""|0|00000000|0000000000000000) CID="" ;; esac\n'
NEW_CASE = """    # 空、全 0、全 F 的 efuse 都视为无效
    if [ -n "$CID" ] && [ -z "$(printf '%s' "$CID" | tr -d '0Ff')" ]; then
        CID=""
    fi
"""


def fix_standalone(path: Path):
    s = path.read_text(encoding="utf-8")
    if "sha256sum" in s:
        print(f"[SKIP] {path}")
        return
    if s.count(OLD_SUFFIX) != 1:
        sys.exit(f"[FAIL] {path}: suffix block matched {s.count(OLD_SUFFIX)}")
    s = s.replace(OLD_SUFFIX, NEW_SUFFIX, 1)
    if s.count(OLD_CASE) == 1:
        s = s.replace(OLD_CASE, NEW_CASE, 1)
    else:
        print(f"[WARN] {path}: 没有 0/FF 校验块，跳过")
    s = s.replace("# 规范 02:59:46:XX:XX:XX", "# 规范 02:XX:XX:XX:XX:XX")
    path.write_text(s, encoding="utf-8", newline="\n")
    print(f"[OK] {path}")


def fix_base_script(path: Path):
    s = path.read_text(encoding="utf-8")
    if "sha256sum" in s:
        print(f"[SKIP] {path}")
        return
    if s.count(OLD_SUFFIX) != 1:
        sys.exit(f"[FAIL] {path}: suffix block matched {s.count(OLD_SUFFIX)}")
    s = s.replace(OLD_SUFFIX, NEW_SUFFIX, 1)
    anchor = '    CID=$(cat /sys/class/mmc_host/mmc0/mmc0:*/cid 2>/dev/null | head -1)\n'
    guard = (
        anchor
        + '    if [ -n "$CID" ] && [ -z "$(printf \'%s\' "$CID" | tr -d \'0Ff\')" ]; then CID=""; fi\n'
    )
    if s.count(anchor) == 1:
        s = s.replace(anchor, guard, 1)
    else:
        print(f"[WARN] {path}: 没找到 eMMC CID 锚点")
    s = s.replace("# 规范：02:59:46:XX:XX:XX", "# 规范：02:XX:XX:XX:XX:XX")
    s = s.replace("# 规范 02:59:46:XX:XX:XX", "# 规范 02:XX:XX:XX:XX:XX")
    s = s.replace(
        "#   XX:XX:XX= eMMC CID 的 MD5 前 3 字节",
        "#   XX:..:EE  = SHA-256 最后 5 字节（40 bit）",
    )
    path.write_text(s, encoding="utf-8", newline="\n")
    print(f"[OK] {path}")


if __name__ == "__main__":
    fix_standalone(Path("/root/Repositories/local/kvm-products/build-host/kvm-kernel/basefiles/one-kvm-mac.sh"))
    fix_base_script(Path("/root/oec-build/mk-base-image.sh"))
