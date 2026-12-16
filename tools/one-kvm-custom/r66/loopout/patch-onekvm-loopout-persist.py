#!/usr/bin/env python3
"""环出常驻：没有远程观众时也保持采集；开机/开启时自动启动。"""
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


patch("src/webrtc/webrtc_streamer.rs", [
    (
        "    fn should_stop_pipeline(session_count: usize, subscriber_count: usize) -> bool {\n        session_count == 0 && subscriber_count == 0\n    }",
        "    fn should_stop_pipeline(session_count: usize, subscriber_count: usize) -> bool {\n        if crate::video::loopout::enabled() {\n            // 环出需要持续采集，即使没有远程观众\n            return false;\n        }\n        session_count == 0 && subscriber_count == 0\n    }",
    ),
], marker="loopout::enabled()")

patch("src/runtime/builder.rs", [
    (
        "        let state = AppState::new(\n",
        """        if config.video.loop_out_enabled {
            let sm = stream_manager.clone();
            tokio::spawn(async move {
                for _ in 0..30u32 {
                    match sm.start().await {
                        Ok(()) => {
                            tracing::info!("loop-out: capture started at boot");
                            break;
                        }
                        Err(error) => {
                            tracing::debug!("loop-out: capture start retry: {}", error);
                            tokio::time::sleep(std::time::Duration::from_secs(2)).await;
                        }
                    }
                }
            });
        }

        let state = AppState::new(
""",
    ),
], marker="loop-out: capture started at boot")

patch("src/web/handlers/config/video.rs", [
    (
        "    crate::video::loopout::set_enabled(new_video_config.loop_out_enabled);\n",
        """    crate::video::loopout::set_enabled(new_video_config.loop_out_enabled);
    if new_video_config.loop_out_enabled {
        if let Err(error) = state.stream_manager.start().await {
            tracing::warn!("loop-out: failed to start capture: {}", error);
        }
    }
""",
    ),
], marker="loop-out: failed to start capture")

print("done")
