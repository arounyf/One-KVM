#!/usr/bin/env python3
"""把 HDMI 环出引擎接进 one-kvm：build.rs 编译 C、Rust 模块、采集钩子、开关同步。

用法: patch-onekvm-loopout-engine.py [one-kvm 根目录]
前置: libs/loopout/{loopout.c, vendor/libdrm, vendor/lib} 已就位
"""
import os
import sys

ROOT = next((a for a in sys.argv[1:] if not a.startswith("--")), "/root/Repositories/opensource/One-KVM")


def patch(rel, pairs, marker):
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


# 1. Rust 模块
mod = '''//! HDMI 环出引擎（C 后端，rockchip GEM + DRM）。
//!
//! 开关状态由配置层写入 [`set_enabled`]；采集流打开时如果开启，
//! 就初始化引擎，并在每帧交给编码前调用 [`LoopOut::submit`]。
use std::os::raw::c_int;
use std::sync::atomic::{AtomicBool, Ordering};

extern "C" {
    fn loopout_init(w: c_int, h: c_int, stride: c_int, size: c_int, fourcc: u32) -> c_int;
    fn loopout_submit(frame: *const u8) -> c_int;
    fn loopout_close();
}

static ENABLED: AtomicBool = AtomicBool::new(false);

pub fn set_enabled(enabled: bool) {
    ENABLED.store(enabled, Ordering::Relaxed);
}

pub fn enabled() -> bool {
    ENABLED.load(Ordering::Relaxed)
}

pub struct LoopOut;

impl LoopOut {
    /// 打开 HDMI OUT 的 DRM 显示并分配 GEM 扫描缓冲。
    pub fn start(w: u32, h: u32, stride: u32, size: u32, fourcc: u32) -> Option<Self> {
        if !enabled() || w == 0 || h == 0 || stride == 0 || size == 0 {
            return None;
        }
        let rc = unsafe {
            loopout_init(
                w as c_int,
                h as c_int,
                stride as c_int,
                size as c_int,
                fourcc,
            )
        };
        if rc == 0 { Some(Self) } else { None }
    }

    pub fn submit(&self, frame: &[u8]) {
        if frame.is_empty() {
            return;
        }
        unsafe {
            loopout_submit(frame.as_ptr());
        }
    }
}

impl Drop for LoopOut {
    fn drop(&mut self) {
        unsafe { loopout_close() };
    }
}
'''
open(os.path.join(ROOT, "src/video/loopout.rs"), "w", encoding="utf-8", newline="\n").write(mod)
print("[OK] src/video/loopout.rs")

# 2. 模块注册
patch("src/video/mod.rs", [
    ("pub mod format;\n", "pub mod format;\npub mod loopout;\n"),
], marker="pub mod loopout;")

# 3. CaptureStream 字段 + 初始化 + 帧钩子
patch("src/video/capture/linux.rs", [
    (
        "    mappings: Vec<Vec<PlaneMapping>>,\n    subdev_fd: Option<File>,",
        "    mappings: Vec<Vec<PlaneMapping>>,\n    loopout: Option<crate::video::loopout::LoopOut>,\n    subdev_fd: Option<File>,",
    ),
    (
        "        let mut stream = Self {\n",
        """        let loopout = if crate::video::loopout::enabled() && actual_format == PixelFormat::Nv12 {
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
        };

        let mut stream = Self {
""",
    ),
    (
        "            #[cfg(feature = \"rkmpp\")]\n            dmabuf_cache: None,\n        };",
        "            #[cfg(feature = \"rkmpp\")]\n            dmabuf_cache: None,\n            loopout,\n        };",
    ),
    (
        "        self.queue_buffer(index as u32)\n            .map_err(|e| io::Error::other(e.to_string()))?;",
        """        if let Some(loopout) = &self.loopout {
            if total > 0 {
                loopout.submit(dst);
            }
        }

        self.queue_buffer(index as u32)
            .map_err(|e| io::Error::other(e.to_string()))?;""",
    ),
], marker="loopout: Option<crate::video::loopout::LoopOut>")

# 4. 启动时从配置同步开关
patch("src/main.rs", [
    (
        "    let config = runtime.config();\n",
        "    let config = runtime.config();\n    one_kvm::video::loopout::set_enabled(config.video.loop_out_enabled);\n",
    ),
], marker="loopout::set_enabled")

# 5. 保存配置时同步开关
patch("src/web/handlers/config/video.rs", [
    (
        "    let new_video_config = state.config.get().video.clone();\n",
        "    let new_video_config = state.config.get().video.clone();\n    crate::video::loopout::set_enabled(new_video_config.loop_out_enabled);\n",
    ),
], marker="loopout::set_enabled")

# 6. build.rs 编译 C 引擎
patch("build.rs", [
    (
        "    // Generate minimal secrets module\n    generate_secrets();\n",
        "    // Generate minimal secrets module\n    generate_secrets();\n\n    // Compile the HDMI loop-out engine\n    compile_loopout();\n",
    ),
], marker="compile_loopout()")

build_fn = r'''
/// Compile the HDMI loop-out C engine (rockchip GEM + libdrm) into a static archive.
fn compile_loopout() {
    let target_os = std::env::var("CARGO_CFG_TARGET_OS").unwrap_or_default();
    if target_os != "linux" {
        return;
    }
    let target_arch = std::env::var("CARGO_CFG_TARGET_ARCH").unwrap_or_default();
    let manifest = std::path::PathBuf::from(std::env::var("CARGO_MANIFEST_DIR").unwrap());
    let out = std::path::PathBuf::from(std::env::var("OUT_DIR").unwrap());
    let src = manifest.join("libs/loopout/loopout.c");
    let inc = manifest.join("libs/loopout/vendor/libdrm");
    let libdir = manifest.join("libs/loopout/vendor/lib");
    if !src.exists() {
        println!("cargo:warning=loopout.c missing; loop-out disabled");
        return;
    }
    let cc = match target_arch.as_str() {
        "aarch64" => "aarch64-linux-gnu-gcc",
        "arm" => "arm-linux-gnueabihf-gcc",
        _ => "cc",
    };
    let obj = out.join("loopout.o");
    let ar = out.join("libloopout.a");
    let status = std::process::Command::new(cc)
        .arg("-O2")
        .arg("-fPIC")
        .arg("-I")
        .arg(&inc)
        .arg("-c")
        .arg(&src)
        .arg("-o")
        .arg(&obj)
        .status()
        .expect("failed to run C compiler for loopout");
    assert!(status.success(), "loopout.c compilation failed");
    let _ = std::fs::remove_file(&ar);
    let status = std::process::Command::new("ar")
        .arg("rcs")
        .arg(&ar)
        .arg(&obj)
        .status()
        .expect("failed to run ar for loopout");
    assert!(status.success(), "loopout archive failed");
    println!("cargo:rustc-link-search=native={}", out.display());
    println!("cargo:rustc-link-lib=static=loopout");
    println!("cargo:rustc-link-search=native={}", libdir.display());
    println!("cargo:rustc-link-lib=dylib=drm");
    println!("cargo:rerun-if-changed=libs/loopout/loopout.c");
}
'''
with open(os.path.join(ROOT, "build.rs"), "a", encoding="utf-8", newline="\n") as f:
    f.write(build_fn)
print("[OK] build.rs (+compile_loopout)")

print("done")
