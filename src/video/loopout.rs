//! HDMI 环出引擎（C 后端，rockchip GEM + DRM）。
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
