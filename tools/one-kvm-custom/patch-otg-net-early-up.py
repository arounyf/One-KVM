"""OTG 网卡：bind 之后立刻把网卡拉起来（修 Windows 显示「速度 0 bps」）。

用法（在构建机 6.12 的 /root/One-KVM 上）：
    python3 tools/one-kvm-custom/patch-otg-net-early-up.py [仓库根目录]

背景：
- Windows 在 USB 枚举完成后几十毫秒内就查询一次链路速度（OID_GEN_LINK_SPEED），
  之后不会再查。查询时刻网卡若还没有 carrier（RNDIS 媒体状态=未连接），就回 0，
  状态窗口一直显示 0 bps，只有手动禁用/启用一次网卡才会恢复。
- 上游的顺序是 bind(UDC) → 解析网卡名 → nmcli 建桥挂载（秒级）。等桥建好，
  Windows 早就查完了。
- 「先建桥再 bind」行不通：网卡名是 bind 之后内核才分配的（ifname 还是 "okvm-ecm%d"）。

改法：bind 之后、桥接之前，先用 `ip link set <if> up` 把网卡拉起来（毫秒级），
让 carrier 在 Windows 查询之前就变 1；随后再走原来的 nmcli 桥接流程。
"""
import os
import sys

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
REVERT = "--revert" in sys.argv
ROOT = ARGS[0] if ARGS else "/root/One-KVM"
REL = "src/otg/service.rs"

OLD = """        let network_runtime = if let Some(ref usb_interface) = network_usb_interface {"""

NEW = """        // 尽早把 OTG 网卡拉起来：Windows 在枚举后几十毫秒就查询链路速度，
        // 等 nmcli 把桥搭好（秒级）已经来不及，会一直显示 0 bps。
        if let Some(ref early_interface) = network_usb_interface {
            let early_up = std::process::Command::new("ip")
                .args(["link", "set", early_interface, "up"])
                .status();
            match early_up {
                Ok(status) if status.success() => {
                    debug!("OTG network interface {} brought up before bridging", early_interface);
                }
                Ok(status) => warn!(
                    "Failed to bring up OTG network interface {}: {}",
                    early_interface, status
                ),
                Err(error) => warn!(
                    "Failed to run ip link set {} up: {}",
                    early_interface, error
                ),
            }
        }

        let network_runtime = if let Some(ref usb_interface) = network_usb_interface {"""

path = os.path.join(ROOT, REL)
s = open(path, encoding="utf-8").read()

old, new = (NEW, OLD) if REVERT else (OLD, NEW)
n = s.count(old)
if n != 1:
    sys.exit(f"[FAIL] 匹配 {n} 次（需要 1 次）")
s = s.replace(old, new, 1)
open(path, "w", encoding="utf-8", newline="\n").write(s)
print(f"[{'REVERT' if REVERT else 'OK'}] {REL}")
