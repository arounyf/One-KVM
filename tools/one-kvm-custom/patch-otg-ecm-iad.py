"""OTG 网卡 ECM：补上复合设备的 IAD 声明（ECM 在 Windows 上没有内置驱动）。

用法：
    python3 tools/one-kvm-custom/patch-otg-ecm-iad.py [仓库根目录]

说明：
- Windows 没有任何 in-box 的 CDC-ECM 驱动（只有 RNDIS 和 NCM），
  所以 ECM 无论描述符怎么写，Windows 都只会显示未知设备 —— 这部分无解，
  Windows 请用 RNDIS/NCM。
- 但 ECM 在 Linux / macOS / Android 主机上是能用的；而且只要是「多个功能
  混在一个复合设备里」，设备级必须声明 IAD（0xEF/0x02/0x01），
  否则各家的 CDC 类驱动识别都不稳。原来这段只对 RNDIS 写，NCM/ECM 都缺。

本补丁把 bDeviceClass/SubClass/Protocol 从 os_desc 分支里提出来，三种模式都写；
os_desc（MS OS 描述符）仍然只给 RNDIS/NCM。
"""
import os
import sys

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
REVERT = "--revert" in sys.argv
ROOT = ARGS[0] if ARGS else "/root/One-KVM"
REL = "src/otg/network.rs"

NEW = """        // Windows 的 MS OS 描述符：RNDIS 用 "RNDIS"，NCM 用 "WINNCM"（in-box UsbNcm.sys）。
        // 不写的话 Windows 认不出这个网络功能，只显示未知设备。
        if let Some((compatible_id, sub_compatible_id, os_descriptor)) = self.os_descriptor_ids() {
            write_file(&gadget_path.join("bDeviceClass"), "0xEF")?;
            write_file(&gadget_path.join("bDeviceSubClass"), "0x02")?;
            write_file(&gadget_path.join("bDeviceProtocol"), "0x01")?;
            write_file(&gadget_path.join("os_desc/use"), "1")?;"""

FIXED = """        // 复合设备（HID + 网卡 + ...）设备级必须声明 IAD，否则主机的 CDC/网卡类驱动
        // 识别不稳。原来这段写在 os_desc 分支里，只有 RNDIS 才会被设置。
        write_file(&gadget_path.join("bDeviceClass"), "0xEF")?;
        write_file(&gadget_path.join("bDeviceSubClass"), "0x02")?;
        write_file(&gadget_path.join("bDeviceProtocol"), "0x01")?;

        // Windows 的 MS OS 描述符：RNDIS 用 "RNDIS"，NCM 用 "WINNCM"（in-box UsbNcm.sys）。
        // ECM 没有 Windows 内置驱动（只有 Linux/macOS/Android 主机可用），所以不写。
        if let Some((compatible_id, sub_compatible_id, os_descriptor)) = self.os_descriptor_ids() {
            write_file(&gadget_path.join("os_desc/use"), "1")?;"""

path = os.path.join(ROOT, REL)
s = open(path, encoding="utf-8").read()

old, new = (NEW, FIXED) if not REVERT else (FIXED, NEW)
n = s.count(old)
if n != 1:
    print(f"[{'SKIP' if n == 0 else 'FAIL'}] 匹配 {n} 次")
    sys.exit(0 if n == 0 else 1)
s = s.replace(old, new, 1)
open(path, "w", encoding="utf-8", newline="\n").write(s)
print(f"[{'REVERT' if REVERT else 'OK'}] src/otg/network.rs：IAD 声明对三种模式都生效")
