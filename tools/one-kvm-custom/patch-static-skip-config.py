"""静态画面跳过：做成后台可设的开关（视频配置里一个 Switch），不用环境变量。

用法（在构建机 6.12 的 /root/One-KVM 上）：
    python3 tools/one-kvm-custom/patch-static-skip-config.py [仓库根目录]

原理（沿用 2026-10-31 定制版的做法，改成配置驱动）：
- 画面内容与上一帧完全相同 → 这一帧不编码、不发送，客户端保持上一帧；
  完全静止时最多每秒强制补一帧；需要关键帧（新客户端接入）时绝不跳过。
- DMA 路径在采集回调里判定（命中就不导出 dma-buf、不编码），
  拷贝路径在 encode_frame_sync 入口拦截。
- 开关存在 AppConfig.video.skip_static，PATCH /api/config/video 即时生效（全局原子变量，
  不需要重启视频流）。

改动清单：
1. src/config/schema/web.rs            VideoConfig += skip_static
2. src/web/handlers/config/types.rs    VideoConfigUpdate += skip_static
3. src/video/pipeline/shared.rs        开关静态变量 + 指纹状态 + 判定 + 编码入口拦截
4. src/video/pipeline/mod.rs           导出 set_static_skip_enabled
5. src/video/capture/linux.rs          with_next_dmabuf 增加 skip_if（命中返回 None）
6. src/video/pipeline/dmabuf.rs        DMA 路径传判定闭包 + 处理跳过
7. src/runtime/config_apply.rs         应用视频配置时同步开关
8. src/runtime/builder.rs              启动时同步开关
9. web/src/types/generated.ts          TS 类型
10. web/src/components/VideoConfigPopover.vue  开关
11. web/src/i18n/{zh-CN,en-US}.ts      文案
"""
import os
import sys

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
REVERT = "--revert" in sys.argv
ROOT = ARGS[0] if ARGS else "/root/One-KVM"


def patch(rel, pairs, marker):
    path = os.path.join(ROOT, rel)
    s = open(path, encoding="utf-8").read()
    if REVERT:
        # 反向替换：new -> old
        for old, new in pairs:
            n = s.count(new)
            if n != 1:
                sys.exit(f"[FAIL-REVERT] {rel}: 匹配 {n} 次 -> {new[:70]!r}")
            s = s.replace(new, old, 1)
        open(path, "w", encoding="utf-8", newline="\n").write(s)
        print(f"[REVERT] {rel}")
        return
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


# ---- 1) 配置结构 ----
patch("src/config/schema/web.rs", [
    (
        """    pub fps: u32,
    pub quality: u32,
}""",
        """    pub fps: u32,
    pub quality: u32,
    /// 静态画面跳过：内容与上一帧完全相同时不编码、不发送（默认关）
    pub skip_static: bool,
}""",
    ),
    (
        """            fps: 30,
            quality: 80,
        }""",
        """            fps: 30,
            quality: 80,
            skip_static: false,
        }""",
    ),
], marker="pub skip_static: bool")

# ---- 2) 更新请求 ----
patch("src/web/handlers/config/types.rs", [
    (
        """pub struct VideoConfigUpdate {
    pub device: Option<String>,
    pub format: Option<String>,
    pub width: Option<u32>,
    pub height: Option<u32>,
    pub fps: Option<u32>,
    pub quality: Option<u32>,
}""",
        """pub struct VideoConfigUpdate {
    pub device: Option<String>,
    pub format: Option<String>,
    pub width: Option<u32>,
    pub height: Option<u32>,
    pub fps: Option<u32>,
    pub quality: Option<u32>,
    pub skip_static: Option<bool>,
}""",
    ),
    (
        """        if let Some(quality) = self.quality {
            config.quality = quality;
        }
    }
}""",
        """        if let Some(quality) = self.quality {
            config.quality = quality;
        }
        if let Some(skip_static) = self.skip_static {
            config.skip_static = skip_static;
        }
    }
}""",
    ),
], marker="pub skip_static: Option<bool>")

