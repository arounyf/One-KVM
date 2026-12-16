"""采集层实时帧率统计（capture_fps）。

背景：
- 原来的 UI "实际帧率"在 WebRTC 模式取自浏览器 getStats().framesPerSecond，
  本身是 1 秒平滑值且有 1~2 秒延迟；MJPEG 模式取自客户端发送统计；
  直连 H.264 取自客户端解码统计 —— 三种模式口径不同，且都不是"采集卡真实帧率"。
- 旧定制版靠 ONE_KVM_SKIP_STATIC（跳过重复帧）让数字"变实时"，代价是
  4K 下要在采集线程扫帧，RK3588 实测会卡，且稀疏采样会漏掉小光标变化。

做法：
1. 在 V4L2 出队处计数（共享/拷贝管线 + RKMPP DMA 管线），这个入口覆盖
   USB 采集卡、CSI、MIPI 等所有 Linux 采集设备，与编码器/SoC 无关。
2. SharedVideoPipelineStats 增加 capture_fps，StreamerStats 增加 capture_fps，
   /api/stream/status 一并返回。
3. 前端控制台每秒轮询一次状态，显示服务端采集 fps（实际帧率），
   非 MJPEG 模式额外显示"编码帧率"（原有 fps）。

用法（构建机 6.12 的 /root/Repositories/opensource/One-KVM）：
    python3 tools/one-kvm-custom/patch-capture-fps.py [仓库根目录]
"""
import os
import sys

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
ROOT = ARGS[0] if ARGS else "/root/Repositories/opensource/One-KVM"


def patch(rel, pairs, marker):
    path = os.path.join(ROOT, rel)
    s = open(path, encoding="utf-8").read()
    if marker in s:
        print(f"[SKIP] {rel}（已打过）")
        return
    for old, new in pairs:
        n = s.count(old)
        if n != 1:
            sys.exit(f"[FAIL] {rel}: 匹配 {n} 次（需要 1 次） -> {old[:80]!r}")
        s = s.replace(old, new, 1)
    open(path, "w", encoding="utf-8", newline="\n").write(s)
    print(f"[OK] {rel}")


# ---- 1) 管线统计：增加 capture_fps ----
patch("src/video/pipeline/shared.rs", [
    (
        """pub struct SharedVideoPipelineStats {
    pub current_fps: f32,""",
        """pub struct SharedVideoPipelineStats {
    pub current_fps: f32,
    /// 采集层帧率（V4L2 出队计数，与编码器无关）
    pub capture_fps: f32,""",
    ),
    # 采集循环里的计数窗口
    (
        """                let mut no_subscribers_since: Option<Instant> = None;
                let mut capture_sequence = 0u64;""",
        """                let mut no_subscribers_since: Option<Instant> = None;
                let mut capture_sequence = 0u64;
                let mut capture_frames: u32 = 0;
                let mut capture_fps_start = Instant::now();""",
    ),
    (
        """                while pipeline.running_flag.load(Ordering::Acquire) {
                    let subscriber_count = pipeline.subscriber_count();""",
        """                while pipeline.running_flag.load(Ordering::Acquire) {
                    // 采集帧率窗口：没有帧进来时也会走到这里，帧率能掉到 0
                    let capture_elapsed = capture_fps_start.elapsed();
                    if capture_elapsed >= Duration::from_secs(1) {
                        pipeline.stats.lock().capture_fps =
                            capture_frames as f32 / capture_elapsed.as_secs_f32();
                        capture_frames = 0;
                        capture_fps_start = Instant::now();
                    }

                    let subscriber_count = pipeline.subscriber_count();""",
    ),
    (
        """                    owned.truncate(frame_size);
                    capture_sequence = capture_sequence.wrapping_add(1);""",
        """                    owned.truncate(frame_size);
                    capture_frames += 1;
                    capture_sequence = capture_sequence.wrapping_add(1);""",
    ),
], marker="pub capture_fps: f32")

# ---- 2) RKMPP DMA 管线：同样在采集处计数 ----
patch("src/video/pipeline/dmabuf.rs", [
    (
        """    let mut fps_frames = 0u32;
    let mut fps_start = Instant::now();""",
        """    let mut fps_frames = 0u32;
    let mut capture_frames = 0u32;
    let mut fps_start = Instant::now();""",
    ),
    (
        """            Ok(Ok(frames)) => {
                failures = 0;""",
        """            Ok(Ok(frames)) => {
                failures = 0;
                capture_frames += 1;""",
    ),
    (
        """        if fps_start.elapsed() >= Duration::from_secs(1) {
            pipeline.stats.lock().current_fps =
                fps_frames as f32 / fps_start.elapsed().as_secs_f32();
            fps_frames = 0;
            fps_start = Instant::now();
        }""",
        """        if fps_start.elapsed() >= Duration::from_secs(1) {
            let elapsed_secs = fps_start.elapsed().as_secs_f32();
            let mut stats = pipeline.stats.lock();
            stats.current_fps = fps_frames as f32 / elapsed_secs;
            stats.capture_fps = capture_frames as f32 / elapsed_secs;
            drop(stats);
            fps_frames = 0;
            capture_frames = 0;
            fps_start = Instant::now();
        }""",
    ),
], marker="let mut capture_frames = 0u32;")

