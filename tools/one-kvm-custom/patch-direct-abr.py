"""直连 H.264 阶段 3：自适应码率。

服务端：
- `PipelineCmd::SetBitrateRaw { kbps }`：绕过预设分档，直接设置编码器码率
  （共享管线 FFmpeg 硬编 / Copy 编码器 / RKMPP DMA 三条路径）
- `SharedVideoPipeline::set_bitrate_kbps()`，经 `VideoOutput` -> stream_manager 暴露
- WebTransport 会话开始时下发当前预设上限：{"t":"maxbitrate","kbps":N}
- 接收客户端 {"t":"bitrate","kbps":N} 并应用

客户端：
- 收到 maxbitrate 后，以它为初始目标
- 每秒统计：丢帧/超时（阶段 2 的 lossFrames）和编码器丢帧；有丢包 -> 降 20%
- 连续 3 秒稳定 -> 升 10%，不超过上限
- 通过控制 datagram 发给服务端

用法：
    python3 tools/one-kvm-custom/patch-direct-abr.py [仓库根目录]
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


# ---- 1) 管线命令 + 应用 ----
patch("src/video/pipeline/shared.rs", [
    (
        """enum PipelineCmd {
    SetBitrate {
        preset: crate::video::codec::BitratePreset,
    },
}""",
        """enum PipelineCmd {
    SetBitrate {
        preset: crate::video::codec::BitratePreset,
    },
    /// 直接码率（kbps），用于直连 ABR
    SetBitrateRaw {
        kbps: u32,
    },
}""",
    ),
    (
        """        match cmd {
            PipelineCmd::SetBitrate { preset } => {
                let bitrate_kbps = preset.bitrate_kbps();
                #[cfg(feature = "rkmpp")]
                if state.ffmpeg_hw_enabled {
                    if let Some(ref mut pipeline) = state.ffmpeg_hw_pipeline {
                        pipeline
                            .reconfigure(bitrate_kbps as i32, preset.gop_size(state.fps) as i32)
                            .map_err(|e| {
                                let detail = if e.is_empty() {
                                    ffmpeg_hw_last_error()
                                } else {
                                    e
                                };
                                AppError::VideoError(format!(
                                    "FFmpeg HW reconfigure failed: {}",
                                    detail
                                ))
                            })?;
                        return Ok(());
                    }
                }

                if let Some(ref mut encoder) = state.encoder {
                    encoder.set_bitrate(bitrate_kbps)?;
                }
            }
        }
        Ok(())""",
        """        let (bitrate_kbps, gop_size) = match cmd {
            PipelineCmd::SetBitrate { preset } => {
                (preset.bitrate_kbps(), preset.gop_size(state.fps))
            }
            PipelineCmd::SetBitrateRaw { kbps } => (kbps.max(256), state.fps.max(1)),
        };

        #[cfg(feature = "rkmpp")]
        if state.ffmpeg_hw_enabled {
            if let Some(ref mut pipeline) = state.ffmpeg_hw_pipeline {
                pipeline
                    .reconfigure(bitrate_kbps as i32, gop_size as i32)
                    .map_err(|e| {
                        let detail = if e.is_empty() {
                            ffmpeg_hw_last_error()
                        } else {
                            e
                        };
                        AppError::VideoError(format!("FFmpeg HW reconfigure failed: {}", detail))
                    })?;
                return Ok(());
            }
        }

        if let Some(ref mut encoder) = state.encoder {
            encoder.set_bitrate(bitrate_kbps)?;
        }
        Ok(())""",
    ),
    (
        """    /// Set bitrate using raw kbps value (converts to appropriate preset)
    pub async fn set_bitrate(&self, bitrate_kbps: u32) -> Result<()> {
        let preset = crate::video::codec::BitratePreset::from_kbps(bitrate_kbps);
        self.set_bitrate_preset(preset).await
    }""",
        """    /// Set bitrate using raw kbps value (converts to appropriate preset)
    pub async fn set_bitrate(&self, bitrate_kbps: u32) -> Result<()> {
        let preset = crate::video::codec::BitratePreset::from_kbps(bitrate_kbps);
        self.set_bitrate_preset(preset).await
    }

    /// Set encoder bitrate directly (kbps), bypassing preset bucketing.
    pub async fn set_bitrate_kbps(&self, bitrate_kbps: u32) -> Result<()> {
        let kbps = bitrate_kbps.clamp(256, 20000);
        self.send_cmd(PipelineCmd::SetBitrateRaw { kbps });
        Ok(())
    }""",
    ),
], marker="SetBitrateRaw")

# ---- 2) DMA 路径 ----
patch("src/video/pipeline/dmabuf.rs", [
    (
        """        while let Ok(command) = commands.try_recv() {
            let PipelineCmd::SetBitrate { preset } = command;
            // Preserve Custom values and preset-specific GOPs across fallback/reopen.
            config.bitrate_preset = preset;
            if let Some(capture) = active.as_mut() {
                match capture.encoder.as_mut().expect("active encoder") {
                    CaptureEncoder::Dma(encoder) => {
                        if let Err(error) =
                            encoder.reconfigure(config.bitrate_kbps(), config.gop_size().max(1))
                        {""",
        """        while let Ok(command) = commands.try_recv() {
            let bitrate_kbps = match command {
                PipelineCmd::SetBitrate { preset } => {
                    // Preserve Custom values and preset-specific GOPs across fallback/reopen.
                    config.bitrate_preset = preset;
                    config.bitrate_kbps()
                }
                PipelineCmd::SetBitrateRaw { kbps } => kbps.max(256),
            };
            if let Some(capture) = active.as_mut() {
                match capture.encoder.as_mut().expect("active encoder") {
                    CaptureEncoder::Dma(encoder) => {
                        if let Err(error) = encoder.reconfigure(bitrate_kbps, config.gop_size().max(1))
                        {""",
    ),
    (
        """                    CaptureEncoder::Copy(encoder) => {
                        pipeline.apply_cmd(encoder, PipelineCmd::SetBitrate { preset })?
                    }""",
        """                    CaptureEncoder::Copy(encoder) => pipeline.apply_cmd(
                        encoder,
                        PipelineCmd::SetBitrateRaw { kbps: bitrate_kbps },
                    )?,""",
    ),
], marker="SetBitrateRaw")

# ---- 3) 对外接口 ----
patch("src/video/traits.rs", [
    (
        "    async fn set_bitrate_preset(&self, preset: BitratePreset) -> Result<()>;",
        "    async fn set_bitrate_preset(&self, preset: BitratePreset) -> Result<()>;\n"
        "    async fn set_bitrate_kbps(&self, kbps: u32) -> Result<()>;",
    ),
], marker="async fn set_bitrate_kbps")

patch("src/webrtc/webrtc_streamer.rs", [
    (
        """    /// Set bitrate using preset""",
        """    /// Set encoder bitrate directly (kbps), used by direct-mode ABR.
    pub async fn set_bitrate_kbps(&self, kbps: u32) -> Result<()> {
        if let Some(ref pipeline) = *self.video_pipeline.read().await {
            pipeline.set_bitrate_kbps(kbps).await
        } else {
            Err(crate::error::AppError::VideoError(
                "video pipeline not running".to_string(),
            ))
        }
    }

    /// Set bitrate using preset""",
    ),
    (
        """    async fn set_bitrate_preset(&self, preset: BitratePreset) -> Result<()> {
        self.set_bitrate_preset(preset).await
    }""",
        """    async fn set_bitrate_preset(&self, preset: BitratePreset) -> Result<()> {
        self.set_bitrate_preset(preset).await
    }

    async fn set_bitrate_kbps(&self, kbps: u32) -> Result<()> {
        self.set_bitrate_kbps(kbps).await
    }""",
    ),
], marker="async fn set_bitrate_kbps")

patch("src/video/stream_manager.rs", [
    (
        """    /// Pipeline start on the shared process clock (microseconds).""",
        """    /// Set the shared encoder bitrate directly (kbps), used by direct-mode ABR.
    pub async fn set_video_bitrate_kbps(&self, kbps: u32) -> Result<()> {
        self.webrtc_streamer.set_bitrate_kbps(kbps).await
    }

    /// Current configured bitrate preset in kbps (upper bound for ABR).
    pub async fn video_bitrate_kbps(&self) -> Option<u32> {
        self.webrtc_streamer
            .get_pipeline_config()
            .await
            .map(|config| config.bitrate_preset.bitrate_kbps())
    }

    /// Pipeline start on the shared process clock (microseconds).""",
    ),
], marker="set_video_bitrate_kbps")

# ---- 4) WebTransport 下发上限 + 应用客户端码率 ----
patch("src/web/wt_video.rs", [
    (
        """    let session_id = SESSION_COUNTER.fetch_add(1, Ordering::Relaxed);
    info!(
        "webtransport: session {session_id} streaming (audio={})",
        audio_rx.is_some()
    );""",
        """    let session_id = SESSION_COUNTER.fetch_add(1, Ordering::Relaxed);
    info!(
        "webtransport: session {session_id} streaming (audio={})",
        audio_rx.is_some()
    );

    // 告知客户端当前编码预设的码率上限（ABR 起点/上限）
    if let Some(max_kbps) = state.stream_manager.video_bitrate_kbps().await {
        let json = serde_json::json!({ "t": "maxbitrate", "kbps": max_kbps }).to_string();
        let mut buffer = vec![MSG_CONTROL];
        buffer.extend_from_slice(json.as_bytes());
        let _ = connection.send_datagram(buffer);
    }""",
    ),
    (
        """                                    "nack" => {""",
        """                                    "bitrate" => {
                                        let kbps = message.kbps.clamp(256, 20000);
                                        info!("webtransport: ABR bitrate -> {kbps} kbps");
                                        if let Err(error) = state
                                            .stream_manager
                                            .set_video_bitrate_kbps(kbps)
                                            .await
                                        {
                                            warn!(
                                                "webtransport: set bitrate {kbps} failed: {error}"
                                            );
                                        }
                                    }
                                    "nack" => {""",
    ),
], marker="maxbitrate")

# ---- 5) 前端 ABR ----
patch("web/src/composables/useH264Direct.ts", [
    (
        """  let nackTimer: number | null = null
  let lastAudioSeq = -1""",
        """  let nackTimer: number | null = null
  let lastAudioSeq = -1

  // 自适应码率（ABR）
  let maxBitrateKbps = 0
  let targetBitrateKbps = 0
  let lossFramesWindow = 0
  let lastLossFrames = 0
  let lastDroppedFrames = 0
  let stableWindows = 0""",
    ),
    (
        """        wtReassembly.delete(seq)
        dropped += 1
        stats.value.dropped = dropped
        needKeyframe = true
        requestKeyframe()""",
        """        wtReassembly.delete(seq)
        dropped += 1
        lossFramesWindow += 1
        stats.value.dropped = dropped
        needKeyframe = true
        requestKeyframe()""",
    ),
    (
        """        if (type === MSG_CONTROL) continue""",
        """        if (type === MSG_CONTROL) {
          try {
            const message = JSON.parse(new TextDecoder().decode(value.subarray(1)))
            if (message?.t === 'maxbitrate' && Number(message.kbps) > 0) {
              maxBitrateKbps = Number(message.kbps)
              if (targetBitrateKbps === 0) targetBitrateKbps = maxBitrateKbps
            }
          } catch {
            /* ignore */
          }
          continue
        }""",
    ),
    (
        """      stats.value.fps = Math.round((framesWindow / seconds) * 10) / 10
      stats.value.kbps = Math.round((bytesWindow * 8) / seconds / 1000)
      bytesWindow = 0
      framesWindow = 0
      windowStart = now""",
        """      stats.value.fps = Math.round((framesWindow / seconds) * 10) / 10
      stats.value.kbps = Math.round((bytesWindow * 8) / seconds / 1000)
      bytesWindow = 0
      framesWindow = 0
      windowStart = now

      // ABR：有丢帧/超时就降 20%，连续 3 秒稳定升 10%
      if (maxBitrateKbps > 0 && targetBitrateKbps > 0) {
        const newLoss = lossFramesWindow - lastLossFrames
        const newDrops = stats.value.dropped - lastDroppedFrames
        lastLossFrames = lossFramesWindow
        lastDroppedFrames = stats.value.dropped

        let next = targetBitrateKbps
        if (newLoss > 0 || newDrops > 0) {
          next = Math.max(300, Math.round(targetBitrateKbps * 0.8))
          stableWindows = 0
        } else {
          stableWindows += 1
          if (stableWindows >= 3) {
            next = Math.min(maxBitrateKbps, Math.round(targetBitrateKbps * 1.1))
            stableWindows = 0
          }
        }
        if (next !== targetBitrateKbps) {
          targetBitrateKbps = next
          sendControl({ t: 'bitrate', kbps: next })
        }
      }""",
    ),
    (
        """    stopNackSweep()
    resetMediaClock()
    lastAudioSeq = -1""",
        """    stopNackSweep()
    resetMediaClock()
    lastAudioSeq = -1
    maxBitrateKbps = 0
    targetBitrateKbps = 0
    lossFramesWindow = 0
    lastLossFrames = 0
    lastDroppedFrames = 0
    stableWindows = 0""",
    ),
], marker="maxBitrateKbps")

print("直连自适应码率（阶段 3）补丁完成")
print("记得：cd web && npm run build；run-docker-build.sh；package-custom-deb.sh")
