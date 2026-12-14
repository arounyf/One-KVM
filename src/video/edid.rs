//! 运行时 EDID 切换（RK628 sysfs，参考 JetKVM 的 setEDID/HPD 流程）。
//!
//! 驱动侧（内核补丁 0009）在写入后会把 HPD 拉低 2 秒再拉起，让源端把它当成
//! “拔掉又插上”，重新读取 EDID 并重选分辨率。
use std::path::Path;

const SYSFS: &str = "/sys/bus/i2c/devices/1-0050/rk628_edid";

pub fn available() -> bool {
    Path::new(SYSFS).exists()
}

/// 当前 EDID（256 字节 hex），读不到返回 None。
pub fn current() -> Option<String> {
    std::fs::read_to_string(SYSFS).ok().map(|s| s.trim().to_string())
}

/// 校验并归一化：空串表示恢复驱动内置 EDID；否则必须是 512 个 hex 字符、
/// 每 128 字节块校验和为 0。
pub fn normalize(edid: &str) -> Result<String, String> {
    let t: String = edid.chars().filter(|c| !c.is_whitespace()).collect();
    if t.is_empty() {
        return Ok(String::new());
    }
    if t.len() != 512 {
        return Err(format!(
            "需要 512 个十六进制字符（256 字节 EDID），当前 {}",
            t.len()
        ));
    }
    if !t.chars().all(|c| c.is_ascii_hexdigit()) {
        return Err("EDID 含非十六进制字符".to_string());
    }
    let bytes: Vec<u8> = (0..256)
        .map(|i| u8::from_str_radix(&t[i * 2..i * 2 + 2], 16).unwrap())
        .collect();
    for (i, block) in bytes.chunks(128).enumerate() {
        if block.iter().map(|b| *b as u32).sum::<u32>() % 256 != 0 {
            return Err(format!("EDID 第 {} 块校验和错误", i));
        }
    }
    Ok(t)
}

/// 应用到 RK628：空串 -> 写 "default"。
pub fn apply(edid: &str) -> Result<(), String> {
    let normalized = normalize(edid)?;
    let payload = if normalized.is_empty() {
        "default".to_string()
    } else {
        normalized
    };
    std::fs::write(SYSFS, payload).map_err(|error| format!("写入 {SYSFS} 失败: {error}"))
}
