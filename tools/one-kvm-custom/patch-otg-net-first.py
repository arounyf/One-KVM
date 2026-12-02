"""USB 虚拟网卡：把 RNDIS 排到复合 gadget 的第一个功能（修复 Windows「代码 10」）。

用法（在构建机 6.12 的 /root/One-KVM 上）：
    python3 tools/one-kvm-custom/patch-otg-net-first.py [仓库根目录]

背景（2026-11-25 实测，6.15 + Windows 6.11）：
- Windows 的 RNDIS 驱动要求 RNDIS 是复合设备的第一个功能（第一个 IAD）。
- 上游 src/otg/manager.rs 按 UAC → HID(×4) → MSD → RNDIS 的顺序 link 功能，
  ConfigFS 按 link 插入顺序决定接口编号，于是 RNDIS 落到 MI_04，
  usb80236.sys 启动失败 → 设备管理器「代码 10 / 该设备无法启动」，
  setupapi 里是 Configure Driver Package 0x00000bc3。
- 手动把 rndis.usb0 挪到最前 → Windows 枚举成 MI_00，被控机拿到 IP 且能 ping 通。

改法：新增 ordered_functions()，把网络功能（rndis/ecm/ncm）排到最前、其余保持原顺序，
setup() 建链和 bind() 时 recreate_config_links() 重建链都用这个顺序。

（部署脚本里的 okvm-rndis-first.sh 仍保留，用于跑旧 deb 的设备；新二进制里它检测到
 已经在第一位就直接退出，是 no-op。）
"""
import os
import sys

ROOT = sys.argv[1] if len(sys.argv) > 1 else "/root/One-KVM"
REL = "src/otg/manager.rs"
MARKER = "fn ordered_functions"

path = os.path.join(ROOT, REL)
s = open(path, encoding="utf-8").read()

if MARKER in s:
    print(f"[SKIP] {REL}（已打过）")
    sys.exit(0)

pairs = [
    # 1) 新增排序函数，放在 recreate_config_links 前面
    (
        """    fn recreate_config_links(&self) -> Result<()> {""",
        """    /// USB 功能挂载顺序。ConfigFS 按 link 插入顺序决定接口号，而 Windows 的
    /// RNDIS 驱动要求 RNDIS 必须是复合设备的第一个功能（第一个 IAD）；排在后面
    /// 会落到 MI_04，驱动启动失败（设备管理器「代码 10」）。
    /// 所以网络功能（rndis/ecm/ncm）一律排到最前，其余保持原顺序。
    fn ordered_functions(&self) -> Vec<&Box<dyn GadgetFunction>> {
        let is_net = |func: &&Box<dyn GadgetFunction>| {
            ["rndis.", "ecm.", "ncm."]
                .iter()
                .any(|prefix| func.name().starts_with(prefix))
        };
        let mut ordered: Vec<&Box<dyn GadgetFunction>> =
            self.functions.iter().filter(is_net).collect();
        ordered.extend(self.functions.iter().filter(|func| !is_net(func)));
        ordered
    }

    fn recreate_config_links(&self) -> Result<()> {""",
    ),
    # 2) 重建链按新顺序
    (
        """        // ConfigFS binds functions in link insertion order. Preserve the
        // setup order (UAC before HID), including on rebind: directory
        // iteration order is unspecified and can change endpoint allocation.
        for func in &self.functions {
            let dest = self.config_path.join(func.name());""",
        """        // ConfigFS binds functions in link insertion order. Preserve the
        // setup order (network first, then UAC/HID), including on rebind:
        // directory iteration order is unspecified and can change endpoint
        // allocation.
        for func in &self.functions {
            let dest = self.config_path.join(func.name());""",
    ),
    (
        """        for func in &self.functions {
            func.link(&self.config_path, &self.gadget_path)?;
        }

        Ok(())
    }""",
        """        for func in self.ordered_functions() {
            func.link(&self.config_path, &self.gadget_path)?;
        }

        Ok(())
    }""",
    ),
    # 3) 首次 setup 建链也按新顺序
    (
        """        for func in &self.functions {
            func.create(&self.gadget_path)?;
            func.link(&self.config_path, &self.gadget_path)?;
        }""",
        """        for func in self.ordered_functions() {
            func.create(&self.gadget_path)?;
            func.link(&self.config_path, &self.gadget_path)?;
        }""",
    ),
]

for old, new in pairs:
    n = s.count(old)
    if n != 1:
        sys.exit(f"[FAIL] {REL}: 匹配 {n} 次（需要 1 次） -> {old[:70]!r}")
    s = s.replace(old, new, 1)

open(path, "w", encoding="utf-8", newline="\n").write(s)
print(f"[OK] {REL}")
print("RNDIS 置顶补丁完成")