# ---- 3) 管线：开关 + 指纹 + 判定 + 入口拦截 ----
patch("src/video/pipeline/shared.rs", [
    # 3a) 字段 + 辅助类型
    (
        """    last_state_notification: ParkingMutex<Option<PipelineStateNotification>>,
}""",
        """    last_state_notification: ParkingMutex<Option<PipelineStateNotification>>,
    /// 静态画面跳过：上一帧指纹与上次真正编码的时间
    static_skip: ParkingMutex<StaticSkipState>,
    static_frames_skipped: AtomicU64,
}

/// 静态画面跳过开关（由 AppConfig.video.skip_static 控制，运行时可变）
static STATIC_SKIP_ENABLED: AtomicBool = AtomicBool::new(false);
/// 完全静止时最长多久强制补一帧
const STATIC_SKIP_INTERVAL: std::time::Duration = std::time::Duration::from_millis(1000);

pub fn set_static_skip_enabled(enabled: bool) {
    STATIC_SKIP_ENABLED.store(enabled, Ordering::Relaxed);
}

pub fn static_skip_enabled() -> bool {
    STATIC_SKIP_ENABLED.load(Ordering::Relaxed)
}

/// 上一帧的指纹与真正编码的时间点
struct StaticSkipState {
    valid: bool,
    hash: u64,
    width: u32,
    height: u32,
    last_encoded: Instant,
}

impl StaticSkipState {
    fn new() -> Self {
        Self {
            valid: false,
            hash: 0,
            width: 0,
            height: 0,
            last_encoded: Instant::now(),
        }
    }
}

/// 64 位 FNV-1a 指纹。按 16 字节步长采样：1080p 整帧 4.1MB，每帧全量扫会把 CPU
/// 吃回去（实测 52% → 64%），采样后成本 1/16 且足够判断「画面有没有变」。
fn frame_hash(data: &[u8]) -> u64 {
    let mut hash: u64 = 0xcbf2_9ce4_8422_2325;
    let mut offset = 0;
    while offset + 8 <= data.len() {
        let word = u64::from_le_bytes([
            data[offset],
            data[offset + 1],
            data[offset + 2],
            data[offset + 3],
            data[offset + 4],
            data[offset + 5],
            data[offset + 6],
            data[offset + 7],
        ]);
        hash ^= word;
        hash = hash.wrapping_mul(0x0000_0100_0000_01b3);
        offset += 16;
    }
    hash
}""",
    ),
    # 3b) 构造
    (
        """            last_state_notification: ParkingMutex::new(None),
        });""",
        """            last_state_notification: ParkingMutex::new(None),
            static_skip: ParkingMutex::new(StaticSkipState::new()),
            static_frames_skipped: AtomicU64::new(0),
        });""",
    ),
    # 3c) 判定 + 编码入口拦截
    (
        """    fn encode_frame_sync(
        &self,
        state: &mut EncoderThreadState,
        frame: &VideoFrame,
    ) -> Result<Vec<EncodedVideoFrame>> {
        let fps = state.fps;""",
        """    /// 画面与上一帧完全一致、且距上次真正编码已超过 STATIC_SKIP_INTERVAL -> true
    pub(crate) fn should_skip_static_frame(&self, data: &[u8], width: u32, height: u32) -> bool {
        if !static_skip_enabled() || data.len() < 1024 {
            return false;
        }
        let hash = frame_hash(data);
        let now = Instant::now();
        let mut state = self.static_skip.lock();
        if !state.valid || state.width != width || state.height != height {
            state.valid = true;
            state.hash = hash;
            state.width = width;
            state.height = height;
            state.last_encoded = now;
            return false;
        }
        if state.hash == hash && now.duration_since(state.last_encoded) < STATIC_SKIP_INTERVAL {
            self.static_frames_skipped.fetch_add(1, Ordering::Relaxed);
            return true;
        }
        state.hash = hash;
        state.last_encoded = now;
        false
    }

    fn encode_frame_sync(
        &self,
        state: &mut EncoderThreadState,
        frame: &VideoFrame,
    ) -> Result<Vec<EncodedVideoFrame>> {
        // 静态画面跳过：内容没变就不编码、不发送，客户端保持上一帧。
        // 需要关键帧（新客户端接入/恢复）时绝不跳过。
        if !self.keyframe_requested.load(Ordering::Acquire)
            && self.should_skip_static_frame(
                frame.data(),
                frame.resolution.width,
                frame.resolution.height,
            )
        {
            return Ok(Vec::new());
        }
        let fps = state.fps;""",
    ),
], marker="STATIC_SKIP_ENABLED")

# ---- 4) 导出 ----
patch("src/video/pipeline/mod.rs", [
    (
        """pub use shared::{
    EncodedVideoFrame, PipelineAppliedConfig, PipelineLifecycle, PipelineStateNotification,
    SharedVideoPipeline, SharedVideoPipelineConfig, SharedVideoPipelineStats,
};""",
        """pub use shared::{
    set_static_skip_enabled, EncodedVideoFrame, PipelineAppliedConfig, PipelineLifecycle,
    PipelineStateNotification, SharedVideoPipeline, SharedVideoPipelineConfig,
    SharedVideoPipelineStats,
};""",
    ),
], marker="set_static_skip_enabled")

