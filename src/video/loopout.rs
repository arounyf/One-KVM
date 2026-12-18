//! HDMI 环出引擎（C 后端，rockchip GEM + DRM）。
//!
//! 开关状态由配置层写入 [`set_enabled`]；采集流打开时如果开启，
//! 就初始化引擎，并在每帧交给编码前调用 [`LoopOut::submit`]
//! （拷贝模式）或 [`LoopOut::submit_index`]（零拷贝：采集缓冲本身就是 GEM）。
//!
//! C 引擎同一时刻只允许一个实例；每个实例带 generation，Drop 时只关闭
//! 自己创建的那个实例，避免采集流重开时的旧/新实例互相误关。
use std::ffi::CStr;
use std::os::fd::{FromRawFd, OwnedFd};
use std::os::raw::{c_char, c_int};
use std::sync::atomic::{AtomicBool, Ordering};

extern "C" {
    fn loopout_init(w: c_int, h: c_int, stride: c_int, size: c_int, fourcc: u32) -> c_int;
    fn loopout_init_dmabuf(
        w: c_int,
        h: c_int,
        stride: c_int,
        size: c_int,
        fourcc: u32,
        nbuf: c_int,
        fds_out: *mut c_int,
    ) -> c_int;
    fn loopout_submit(frame: *const u8) -> c_int;
    fn loopout_submit_index(index: c_int) -> c_int;
    fn loopout_buffer_ptr(index: c_int) -> *const u8;
    fn loopout_buffer_size() -> c_int;
    fn loopout_generation() -> u64;
    fn loopout_close_generation(gen: u64);
    fn loopout_close();
    fn loopout_last_error() -> *const c_char;
}

static ENABLED: AtomicBool = AtomicBool::new(false);

pub fn set_enabled(enabled: bool) {
    ENABLED.store(enabled, Ordering::Relaxed);
}

pub fn enabled() -> bool {
    ENABLED.load(Ordering::Relaxed)
}

/// 当前硬件是否有 HDMI 输出（DRM card0 上存在 HDMI connector）。
/// 没有 HDMI OUT 的机型（如 OEC）应隐藏「HDMI 环出」开关并跳过环出初始化。
#[cfg(target_os = "linux")]
pub fn output_supported() -> bool {
    output_supported_at(
        std::path::Path::new("/sys/class/drm"),
        std::path::Path::new("/dev/dri/card0"),
    )
}

#[cfg(target_os = "linux")]
fn output_supported_at(drm_sysfs: &std::path::Path, card_dev: &std::path::Path) -> bool {
    if !card_dev.exists() {
        return false;
    }
    let Ok(entries) = std::fs::read_dir(drm_sysfs) else {
        return false;
    };
    entries.flatten().any(|entry| {
        let name = entry.file_name();
        let name = name.to_string_lossy();
        name.starts_with("card0-HDMI")
    })
}

#[cfg(not(target_os = "linux"))]
pub fn output_supported() -> bool {
    false
}

/// 最近一次 C 引擎初始化失败的原因（用于日志）。
pub fn last_error() -> String {
    unsafe {
        let ptr = loopout_last_error();
        if ptr.is_null() {
            return "unknown error".to_string();
        }
        CStr::from_ptr(ptr).to_string_lossy().into_owned()
    }
}

pub struct LoopOut {
    zero_copy: bool,
    generation: u64,
}

impl LoopOut {
    /// 打开 HDMI OUT 的 DRM 显示并分配 GEM 扫描缓冲（拷贝模式）。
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
        if rc == 0 {
            let generation = unsafe { loopout_generation() };
            Some(Self {
                zero_copy: false,
                generation,
            })
        } else {
            None
        }
    }

    /// 零拷贝模式：分配 nbuf 个 GEM 缓冲并导出 dmabuf fd 给 V4L2 采集。
    /// 成功返回引擎和与缓冲下标一一对应的 dmabuf fd。
    pub fn start_dmabuf(
        w: u32,
        h: u32,
        stride: u32,
        size: u32,
        fourcc: u32,
        nbuf: u32,
    ) -> Option<(Self, Vec<OwnedFd>)> {
        if w == 0 || h == 0 || stride == 0 || size == 0 || nbuf == 0 || nbuf > 16 {
            return None;
        }
        let mut fds = vec![-1 as c_int; nbuf as usize];
        let rc = unsafe {
            loopout_init_dmabuf(
                w as c_int,
                h as c_int,
                stride as c_int,
                size as c_int,
                fourcc,
                nbuf as c_int,
                fds.as_mut_ptr(),
            )
        };
        if rc != 0 {
            return None;
        }
        let generation = unsafe { loopout_generation() };
        let mut owned = Vec::with_capacity(nbuf as usize);
        for fd in fds {
            if fd < 0 {
                // 理论上不会发生；只关闭本次刚创建的引擎，不碰其它实例
                drop(owned);
                unsafe { loopout_close_generation(generation) };
                return None;
            }
            owned.push(unsafe { OwnedFd::from_raw_fd(fd) });
        }
        Some((
            Self {
                zero_copy: true,
                generation,
            },
            owned,
        ))
    }

    pub fn is_zero_copy(&self) -> bool {
        self.zero_copy
    }

    /// 拷贝模式：把采集帧 memcpy 进 GEM 扫描缓冲后翻页。
    pub fn submit(&self, frame: &[u8]) {
        if self.zero_copy || frame.is_empty() {
            return;
        }
        unsafe {
            loopout_submit(frame.as_ptr());
        }
    }

    /// 零拷贝模式：采集已经直接写进 index 对应的 GEM，只需原子翻页。
    pub fn submit_index(&self, index: usize) {
        if !self.zero_copy {
            return;
        }
        unsafe {
            loopout_submit_index(index as c_int);
        }
    }

    /// 零拷贝模式下取 GEM 缓冲在用户态的只读视图（由 C 引擎 mmap 并持有，
    /// 生命周期跟随 LoopOut）。
    pub fn buffer_view(&self, index: usize) -> Option<&'static [u8]> {
        if !self.zero_copy {
            return None;
        }
        let len = unsafe { loopout_buffer_size() };
        if len <= 0 {
            return None;
        }
        let ptr = unsafe { loopout_buffer_ptr(index as c_int) };
        if ptr.is_null() {
            return None;
        }
        Some(unsafe { std::slice::from_raw_parts(ptr, len as usize) })
    }
}

impl Drop for LoopOut {
    fn drop(&mut self) {
        unsafe { loopout_close_generation(self.generation) };
    }
}
