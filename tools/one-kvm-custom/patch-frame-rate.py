"""帧率修复：恢复 0.2.9 被「帧队列深度=1」砍掉的帧率。

用法（在构建机 6.12 的 /root/One-KVM 上）：
    python3 tools/patch-frame-rate.py [仓库根目录]

两处改动：

1) src/video/pipeline/shared.rs
   订阅者通道容量写死 1（mpsc::channel(1)）。采集线程每帧先 try_reserve_owned()，
   失败就把这一帧丢掉（dmabuf.rs: reservations 为空 → 只 dqbuf/qbuf，不编码）。
   消费端稍有抖动就恰好丢一半：1080p30 实测只有 15.5fps。
   改成可调 ONE_KVM_FRAME_QUEUE（默认 3）：15.5 → 29.8fps。

2) src/video/capture/linux.rs
   DMA 路径每帧都 EXPBUF 重新导出 dma-buf 再让 MPP import 一次。
   改成「打开时导出一次、每帧只 dup」：1080p60 实测 41.9 → 59.7fps、CPU 76.8% → 44.4%。
   回退开关 ONE_KVM_DMABUF_REUSE=0。
   注意：缓存必须在 BufferReturn lease 创建之前取，否则和 lease 里的 &self 借用冲突。
"""
import os
import sys

ROOT = sys.argv[1] if len(sys.argv) > 1 else "/root/One-KVM"


def patch(rel, pairs, marker):
    path = os.path.join(ROOT, rel)
    s = open(path, encoding="utf-8").read()
    if marker in s:
        print(f"[SKIP] {rel}（已打过）")
        return
    for old, new in pairs:
        n = s.count(old)
        if n != 1:
            sys.exit(f"[FAIL] {rel}: 匹配 {n} 次（需要 1 次） -> {old[:70]!r}")
        s = s.replace(old, new, 1)
    open(path, "w", encoding="utf-8", newline="\n").write(s)
    print(f"[OK] {rel}")


# ---- 1) 订阅者帧队列深度 ----
patch("src/video/pipeline/shared.rs", [
    (
        """    pub fn subscribe(&self) -> EncodedVideoFrameReceiver {
        let (tx, rx) = mpsc::channel(1);""",
        """    pub fn subscribe(&self) -> EncodedVideoFrameReceiver {
        // 帧队列深度。上游写死 1：消费端（WebRTC 发送）稍有抖动，采集线程的
        // try_reserve_owned() 就失败，整帧被丢弃且不编码 —— 帧率恰好减半
        // （1080p30 实测 15.5fps）。默认 3 可恢复到 29.8fps，可用
        // ONE_KVM_FRAME_QUEUE 覆盖（1–8）。
        let depth = std::env::var("ONE_KVM_FRAME_QUEUE")
            .ok()
            .and_then(|v| v.parse::<usize>().ok())
            .map(|v| v.clamp(1, 8))
            .unwrap_or(3);
        let (tx, rx) = mpsc::channel(depth);""",
    ),
], marker="ONE_KVM_FRAME_QUEUE")


# ---- 2) dma-buf 导出复用 ----
patch("src/video/capture/linux.rs", [
    # 2a) 结构体加缓存字段
    (
        """    #[cfg(feature = "rkmpp")]
    dma_layout_bytes: Option<usize>,
}""",
        """    #[cfg(feature = "rkmpp")]
    dma_layout_bytes: Option<usize>,
    /// dma-buf 导出复用：打开时导出一次，之后每帧只 dup（见 with_next_dmabuf）
    #[cfg(feature = "rkmpp")]
    dmabuf_cache: Option<Vec<OwnedFd>>,
}""",
    ),
    # 2b) 构造时置空
    (
        """            #[cfg(feature = "rkmpp")]
            dma_layout_bytes,
        };""",
        """            #[cfg(feature = "rkmpp")]
            dma_layout_bytes,
            #[cfg(feature = "rkmpp")]
            dmabuf_cache: None,
        };""",
    ),
    # 2c) lease 创建前先取缓存 fd（lease 的闭包借用了 &self，之后不能再 &mut self）
    #     锚点带上 compressed 那行，避免命中 next_into（拷贝路径）里的另一个 BufferReturn
    (
        """        let compressed = self.format == PixelFormat::Mjpeg;
        let lease = BufferReturn(Some(|| {""",
        """        // dma-buf 导出复用：打开时导出一次，之后每帧只 dup，省掉每帧一次 EXPBUF
        // 和 MPP 重新 import（1080p60 实测 41.9 → 59.7fps、CPU 76.8% → 44.4%）。
        // 老 BSP 若出现花屏/画面异常，设 ONE_KVM_DMABUF_REUSE=0 回到每帧重新导出。
        // 必须在 lease 创建前取：lease 的闭包按 &self 借用，之后不能再改 self。
        if !native_hdmi && dmabuf_reuse_enabled() && self.dmabuf_cache.is_none() {
            let mut fds = Vec::with_capacity(self.mappings.len());
            let mut failed = false;
            for plane_index in 0..self.mappings.len() {
                match ioctl::expbuf(
                    &self.fd,
                    self.queue,
                    plane_index,
                    0,
                    ioctl::ExpbufFlags::CLOEXEC | ioctl::ExpbufFlags::RDWR,
                ) {
                    Ok(fd) => fds.push(fd),
                    Err(_) => {
                        // 导出不了就走每帧重新导出的老路，不影响出画面
                        failed = true;
                        break;
                    }
                }
            }
            if !failed && fds.len() == self.mappings.len() {
                self.dmabuf_cache = Some(fds);
            }
        }
        let cached_fd = self
            .dmabuf_cache
            .as_ref()
            .and_then(|fds| fds.get(index))
            .and_then(|fd| fd.try_clone().ok());
        let compressed = self.format == PixelFormat::Mjpeg;
        let lease = BufferReturn(Some(|| {""",
    ),
    # 2d) 有缓存就用缓存的（dup 失败时 cached_fd 为 None，自然回落到每帧 EXPBUF）
    (
        """        let fresh_fd = if !native_hdmi {
            Some(
                ioctl::expbuf(""",
        """        let fresh_fd = if let Some(fd) = cached_fd {
            Some(fd)
        } else if !native_hdmi {
            Some(
                ioctl::expbuf(""",
    ),
], marker="dmabuf_reuse_enabled")

# 2e) 开关函数：追加到文件末尾
path = os.path.join(ROOT, "src/video/capture/linux.rs")
s = open(path, encoding="utf-8").read()
if "fn dmabuf_reuse_enabled" not in s:
    s += """
#[cfg(feature = "rkmpp")]
fn dmabuf_reuse_enabled() -> bool {
    use std::sync::OnceLock;
    static ENABLED: OnceLock<bool> = OnceLock::new();
    *ENABLED.get_or_init(|| std::env::var("ONE_KVM_DMABUF_REUSE").as_deref() != Ok("0"))
}
"""
    open(path, "w", encoding="utf-8", newline="\n").write(s)
    print("[OK] src/video/capture/linux.rs (+dmabuf_reuse_enabled)")

print("帧率修复补丁完成")