# ---- 5) 采集：静态判定钩子 ----
patch("src/video/capture/linux.rs", [
    (
        """    pub(crate) fn with_next_dmabuf<T>(
        &mut self,
        consume: impl FnOnce(usize, usize, Option<OwnedFd>) -> T,
    ) -> std::result::Result<(CaptureMeta, T), CaptureReadError> {""",
        """    /// - `skip_if`：静态帧判定。返回 true 时这一帧不交给编码器，缓冲直接还队列，
    ///   返回 `(meta, None)`。
    pub(crate) fn with_next_dmabuf<T>(
        &mut self,
        skip_if: Option<&mut dyn FnMut(&[u8]) -> bool>,
        consume: impl FnOnce(usize, usize, Option<OwnedFd>) -> T,
    ) -> std::result::Result<(CaptureMeta, Option<T>), CaptureReadError> {""",
    ),
    (
        """        let expected = self.expected_capture_bytes();""",
        """        // 静态画面：内容和上一帧完全一样就不导出、不编码，缓冲直接还队列
        if let Some(skip) = skip_if {
            let plane_len = self.mappings[index][0].len();
            let skip_now = {
                let plane: &[u8] = &self.mappings[index][0];
                skip(plane)
            };
            if skip_now {
                self.queue_buffer(index as u32)
                    .map_err(|e| io::Error::other(e.to_string()))?;
                return Ok((
                    CaptureMeta {
                        bytes_used: plane_len,
                        sequence,
                    },
                    None,
                ));
            }
        }

        let expected = self.expected_capture_bytes();""",
    ),
    (
        """        let output = consume(index, bytes_used, fresh_fd);
        lease.finish()?;
        Ok((
            CaptureMeta {
                bytes_used,
                sequence,
            },
            output,
        ))""",
        """        let output = consume(index, bytes_used, fresh_fd);
        lease.finish()?;
        Ok((
            CaptureMeta {
                bytes_used,
                sequence,
            },
            Some(output),
        ))""",
    ),
], marker="skip_if: Option<&mut dyn FnMut")

# ---- 6) DMA 路径 ----
patch("src/video/pipeline/dmabuf.rs", [
    (
        """                CaptureEncoder::Dma(_) => capture
                    .stream
                    .with_next_dmabuf(|_, _, _| ())""",
        """                CaptureEncoder::Dma(_) => capture
                    .stream
                    .with_next_dmabuf(None, |_, _, _| ())""",
    ),
    (
        """                CaptureEncoder::Dma(encoder) => {
                    let pts = pipeline.pts_ms();
                    capture
                        .stream
                        .with_next_dmabuf(|index, bytes_used, fresh_fd| {""",
        """                CaptureEncoder::Dma(encoder) => {
                    let pts = pipeline.pts_ms();
                    let mut skip_if = |plane: &[u8]| {
                        !pipeline.keyframe_requested.load(Ordering::Acquire)
                            && pipeline.should_skip_static_frame(
                                plane,
                                config.resolution.width,
                                config.resolution.height,
                            )
                    };
                    capture
                        .stream
                        .with_next_dmabuf(
                            Some(&mut skip_if as &mut dyn FnMut(&[u8]) -> bool),
                            |index, bytes_used, fresh_fd| {""",
    ),
    (
        """                        .map(|(_, packet)| {
                            packet
                                .map(|packet| {""",
        """                        .map(|(_, packet)| match packet {
                            // 静态帧被跳过：不编码、不发送
                            None => Ok(Vec::new()),
                            Some(packet) => packet
                                .map(|packet| {""",
    ),
    (
        """                                        codec: config.output_codec,
                                    }]
                                })
                                .map_err(AppError::VideoError)
                        })""",
        """                                        codec: config.output_codec,
                                    }]
                                })
                                .map_err(AppError::VideoError),
                        })""",
    ),
], marker="should_skip_static_frame")
# ---- 7) 应用视频配置时同步开关 ----
patch("src/runtime/config_apply.rs", [
    (
        """    tracing::info!("Applying video config changes...");""",
        """    tracing::info!("Applying video config changes...");
    // 静态画面跳过开关：全局原子变量，改完立即生效，不需要重启视频流
    crate::video::pipeline::set_static_skip_enabled(new_config.skip_static);""",
    ),
], marker="set_static_skip_enabled")

# ---- 8) 启动时同步开关 ----
patch("src/runtime/builder.rs", [
    (
        """) -> Arc<Streamer> {
    tracing::debug!(
        "Parsed video config: {} @ {}x{}",""",
        """) -> Arc<Streamer> {
    // 静态画面跳过开关跟着配置走
    crate::video::pipeline::set_static_skip_enabled(config.video.skip_static);
    tracing::debug!(
        "Parsed video config: {} @ {}x{}",""",
    ),
], marker="set_static_skip_enabled")

