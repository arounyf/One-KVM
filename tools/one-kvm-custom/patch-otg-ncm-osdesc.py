"""OTG 网卡 NCM：补上 Windows 的 MS OS 描述符（WINNCM），让系统认出 NCM 网卡。

用法（在构建机 6.12 的 /root/One-KVM 上）：
    python3 tools/one-kvm-custom/patch-otg-ncm-osdesc.py [仓库根目录]

现象：把 OTG 网络共享切成 NCM（这也是上游默认值）后，Windows 侧根本认不出网卡
（未知设备 / 没有网络适配器）；切成 RNDIS 则正常工作。

原因：`src/otg/network.rs` 只在 `mode == Rndis` 时写 MS OS 描述符
（bDeviceClass=0xEF/0x02/0x01 + os_desc/interface.rndis/compatible_id="RNDIS"）。
NCM 什么都不写，而 Windows 的 in-box NCM 驱动（UsbNcm.sys / "USB NCM Host Device"）
要靠 CompatibleID **"WINNCM"** 才会自动绑定 —— 没有它就成了未知设备。

改法：把这段抽成 os_descriptor_ids()，RNDIS -> ("RNDIS","5162001","interface.rndis")，
NCM -> ("WINNCM","5162001","interface.ncm")；create/link/unlink 三处都用它。
（ECM 不处理：Windows 没有 in-box ECM 驱动，给了也认不出。）
"""
import os
import sys

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
REVERT = "--revert" in sys.argv
ROOT = ARGS[0] if ARGS else "/root/One-KVM"
REL = "src/otg/network.rs"

OLD_CREATE = """        if self.mode == OtgNetworkDriverMode::Rndis {
            write_file(&gadget_path.join("bDeviceClass"), "0xEF")?;
            write_file(&gadget_path.join("bDeviceSubClass"), "0x02")?;
            write_file(&gadget_path.join("bDeviceProtocol"), "0x01")?;
            write_file(&gadget_path.join("os_desc/use"), "1")?;
            write_file(&gadget_path.join("os_desc/b_vendor_code"), "0xcd")?;
            write_bytes(&gadget_path.join("os_desc/qw_sign"), b"MSFT100")?;
            write_file(
                &function_path.join("os_desc/interface.rndis/compatible_id"),
                "RNDIS",
            )?;
            write_file(
                &function_path.join("os_desc/interface.rndis/sub_compatible_id"),
                "5162001",
            )?;
        }"""

NEW_CREATE = """        // Windows 的 MS OS 描述符：RNDIS 用 "RNDIS"，NCM 用 "WINNCM"（in-box UsbNcm.sys）。
        // 不写的话 Windows 认不出这个网络功能，只显示未知设备。
        if let Some((compatible_id, sub_compatible_id, os_descriptor)) = self.os_descriptor_ids() {
            write_file(&gadget_path.join("bDeviceClass"), "0xEF")?;
            write_file(&gadget_path.join("bDeviceSubClass"), "0x02")?;
            write_file(&gadget_path.join("bDeviceProtocol"), "0x01")?;
            write_file(&gadget_path.join("os_desc/use"), "1")?;
            write_file(&gadget_path.join("os_desc/b_vendor_code"), "0xcd")?;
            write_bytes(&gadget_path.join("os_desc/qw_sign"), b"MSFT100")?;
            write_file(
                &function_path.join(format!("os_desc/{os_descriptor}/compatible_id")),
                compatible_id,
            )?;
            write_file(
                &function_path.join(format!("os_desc/{os_descriptor}/sub_compatible_id")),
                sub_compatible_id,
            )?;
        }"""

OLD_MODE = """    pub fn mode(&self) -> OtgNetworkDriverMode {
        self.mode
    }"""

NEW_MODE = """    pub fn mode(&self) -> OtgNetworkDriverMode {
        self.mode
    }

    /// Windows 的 MS OS 描述符三元组：(CompatibleID, SubCompatibleID, configfs 里的 os_desc 目录名)。
    /// RNDIS 走 Usb80236.sys（"RNDIS"），NCM 走 in-box 的 UsbNcm.sys（"WINNCM"）。
    /// ECM 没有 Windows in-box 驱动，返回 None。
    fn os_descriptor_ids(&self) -> Option<(&'static str, &'static str, &'static str)> {
        match self.mode {
            OtgNetworkDriverMode::Rndis => Some(("RNDIS", "5162001", "interface.rndis")),
            OtgNetworkDriverMode::Ncm => Some(("WINNCM", "5162001", "interface.ncm")),
            OtgNetworkDriverMode::Ecm => None,
        }
    }"""

OLD_LINK = """        if self.mode == OtgNetworkDriverMode::Rndis {
            let os_desc_link = gadget_path.join("os_desc/c.1");"""

NEW_LINK = """        if self.os_descriptor_ids().is_some() {
            let os_desc_link = gadget_path.join("os_desc/c.1");"""

OLD_UNLINK = """        if self.mode == OtgNetworkDriverMode::Rndis {
            if let Some(gadget_path) = config_path.parent().and_then(Path::parent) {"""

NEW_UNLINK = """        if self.os_descriptor_ids().is_some() {
            if let Some(gadget_path) = config_path.parent().and_then(Path::parent) {"""


def apply(s, old, new, label):
    n = s.count(old)
    if n != 1:
        sys.exit(f"[FAIL] {label}: 匹配 {n} 次（需要 1 次）")
    return s.replace(old, new, 1)


path = os.path.join(ROOT, REL)
s = open(path, encoding="utf-8").read()

if REVERT:
    s = apply(s, NEW_CREATE, OLD_CREATE, "create(revert)")
    s = apply(s, NEW_MODE, OLD_MODE, "mode(revert)")
    s = apply(s, NEW_LINK, OLD_LINK, "link(revert)")
    s = apply(s, NEW_UNLINK, OLD_UNLINK, "unlink(revert)")
    open(path, "w", encoding="utf-8", newline="\n").write(s)
    print("[REVERT] src/otg/network.rs")
    sys.exit(0)

if "WINNCM" in s:
    print("[SKIP] 已打过")
    sys.exit(0)

s = apply(s, OLD_CREATE, NEW_CREATE, "create")
s = apply(s, OLD_MODE, NEW_MODE, "mode")
s = apply(s, OLD_LINK, NEW_LINK, "link")
s = apply(s, OLD_UNLINK, NEW_UNLINK, "unlink")
open(path, "w", encoding="utf-8", newline="\n").write(s)
print("[OK] src/otg/network.rs：NCM 补 WINNCM 描述符")
