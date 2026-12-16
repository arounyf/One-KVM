#!/usr/bin/env python3
"""one-kvm：运行时 EDID 切换（参考 JetKVM 的 getEDID/setEDID 思路）。

- 配置项 video.edid：空=驱动内置 EDID（DELL D2721H），或 256 字节 hex；
- 保存时校验并通过 /sys/bus/i2c/devices/1-0050/rk628_edid 应用；
- 开机时重放已保存的 EDID（JetKVM 也把 EdidString 持久化并在启动时应用）；
- 驱动侧（内核补丁 0009）负责 HPD 拉低 2 秒再拉起，与 JetKVM 的
  changeHostDisplay 行为一致。
"""
import os
import sys

ROOT = next((a for a in sys.argv[1:] if not a.startswith("--")), "/root/Repositories/opensource/One-KVM")


def patch(rel, pairs, marker=None):
    path = os.path.join(ROOT, rel)
    s = open(path, encoding="utf-8").read()
    if marker and marker in s:
        print(f"[SKIP] {rel}")
        return
    for old, new in pairs:
        n = s.count(old)
        if n != 1:
            sys.exit(f"[FAIL] {rel}: 匹配 {n} 次 -> {old[:90]!r}")
        s = s.replace(old, new, 1)
    open(path, "w", encoding="utf-8", newline="\n").write(s)
    print(f"[OK] {rel}")


# 1) 新模块
edid_rs = '''//! 运行时 EDID 切换（RK628 sysfs，参考 JetKVM 的 setEDID/HPD 流程）。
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
'''
open(os.path.join(ROOT, "src/video/edid.rs"), "w", encoding="utf-8", newline="\n").write(edid_rs)
print("[OK] src/video/edid.rs")

patch("src/video/mod.rs", [
    ("pub mod loopout;\n", "pub mod edid;\npub mod loopout;\n"),
], marker="pub mod edid;")

# 2) 配置 schema
patch("src/config/schema/web.rs", [
    ("""    /// HDMI 环出：把 HDMI IN 画面同时输出到本地 HDMI OUT
    pub loop_out_enabled: bool,
}""",
     """    /// HDMI 环出：把 HDMI IN 画面同时输出到本地 HDMI OUT
    pub loop_out_enabled: bool,
    /// EDID：空 = 驱动内置（DELL D2721H 1080p60），或 256 字节 hex
    pub edid: String,
}"""),
    ("""            quality: 80,
            loop_out_enabled: false,
        }""",
     """            quality: 80,
            loop_out_enabled: false,
            edid: String::new(),
        }"""),
], marker="pub edid: String")

# 3) 更新类型
patch("src/web/handlers/config/types.rs", [
    ("""    pub quality: Option<u32>,
    pub loop_out_enabled: Option<bool>,
}""",
     """    pub quality: Option<u32>,
    pub loop_out_enabled: Option<bool>,
    pub edid: Option<String>,
}"""),
    ("""        if let Some(loop_out_enabled) = self.loop_out_enabled {
            config.loop_out_enabled = loop_out_enabled;
        }""",
     """        if let Some(loop_out_enabled) = self.loop_out_enabled {
            config.loop_out_enabled = loop_out_enabled;
        }
        if let Some(ref edid) = self.edid {
            config.edid = edid.clone();
        }"""),
], marker="config.edid = edid.clone()")

# 4) 保存时应用
patch("src/web/handlers/config/video.rs", [
    ("""    req.validate()?;

    let _apply_guard = try_apply_lock(&state.config_apply_locks.video, "video")?;""",
     """    if let Some(ref edid) = req.edid {
        crate::video::edid::normalize(edid)
            .map_err(|error| crate::error::AppError::BadRequest(format!("EDID: {error}")))?;
    }
    req.validate()?;

    let old_edid = state.config.get().video.edid.clone();

    let _apply_guard = try_apply_lock(&state.config_apply_locks.video, "video")?;"""),
    ("""    crate::video::loopout::set_enabled(new_video_config.loop_out_enabled);""",
     """    crate::video::loopout::set_enabled(new_video_config.loop_out_enabled);
    if new_video_config.edid != old_edid {
        if let Err(error) = crate::video::edid::apply(&new_video_config.edid) {
            tracing::warn!("edid: failed to apply: {}", error);
        }
    }"""),
], marker="edid: failed to apply")

# 5) 开机重放
patch("src/main.rs", [
    ("    one_kvm::video::loopout::set_enabled(config.video.loop_out_enabled);\n",
     """    one_kvm::video::loopout::set_enabled(config.video.loop_out_enabled);
    if !config.video.edid.is_empty() {
        let edid = config.video.edid.clone();
        tokio::spawn(async move {
            // 等采集管线先起来，再切 EDID（切换会拉低 HPD 约 2 秒）
            tokio::time::sleep(std::time::Duration::from_secs(3)).await;
            if let Err(error) = one_kvm::video::edid::apply(&edid) {
                tracing::warn!("edid: failed to apply saved EDID: {}", error);
            }
        });
    }
"""),
], marker="failed to apply saved EDID")

print("done")
