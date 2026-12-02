#!/usr/bin/env python3
"""按 USB 网卡模式错开 idProduct，避免 Windows 的 usbflags 缓存串味。

问题（2026-11-25，6.70 + Win10 19045 实测）：
  Windows 在 HKLM\\SYSTEM\\CurrentControlSet\\Control\\usbflags 下按
  VID + PID + bcdDevice 缓存枚举结果，**包括"这台设备有没有 MS OS 描述符"**。
  三种 USB 网卡模式共用 0x1d6b:0x0104 时，只要有一次枚举没拿到 OS 描述符
  （比如切换模式时 gadget 绑定失败、或先 RNDIS 后 NCM），Windows 就记住
  "无描述符"，之后再也不发 0x03EE / 0xCD 请求 —— NCM 拿不到 WINNCM
  兼容 ID，驱动装不上，设备管理器里是「未知设备」。

  实测证据：PID=0x0104 时 27 个 setup 请求里 0 个 0x03EE；
            改成 0x0105 后立刻出现 1 个 0x03EE + 7 个 0xCD，
            被控机随即装上 UsbNcm.sys，okvm-ncm0 载波拉起来。

修法：PID 按模式偏移 —— 不联网/RNDIS 用配置值(0x0104)、NCM +1、ECM +2。
幂等：已打过会直接退出。
"""
import sys

ROOT = sys.argv[1] if len(sys.argv) > 1 else '.'
MARK = 'product_id_offset'
changed = []


def edit(path, old, new, required=True):
    try:
        s = open(path, encoding='utf-8').read()
    except FileNotFoundError:
        if required:
            sys.exit(f'找不到 {path}')
        return
    if new.split('\n')[0] in s and MARK in s:
        return
    if old not in s:
        if any(MARK in line for line in s.split('\n')):
            return
        sys.exit(f'{path}: 锚点没匹配上，源码可能已改过\n---\n{old[:200]}')
    open(path, 'w', encoding='utf-8', newline='\n').write(s.replace(old, new, 1))
    changed.append(path)


# 1) 给 GadgetFunction 加一个默认返回 0 的方法
edit(
    f'{ROOT}/src/otg/function.rs',
    """    fn cleanup(&self, gadget_path: &Path) -> Result<()>;
}""",
    """    fn cleanup(&self, gadget_path: &Path) -> Result<()>;

    /// 该功能要求 idProduct 偏移多少。
    /// Windows 按 VID+PID+bcdDevice 缓存 usbflags（含"有没有 MS OS 描述符"），
    /// 不同网卡模式共用同一 PID 会让它沿用上一次的缓存，NCM/ECM 就拿不到
    /// WINNCM/兼容 ID，驱动装不上。默认 0 = 不偏移。
    fn product_id_offset(&self) -> u16 {
        0
    }
}""",
)

# 2) NetworkFunction 按模式返回偏移
edit(
    f'{ROOT}/src/otg/network.rs',
    """impl GadgetFunction for NetworkFunction {
    fn name(&self) -> &str {
        &self.name
    }""",
    """impl GadgetFunction for NetworkFunction {
    fn name(&self) -> &str {
        &self.name
    }

    fn product_id_offset(&self) -> u16 {
        match self.mode {
            OtgNetworkDriverMode::Rndis => 0,
            OtgNetworkDriverMode::Ncm => 1,
            OtgNetworkDriverMode::Ecm => 2,
        }
    }""",
)

# 3) manager 写 idProduct 时加上偏移
edit(
    f'{ROOT}/src/otg/manager.rs',
    """        write_file(
            &self.gadget_path.join("idProduct"),
            &format!("0x{:04x}", self.descriptor.product_id),
        )?;""",
    """        // 按功能错开 PID：Windows 的 usbflags 缓存以 VID+PID+bcdDevice 为键，
        // 共用 PID 时切换网卡模式会沿用旧的"无 MS OS 描述符"记录，
        // NCM/ECM 就永远拿不到 WINNCM 兼容 ID（2026-11-25 实测）。
        let pid_offset = self
            .functions
            .iter()
            .map(|f| f.product_id_offset())
            .max()
            .unwrap_or(0);
        write_file(
            &self.gadget_path.join("idProduct"),
            &format!("0x{:04x}", self.descriptor.product_id.wrapping_add(pid_offset)),
        )?;""",
)

if changed:
    print('已修改:')
    for p in changed:
        print('  ' + p)
else:
    print('已经是打过补丁的状态，跳过')
