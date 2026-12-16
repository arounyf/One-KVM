"""码率预设修复：实时生效、状态同步、Direct 会话跟随。

问题：
1. 首页 `selectedBitratePreset` 永远初始化为 Balanced，从不读取已保存配置，
   刷新/重开后显示错误。
2. WebRTC 设置预设会“停管线 + 重连所有会话”，观感像断流；Direct 会话更不会
   收到新的 maxbitrate。
3. Direct 的 WT 会话只在建立时读一次 max bitrate，运行中修改预设不生效。

修复：
- 后端 set_bitrate_preset 直接对运行中的共享管线下发 SetBitrate，不重启/断流。
- WT 会话每秒轮询一次配置码率，变化时给客户端发 maxbitrate 控制并恢复编码码率。
- 前端从 configStore 同步预设；按钮显示 1/4/8 Mbps；失败弹 toast。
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
            sys.exit(f"[FAIL] {rel}: 匹配 {n} 次 -> {old[:90]!r}")
        s = s.replace(old, new, 1)
    open(path, "w", encoding="utf-8", newline="\n").write(s)
    print(f"[OK] {rel}")


patch("src/webrtc/webrtc_streamer.rs", [
    (
        """        if pipeline_running {
            info!("Restarting video pipeline to apply new bitrate: {}", preset);

            self.stop_video_pipeline_and_release().await?;

            let has_source = self.capture_device.read().await.is_some();
            if !has_source {
                return Ok(());
            }

            let reconnected = self
                .reconnect_sessions_to_current_pipeline("bitrate change")
                .await?;
            if reconnected > 0 {
                info!(
                    "Video pipeline restarted with {}, reconnected {} sessions",
                    preset, reconnected
                );
            }
        } else {""",
        """        if pipeline_running {
            let pipeline = self.video_pipeline.read().await.clone();
            if let Some(pipeline) = pipeline {
                match pipeline.set_bitrate_preset(preset).await {
                    Ok(()) => {
                        let _ = pipeline.request_keyframe().await;
                        info!("Applied bitrate preset live: {}", preset);
                        return Ok(());
                    }
                    Err(error) => {
                        warn!(
                            "Live bitrate preset failed, restarting pipeline: {}",
                            error
                        );
                    }
                }
            }

            info!("Restarting video pipeline to apply new bitrate: {}", preset);
            self.stop_video_pipeline_and_release().await?;

            let has_source = self.capture_device.read().await.is_some();
            if !has_source {
                return Ok(());
            }

            let reconnected = self
                .reconnect_sessions_to_current_pipeline("bitrate change")
                .await?;
            if reconnected > 0 {
                info!(
                    "Video pipeline restarted with {}, reconnected {} sessions",
                    preset, reconnected
                );
            }
        } else {""",
    ),
], marker="Applied bitrate preset live")

patch("src/web/wt_video.rs", [
    (
        """    let paced_kbps = Arc::new(AtomicU32::new(initial_kbps));
    let pacing_active = Arc::new(AtomicBool::new(false));""",
        """    let paced_kbps = Arc::new(AtomicU32::new(initial_kbps));
    let mut last_max_kbps = initial_kbps;
    let mut bitrate_tick = tokio::time::interval(Duration::from_secs(1));
    let pacing_active = Arc::new(AtomicBool::new(false));""",
    ),
    (
        """    loop {
        tokio::select! {
            datagram = connection.receive_datagram() => {""",
        """    loop {
        tokio::select! {
            _ = bitrate_tick.tick() => {
                if let Some(max_kbps) = state.stream_manager.video_bitrate_kbps().await {
                    if max_kbps != last_max_kbps {
                        last_max_kbps = max_kbps;
                        let json = serde_json::json!({ "t": "maxbitrate", "kbps": max_kbps })
                            .to_string();
                        let mut buffer = vec![MSG_CONTROL];
                        buffer.extend_from_slice(json.as_bytes());
                        let _ = connection.send_datagram(buffer);
                        paced_kbps.store(max_kbps.max(300), Ordering::Relaxed);
                        if let Err(error) = state
                            .stream_manager
                            .set_video_bitrate_kbps(max_kbps)
                            .await
                        {
                            debug!(
                                "webtransport: apply preset max bitrate {max_kbps} failed: {error}"
                            );
                        }
                        info!("webtransport: preset max bitrate -> {max_kbps} kbps");
                    }
                }
            }
            datagram = connection.receive_datagram() => {""",
    ),
], marker="preset max bitrate")

patch("web/src/composables/useH264Direct.ts", [
    (
        """            if (message?.t === 'maxbitrate' && Number(message.kbps) > 0) {
              maxBitrateKbps = Number(message.kbps)
              if (targetBitrateKbps === 0) targetBitrateKbps = maxBitrateKbps
            }""",
        """            if (message?.t === 'maxbitrate' && Number(message.kbps) > 0) {
              maxBitrateKbps = Number(message.kbps)
              if (targetBitrateKbps === 0 || targetBitrateKbps > maxBitrateKbps) {
                targetBitrateKbps = maxBitrateKbps
              }
            }""",
    ),
], marker="targetBitrateKbps > maxBitrateKbps")

patch("web/src/components/VideoConfigPopover.vue", [
    (
        """const selectedBitratePreset = ref<'Speed' | 'Balanced' | 'Quality'>('Balanced')""",
        """const selectedBitratePreset = ref<'Speed' | 'Balanced' | 'Quality'>('Balanced')
watch(
  () => configStore.stream?.bitrate_preset,
  preset => {
    if (preset && preset.type !== 'Custom') {
      selectedBitratePreset.value = preset.type
    }
  },
  { immediate: true },
)""",
    ),
    (
        """  } catch (e) {
    console.info('[VideoConfig] Failed to apply bitrate preset:', e)
  } finally {""",
        """  } catch (e) {
    console.info('[VideoConfig] Failed to apply bitrate preset:', e)
    toast.error(t('actionbar.bitrateApplyFailed'))
  } finally {""",
    ),
    (
        """                <span class="text-[10px] font-medium">{{ t('actionbar.bitrateSpeed') }}</span>""",
        """                <span class="text-[10px] font-medium">{{ t('actionbar.bitrateSpeed') }}</span>
                <span class="text-[9px] text-muted-foreground">1 Mbps</span>""",
    ),
    (
        """                <span class="text-[10px] font-medium">{{ t('actionbar.bitrateBalanced') }}</span>""",
        """                <span class="text-[10px] font-medium">{{ t('actionbar.bitrateBalanced') }}</span>
                <span class="text-[9px] text-muted-foreground">4 Mbps</span>""",
    ),
    (
        """                <span class="text-[10px] font-medium">{{ t('actionbar.bitrateQuality') }}</span>""",
        """                <span class="text-[10px] font-medium">{{ t('actionbar.bitrateQuality') }}</span>
                <span class="text-[9px] text-muted-foreground">8 Mbps</span>""",
    ),
], marker="bitrateApplyFailed")

patch("web/src/i18n/zh-CN.ts", [
    ("    bitrateQuality: '质量优先',", "    bitrateQuality: '质量优先',\n    bitrateApplyFailed: '码率设置失败',"),
], marker="bitrateApplyFailed")
patch("web/src/i18n/en-US.ts", [
    ("    bitrateQuality: 'Quality',", "    bitrateQuality: 'Quality',\n    bitrateApplyFailed: 'Failed to apply bitrate',"),
], marker="bitrateApplyFailed")

print("码率预设实时生效补丁完成")