# ---- 3) /api/stream/status 增加 capture_fps ----
patch("src/video/streamer.rs", [
    (
        """    /// Current actual FPS
    pub fps: f32,
}""",
        """    /// Current actual FPS（MJPEG 模式即采集帧率）
    pub fps: f32,
    /// 采集层帧率（V4L2 出队计数）
    pub capture_fps: f32,
}""",
    ),
    (
        """            target_fps: config.fps,
            fps,
        }""",
        """            target_fps: config.fps,
            fps,
            capture_fps: fps,
        }""",
    ),
], marker="pub capture_fps: f32")

patch("src/video/stream_manager.rs", [
    (
        """            if let Some(ps) = self.webrtc_streamer.pipeline_stats().await {
                s.fps = ps.current_fps;
            }""",
        """            if let Some(ps) = self.webrtc_streamer.pipeline_stats().await {
                s.fps = ps.current_fps;
                s.capture_fps = ps.capture_fps;
            }""",
    ),
], marker="s.capture_fps = ps.capture_fps")

# ---- 4) 前端 API 类型 ----
patch("web/src/api/index.ts", [
    (
        """      target_fps: number
      fps: number
    }>('/stream/status'),""",
        """      target_fps: number
      fps: number
      capture_fps: number
    }>('/stream/status'),""",
    ),
], marker="capture_fps: number")

# ---- 5) 全局状态：保存采集/编码帧率 ----
patch("web/src/stores/system.ts", [
    (
        """  targetFps: number
  clients: number""",
        """  targetFps: number
  captureFps: number
  encodedFps: number
  clients: number""",
    ),
    (
        """        targetFps: status.target_fps,
        clients: status.clients,""",
        """        targetFps: status.target_fps,
        captureFps: status.capture_fps ?? status.fps ?? 0,
        encodedFps: status.fps ?? 0,
        clients: status.clients,""",
    ),
    (
        """      targetFps: data.video.fps,
      clients: stream.value?.clients ?? 0,""",
        """      targetFps: data.video.fps,
      captureFps: stream.value?.captureFps ?? 0,
      encodedFps: stream.value?.encodedFps ?? 0,
      clients: stream.value?.clients ?? 0,""",
    ),
], marker="captureFps: number")

# ---- 6) 控制台：轮询服务端帧率并显示 ----
patch("web/src/views/ConsoleView.vue", [
    (
        """const backendFps = ref(0)""",
        """const backendFps = ref(0)
// 服务端采集层帧率（V4L2 出队计数，USB/CSI/任意编码器通用）
const serverCaptureFps = ref(0)
const serverEncodedFps = ref(0)
const liveFps = computed(() => (serverCaptureFps.value > 0 ? serverCaptureFps.value : backendFps.value))

let serverFpsTimer: ReturnType<typeof setInterval> | undefined
async function refreshServerFps() {
  try {
    const status = await streamApi.status()
    if (status.state === 'streaming') {
      serverCaptureFps.value = Number(status.capture_fps ?? 0)
      serverEncodedFps.value = Number(status.fps ?? 0)
    } else {
      serverCaptureFps.value = 0
      serverEncodedFps.value = 0
    }
  } catch {
    // 轮询失败保持上一次值，避免界面闪烁
  }
}""",
    ),
    (
        """  return `${resShort} ${formatFpsValue(backendFps.value)}fps`""",
        """  return `${resShort} ${formatFpsValue(liveFps.value)}fps`""",
    ),
    (
        """  const receivedFps = backendFps.value""",
        """  const receivedFps = liveFps.value""",
    ),
    (
        """    { label: t('statusCard.fpsTarget'), value: targetFpsValue },
    { label: t('statusCard.fpsActual'), value: actualFpsValue, status: actualStatus },
  ]""",
        """    { label: t('statusCard.fpsTarget'), value: targetFpsValue },
    { label: t('statusCard.fpsActual'), value: actualFpsValue, status: actualStatus },
  ]

  if (videoMode.value !== 'mjpeg' && serverEncodedFps.value > 0) {
    details.push({ label: t('statusCard.fpsEncode'), value: formatFpsValue(serverEncodedFps.value) })
  }""",
    ),
    (
        """  await systemStore.startStream().catch(() => {})
  const initialStreamStatus = await streamApi.status().catch(() => null)""",
        """  await systemStore.startStream().catch(() => {})
  void refreshServerFps()
  if (serverFpsTimer) clearInterval(serverFpsTimer)
  serverFpsTimer = setInterval(() => { void refreshServerFps() }, 1000)
  const initialStreamStatus = await streamApi.status().catch(() => null)""",
    ),
    (
        """onUnmounted(() => {
  deactivateConsoleView()
""",
        """onUnmounted(() => {
  deactivateConsoleView()

  if (serverFpsTimer) {
    clearInterval(serverFpsTimer)
    serverFpsTimer = undefined
  }
""",
    ),
], marker="serverCaptureFps")

# ---- 7) 文案 ----
patch("web/src/i18n/zh-CN.ts", [
    (
        """    fpsActual: '实际帧率',""",
        """    fpsActual: '实际帧率',
    fpsEncode: '编码帧率',""",
    ),
], marker="fpsEncode: '编码帧率'")

patch("web/src/i18n/en-US.ts", [
    (
        """    fpsActual: 'Actual FPS',""",
        """    fpsActual: 'Actual FPS',
    fpsEncode: 'Encoder FPS',""",
    ),
], marker="fpsEncode: 'Encoder FPS'")

print("capture_fps 补丁完成")
print("记得：cd web && npm run build；然后 bash /root/build-manual.sh；再 bash /root/package-custom-deb.sh")
