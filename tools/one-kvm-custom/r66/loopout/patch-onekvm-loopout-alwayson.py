#!/usr/bin/env python3
"""环出常驻（二）：没有观众时共享采集管道也要继续出帧。

只保留 `StreamManager::start()` 是不够的——WebRTC 模式下它只同步配置，
真正的采集线程由 `SharedVideoPipeline` 内部循环驱动，而该循环在
`subscriber_count == 0` 时直接 sleep+continue，根本不去读 V4L2。

本补丁：
  1. 打开环出时，无观众也进入采集循环（帧由 CaptureStream 的 next_into
     直接喂给环出引擎），但跳过编码，避免白烧编码器；
  2. `StreamManager::start()` 在环出开启时真正启动共享管道。
"""
import os
import sys

ROOT = next((a for a in sys.argv[1:] if not a.startswith("--")), "/root/Repositories/opensource/One-KVM")


def patch(rel, pairs, marker):
    path = os.path.join(ROOT, rel)
    s = open(path, encoding="utf-8").read()
    if marker and marker in s:
        print(f"[SKIP] {rel}: {marker}")
        return
    for old, new in pairs:
        n = s.count(old)
        if n != 1:
            sys.exit(f"[FAIL] {rel}: 匹配 {n} 次 -> {old[:90]!r}")
        s = s.replace(old, new, 1)
    open(path, "w", encoding="utf-8", newline="\n").write(s)
    print(f"[OK] {rel}")


patch("src/video/pipeline/shared.rs", [
    (
        """                    let subscriber_count = pipeline.subscriber_count();
                    if subscriber_count == 0 {
                        if no_subscribers_since.is_none() {""",
        """                    let subscriber_count = pipeline.subscriber_count();
                    // 环出常驻：没有观众时也要继续采集（帧在 CaptureStream::next_into
                    // 里直接交给环出引擎），只是不进编码。
                    let loopout_only =
                        subscriber_count == 0 && crate::video::loopout::enabled();
                    if subscriber_count == 0 && !loopout_only {
                        if no_subscribers_since.is_none() {""",
    ),
    (
        """                        std::thread::sleep(Duration::from_millis(5));
                        continue;
                    } else if no_subscribers_since.is_some() {
                        trace!("Subscriber connected, resetting grace period timer");
                        no_subscribers_since = None;
                    }""",
        """                        std::thread::sleep(Duration::from_millis(5));
                        continue;
                    }
                    if no_subscribers_since.is_some() {
                        trace!("Subscriber connected, resetting grace period timer");
                        no_subscribers_since = None;
                    }""",
    ),
    (
        """                    // Notify streaming only after the short-frame guard passes.
                    pipeline.notify_state(PipelineStateNotification::streaming(
                        resolution,
                        pixel_format,
                        active_fps,
                    ));
""",
        """                    // Notify streaming only after the short-frame guard passes.
                    pipeline.notify_state(PipelineStateNotification::streaming(
                        resolution,
                        pixel_format,
                        active_fps,
                    ));

                    // 环出常驻：没有观众时这一帧已经喂过环出引擎，归还缓冲后跳过编码。
                    if subscriber_count == 0 {
                        buffer_pool.put(owned);
                        continue;
                    }
""",
    ),
], marker="loopout_only")

patch("src/video/stream_manager.rs", [
    (
        """                self.sync_webrtc_capture_source("before start").await;
            }""",
        """                self.sync_webrtc_capture_source("before start").await;

                if crate::video::loopout::enabled() {
                    if let Err(error) = self
                        .webrtc_streamer
                        .ensure_video_pipeline_for_external()
                        .await
                    {
                        warn!("loop-out: failed to start persistent pipeline: {}", error);
                    }
                }
            }""",
    ),
], marker="failed to start persistent pipeline")

print("done")
