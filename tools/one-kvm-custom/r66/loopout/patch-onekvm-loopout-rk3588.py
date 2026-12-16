#!/usr/bin/env python3
"""环出：支持 RK3588（BGR24 / RGB888 与 NV12 单平面）。

- 采集格式不是 NV12 时也启动环出：BGR24/RGB24 在 DRM 侧声明为 RGB888
  （AIoT-3588A 实测：hdmirx 报 BGR3 但内存是 R,G,B，声明 RGB888 颜色才对）；
- 引擎本身（loopout.c）改为优先 primary 平面，见同目录 C 源码。
"""
import os
import sys

ROOT = next((a for a in sys.argv[1:] if not a.startswith("--")), "/root/Repositories/opensource/One-KVM")
MARKER = "loopout_fourcc"

SRC = "src/video/capture/linux.rs"
path = os.path.join(ROOT, SRC)
s = open(path, encoding="utf-8").read()
if MARKER in s:
    print("[SKIP] already patched")
    sys.exit(0)

old = """        let loopout = if crate::video::loopout::enabled() && actual_format == PixelFormat::Nv12 {
            crate::video::loopout::LoopOut::start(
                actual_resolution.width,
                actual_resolution.height,
                stride,
                mappings
                    .first()
                    .and_then(|planes| planes.first())
                    .map(|m| m.len() as u32)
                    .unwrap_or(0),
                0x3231_564e,
            )
        } else {
            None
        };"""
new = """        // 环出：NV12 直接送；BGR24/RGB24 在 DRM 侧声明 RGB888
        // （AIoT-3588A 实测：hdmirx 报 BGR3 但内存是 R,G,B，声明 RGB888 颜色才对）
        let loopout_fourcc = match actual_format {
            PixelFormat::Nv12 => Some(0x3231_564e_u32), // DRM_FORMAT_NV12
            PixelFormat::Bgr24 | PixelFormat::Rgb24 => Some(0x3432_4752_u32), // DRM_FORMAT_RGB888
            _ => None,
        };
        let loopout = if crate::video::loopout::enabled() {
            loopout_fourcc.and_then(|fourcc| {
                crate::video::loopout::LoopOut::start(
                    actual_resolution.width,
                    actual_resolution.height,
                    stride,
                    mappings
                        .first()
                        .and_then(|planes| planes.first())
                        .map(|m| m.len() as u32)
                        .unwrap_or(0),
                    fourcc,
                )
            })
        } else {
            None
        };"""
n = s.count(old)
if n != 1:
    sys.exit(f"[FAIL]: 匹配 {n} 次")
s = s.replace(old, new, 1)
open(path, "w", encoding="utf-8", newline="\n").write(s)
print("[OK]", SRC)
