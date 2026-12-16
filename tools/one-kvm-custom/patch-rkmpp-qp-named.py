"""QP/RC 预设按“命名档位”而不是按实际 kbps 归类。

自定义码率可能让 Speed=3000、Balanced=6000，两者都落在同一码率区间，
导致 QP 相同。现在 pipeline 保存 quality_tier（Speed/Balanced/Quality），
编码器用它决定 QP/RC/GOP；实际码率仍用自定义 kbps。

档位切换（Speed↔Balanced/Quality）会重启管线；同一档位只改 kbps 仍热更新。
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
        "    /// Target FPS\n    pub fps: u32,",
        "    /// Named quality tier (Speed/Balanced/Quality) for QP/RC/GOP\n    pub quality_tier: crate::video::codec::BitratePreset,\n    /// Target FPS\n    pub fps: u32,",
    ),
    (
        "            bitrate_preset: crate::video::codec::BitratePreset::Balanced,\n            fps: 30,",
        "            bitrate_preset: crate::video::codec::BitratePreset::Balanced,\n            quality_tier: crate::video::codec::BitratePreset::Balanced,\n            fps: 30,",
    ),
    (
        "    pub fn gop_size(&self) -> u32 {\n        self.bitrate_preset.gop_size(self.fps)\n    }",
        "    pub fn gop_size(&self) -> u32 {\n        self.quality_tier.gop_size(self.fps)\n    }",
    ),
    (
        "            output_codec: VideoEncoderType::H264,\n            bitrate_preset: preset,\n            ..Default::default()",
        "            output_codec: VideoEncoderType::H264,\n            bitrate_preset: preset,\n            quality_tier: preset,\n            ..Default::default()",
    ),
    (
        "            output_codec: VideoEncoderType::H265,\n            bitrate_preset: preset,\n            ..Default::default()",
        "            output_codec: VideoEncoderType::H265,\n            bitrate_preset: preset,\n            quality_tier: preset,\n            ..Default::default()",
    ),
    (
        "            output_codec: VideoEncoderType::VP8,\n            bitrate_preset: preset,\n            ..Default::default()",
        "            output_codec: VideoEncoderType::VP8,\n            bitrate_preset: preset,\n            quality_tier: preset,\n            ..Default::default()",
    ),
    (
        "            output_codec: VideoEncoderType::VP9,\n            bitrate_preset: preset,\n            ..Default::default()",
        "            output_codec: VideoEncoderType::VP9,\n            bitrate_preset: preset,\n            quality_tier: preset,\n            ..Default::default()",
    ),
], marker="quality_tier")

patch("src/webrtc/webrtc_streamer.rs", [
    (
        "                bitrate_preset: config.bitrate_profiles.resolve(config.bitrate_preset),\n                fps: config.fps,",
        "                bitrate_preset: config.bitrate_profiles.resolve(config.bitrate_preset),\n                quality_tier: config.bitrate_preset,\n                fps: config.fps,",
    ),
    (
        "        // Check if preset actually changed\n        let current_preset = self.config.read().await.bitrate_preset;\n        if current_preset == preset {\n            trace!(\"Bitrate preset unchanged: {}\", preset);\n            return Ok(());\n        }\n\n        // Update config",
        "        // Named tier change requires a fresh encoder; kbps-only change is live.\n        let current_preset = self.config.read().await.bitrate_preset;\n        let tier_changed = current_preset != preset;\n\n        // Update config",
    ),
    (
        "        if pipeline_running {\n            let pipeline = self.video_pipeline.read().await.clone();\n            if let Some(pipeline) = pipeline {\n                match pipeline.set_bitrate_preset(resolved).await {",
        "        if pipeline_running && !tier_changed {\n            let pipeline = self.video_pipeline.read().await.clone();\n            if let Some(pipeline) = pipeline {\n                match pipeline.set_bitrate_preset(resolved).await {",
    ),
], marker="quality_tier")

patch("src/video/pipeline/dmabuf.rs", [
    (
        "            rc_mode: BitratePreset::quality_tier(config.bitrate_kbps()).rc_mode_code(),\n            qp_init: BitratePreset::quality_tier(config.bitrate_kbps()).qp_profile().0,\n            qp_min: BitratePreset::quality_tier(config.bitrate_kbps()).qp_profile().1,\n            qp_max: BitratePreset::quality_tier(config.bitrate_kbps()).qp_profile().2,",
        "            rc_mode: config.quality_tier.rc_mode_code(),\n            qp_init: config.quality_tier.qp_profile().0,\n            qp_min: config.quality_tier.qp_profile().1,\n            qp_max: config.quality_tier.qp_profile().2,",
    ),
    (
        "                        let tier = BitratePreset::quality_tier(bitrate_kbps);\n                        let (qp_init, qp_min, qp_max) = tier.qp_profile();",
        "                        let tier = config.quality_tier;\n                        let (qp_init, qp_min, qp_max) = tier.qp_profile();",
    ),
], marker="config.quality_tier.rc_mode_code")

print("命名档位 QP 预设补丁完成")
