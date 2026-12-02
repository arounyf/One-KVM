use std::path::Path;

use crate::error::Result;

pub trait GadgetFunction: Send + Sync {
    fn name(&self) -> &str;

    fn create(&self, gadget_path: &Path) -> Result<()>;

    fn link(&self, config_path: &Path, gadget_path: &Path) -> Result<()>;

    fn unlink(&self, config_path: &Path) -> Result<()>;

    fn cleanup(&self, gadget_path: &Path) -> Result<()>;

    /// 该功能要求 idProduct 偏移多少。
    /// Windows 按 VID+PID+bcdDevice 缓存 usbflags（含"有没有 MS OS 描述符"），
    /// 不同网卡模式共用同一 PID 会让它沿用上一次的缓存，NCM/ECM 就拿不到
    /// WINNCM/兼容 ID，驱动装不上。默认 0 = 不偏移。
    fn product_id_offset(&self) -> u16 {
        0
    }
}
