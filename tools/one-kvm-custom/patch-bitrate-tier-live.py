"""命名档位 QP 切换改为热更新，不停管线、不断开 Direct 会话。

新增 PipelineCmd::SetBitrateProfile，同时携带：
- 实际 kbps
- 命名档位（Speed/Balanced/Quality）用于 QP/RC/GOP
DMA worker 收到后直接 reconfigure，不再重启管线。
"""
import os
import sys

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
ROOT = ARGS[0] if ARGS else "/root/Repositories/opensource/One-KVM"


def patch(rel, pairs, marker):
    path = os.path.join(ROOT, rel)
    s = open(path, encoding="utf-8").read()
    if marker in s:
        print(f"[SKIP] {rel}")
        return
    for old, new in pairs:
        n = s.count(old)
        if n != 1:
            sys.exit(f"[FAIL] {rel}: 匹配 {n} 次 -> {old[:100]!r}")
        s = s.replace(old, new, 1)
    open(path, "w", encoding="utf-8", newline="\n").write(s)
    print(f"[OK] {rel}")


patch("src/video/pipeline/shared.rs", [
    (
        "    SetBitrateRaw {\n        kbps: u32,\n    },\n}",
        """    SetBitrateRaw {
        kbps: u32,
    },
    /// 同时更新实际码率和命名画质档位（热更新）
    SetBitrateProfile {
        preset: crate::video::codec::BitratePreset,
        kbps: u32,
        tier: crate::video::codec::BitratePreset,
    },
}""",
    ),
    (
        "            PipelineCmd::SetBitrateRaw { kbps } => (kbps.max(256), state.fps.max(1)),",
        """            PipelineCmd::SetBitrateRaw { kbps } => (kbps.max(256), state.fps.max(1)),
            PipelineCmd::SetBitrateProfile { kbps, tier, .. } => {
                (kbps.max(256), tier.gop_size(state.fps.max(1)))
            }""",
    ),
    (
        "    pub async fn set_bitrate_kbps(&self, bitrate_kbps: u32) -> Result<()> {",
        """    /// 热更新实际码率 + 命名画质档位（不重启管线）。
    pub async fn set_bitrate_profile(
        &self,
        preset: crate::video::codec::BitratePreset,
        kbps: u32,
        tier: crate::video::codec::BitratePreset,
    ) -> Result<()> {
        {
            let mut config = self.config.write().await;
            config.bitrate_preset = preset;
            config.quality_tier = tier;
        }
        self.send_cmd(PipelineCmd::SetBitrateProfile {
            preset,
            kbps: kbps.clamp(256, 100_000),
            tier,
        });
        Ok(())
    }

    pub async fn set_bitrate_kbps(&self, bitrate_kbps: u32) -> Result<()> {""",
    ),
], marker="SetBitrateProfile")

patch("src/video/pipeline/dmabuf.rs", [
    (
        "                PipelineCmd::SetBitrateRaw { kbps } => kbps.max(256),",
        """                PipelineCmd::SetBitrateRaw { kbps } => kbps.max(256),
                PipelineCmd::SetBitrateProfile { preset, kbps, tier } => {
                    config.bitrate_preset = preset;
                    config.quality_tier = tier;
                    kbps.max(256)
                }""",
    ),
], marker="SetBitrateProfile")

patch("src/webrtc/webrtc_streamer.rs", [
    (
        """        if pipeline_running {
            if !tier_changed {
                let pipeline = self.video_pipeline.read().await.clone();
                if let Some(pipeline) = pipeline {
                    match pipeline.set_bitrate_preset(resolved).await {
                        Ok(()) => {
                            let _ = pipeline.request_keyframe().await;
                            info!(\"Applied bitrate preset live: {}\", preset);
                            return Ok(());
                        }
                        Err(error) => {
                            warn!(
                                \"Live bitrate preset failed, restarting pipeline: {}\",
                                error
                            );
                        }
                    }
                }
            }

            info!(\"Restarting video pipeline to apply new bitrate: {}\", preset);
            self.stop_video_pipeline_and_release().await?;

            let has_source = self.capture_device.read().await.is_some();
            if !has_source {
                return Ok(());
            }

            let reconnected = self
                .reconnect_sessions_to_current_pipeline(\"bitrate change\")
                .await?;
            if reconnected > 0 {
                info!(
                    \"Video pipeline restarted with {}, reconnected {} sessions\",
                    preset, reconnected
                );
            }
        } else {
            debug!(
                \"Pipeline not running, bitrate {} will apply on next start\",
                preset
            );
        }""",
        """        if pipeline_running {
            let pipeline = self.video_pipeline.read().await.clone();
            if let Some(pipeline) = pipeline {
                let kbps = resolved.bitrate_kbps();
                if let Err(error) = pipeline
                    .set_bitrate_profile(resolved, kbps, preset)
                    .await
                {
                    warn!(\"Live bitrate profile failed: {}\", error);
                } else {
                    let _ = pipeline.request_keyframe().await;
                    info!(\"Applied bitrate preset live: {} ({} kbps, tier {:?})\", preset, kbps, preset);
                }
            }
        } else {
            debug!(
                \"Pipeline not running, bitrate {} will apply on next start\",
                preset
            );
        }""",
    ),
], marker="set_bitrate_profile")

print("档位热更新补丁完成")