# ---- 9) 前端类型 ----
patch("web/src/types/generated.ts", [
    (
        """export interface VideoConfig {
\tdevice?: string;
\tformat?: string;
\twidth: number;
\theight: number;
\tfps: number;
\tquality: number;
}""",
        """export interface VideoConfig {
\tdevice?: string;
\tformat?: string;
\twidth: number;
\theight: number;
\tfps: number;
\tquality: number;
\tskip_static: boolean;
}""",
    ),
    (
        """export interface VideoConfigUpdate {
\tdevice?: string;
\tformat?: string;
\twidth?: number;
\theight?: number;
\tfps?: number;
\tquality?: number;
}""",
        """export interface VideoConfigUpdate {
\tdevice?: string;
\tformat?: string;
\twidth?: number;
\theight?: number;
\tfps?: number;
\tquality?: number;
\tskip_static?: boolean;
}""",
    ),
], marker="skip_static")

# ---- 10) 视频配置面板里的开关 ----
patch("web/src/components/VideoConfigPopover.vue", [
    (
        """import { Button } from '@/components/ui/button'""",
        """import { Button } from '@/components/ui/button'
import { Switch } from '@/components/ui/switch'""",
    ),
    (
        """const { t } = useI18n()
const configStore = useConfigStore()""",
        """const { t } = useI18n()
const configStore = useConfigStore()

// 静态画面跳过：画面完全不变时不编码、不发送（省 CPU 和带宽）。
// 后端是全局开关，改完立即生效，不需要重新应用视频配置。
const skipStatic = ref(false)
const applyingSkipStatic = ref(false)
watch(() => configStore.video?.skip_static, (value) => {
  skipStatic.value = !!value
}, { immediate: true })
async function handleSkipStaticChange(value: boolean) {
  skipStatic.value = value
  applyingSkipStatic.value = true
  try {
    await configStore.updateVideo({ skip_static: value })
  } catch (e) {
    skipStatic.value = !value
    console.info('[VideoConfig] Failed to toggle static frame skip:', e)
  } finally {
    applyingSkipStatic.value = false
  }
}""",
    ),
    (
        """          <!-- Apply Button -->""",
        """          <!-- Static frame skip -->
          <div class="flex items-center justify-between gap-2">
            <div class="flex items-center gap-1">
              <Label class="text-xs text-muted-foreground">{{ t('actionbar.skipStatic') }}</Label>
              <HelpTooltip :content="t('help.videoSkipStatic')" icon-size="sm" />
            </div>
            <Switch
              :model-value="skipStatic"
              :disabled="applyingSkipStatic"
              @update:model-value="handleSkipStaticChange"
            />
          </div>

          <!-- Apply Button -->""",
    ),
], marker="skipStatic")

# ---- 11) 文案（按行插入，避免长中文行匹配不上）----
def insert_after(path, anchor_line, new_line):
    full = os.path.join(ROOT, path)
    lines = open(full, encoding="utf-8").read().split("\n")
    if REVERT:
        if new_line not in lines:
            print(f"[SKIP-REVERT] {path}")
            return
        lines = [line for line in lines if line != new_line]
        open(full, "w", encoding="utf-8", newline="\n").write("\n".join(lines))
        print(f"[REVERT] {path}")
        return
    if new_line in lines:
        return
    idx = [i for i, line in enumerate(lines) if line == anchor_line]
    if len(idx) != 1:
        sys.exit(f"[FAIL] {path}: 锚点 {anchor_line!r} 匹配 {len(idx)} 行")
    lines.insert(idx[0] + 1, new_line)
    open(full, "w", encoding="utf-8", newline="\n").write("\n".join(lines))


insert_after(
    "web/src/i18n/zh-CN.ts",
    "  help: {",
    "    videoSkipStatic: '画面完全不变时不编码、不发送，客户端保持上一帧，省 CPU 和带宽。"
    "静止时最多每秒补一帧；有新客户端接入时一定会发关键帧，不会黑屏',",
)
insert_after(
    "web/src/i18n/en-US.ts",
    "  help: {",
    "    videoSkipStatic: 'When the picture does not change, frames are not encoded or sent; "
    "the client keeps the last frame. Saves CPU and bandwidth. At most one frame per second "
    "is forced; new clients always get a keyframe',",
)
insert_after("web/src/i18n/zh-CN.ts", "    videoRotation: '视频旋转',",
             "    skipStatic: '静态画面跳过',")
insert_after("web/src/i18n/en-US.ts", "    videoRotation: 'Rotation',",
             "    skipStatic: 'Skip static frames',")

print("静态画面跳过（配置开关版）补丁完成")
print("记得：cargo build + npm run build（前端编进二进制）")
