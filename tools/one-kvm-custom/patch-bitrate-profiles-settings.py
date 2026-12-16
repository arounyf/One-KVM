"""设置页自定义三档码率（kbps），首页预设使用自定义值。

- StreamConfig 增加 bitrate_profiles（speed/balanced/quality kbps）
- WebRtcStreamer 用 profiles 把命名预设解析成 Custom(kbps) 下发
- 设置页「视频编码器」卡片增加三个输入
- 首页按钮显示实际配置的码率

画质 QP 暂不在这里：RKMPP 的 CBR 下 QP 不是固定值，单独做。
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


# ---------- 1. schema ----------
patch("src/config/schema/stream.rs", [
    (
        "#[derive(Debug, Clone, Serialize, Deserialize)]\n#[serde(default)]\npub struct StreamConfig {",
        """#[derive(Debug, Clone, Copy, Serialize, Deserialize)]
#[serde(default)]
pub struct BitrateProfiles {
    pub speed_kbps: u32,
    pub balanced_kbps: u32,
    pub quality_kbps: u32,
}

impl Default for BitrateProfiles {
    fn default() -> Self {
        Self {
            speed_kbps: 1000,
            balanced_kbps: 4000,
            quality_kbps: 8000,
        }
    }
}

impl BitrateProfiles {
    /// 把命名预设解析成实际 kbps 的 Custom 预设。
    pub fn resolve(&self, preset: BitratePreset) -> BitratePreset {
        match preset {
            BitratePreset::Speed => BitratePreset::Custom(self.speed_kbps.max(256)),
            BitratePreset::Balanced => BitratePreset::Custom(self.balanced_kbps.max(256)),
            BitratePreset::Quality => BitratePreset::Custom(self.quality_kbps.max(256)),
            BitratePreset::Custom(kbps) => BitratePreset::Custom(kbps.max(256)),
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct StreamConfig {""",
    ),
    (
        "    pub bitrate_preset: BitratePreset,\n    pub stun_server: Option<String>,",
        "    pub bitrate_preset: BitratePreset,\n    pub bitrate_profiles: BitrateProfiles,\n    pub stun_server: Option<String>,",
    ),
    (
        "            bitrate_preset: BitratePreset::Balanced,\n            stun_server: None,",
        "            bitrate_preset: BitratePreset::Balanced,\n            bitrate_profiles: BitrateProfiles::default(),\n            stun_server: None,",
    ),
], marker="pub struct BitrateProfiles")

# ---------- 2. config API types ----------
patch("src/web/handlers/config/types.rs", [
    (
        "    pub bitrate_preset: BitratePreset,\n    /// Whether public ICE servers are available",
        "    pub bitrate_preset: BitratePreset,\n    pub bitrate_profiles: crate::config::schema::stream::BitrateProfiles,\n    /// Whether public ICE servers are available",
    ),
    (
        "            bitrate_preset: config.bitrate_preset,\n            has_public_ice_servers",
        "            bitrate_preset: config.bitrate_preset,\n            bitrate_profiles: config.bitrate_profiles,\n            has_public_ice_servers",
    ),
    (
        "    pub bitrate_preset: Option<BitratePreset>,\n    /// STUN server URL",
        "    pub bitrate_preset: Option<BitratePreset>,\n    pub bitrate_profiles: Option<crate::config::schema::stream::BitrateProfiles>,\n    /// STUN server URL",
    ),
    (
        "        if let Some(preset) = self.bitrate_preset {\n            config.bitrate_preset = preset;\n        }",
        "        if let Some(preset) = self.bitrate_preset {\n            config.bitrate_preset = preset;\n        }\n        if let Some(profiles) = self.bitrate_profiles {\n            config.bitrate_profiles = profiles;\n        }",
    ),
], marker="bitrate_profiles")

# ---------- 3. streamer config ----------
patch("src/webrtc/webrtc_streamer.rs", [
    (
        "    pub bitrate_preset: BitratePreset,\n    pub fps: u32,",
        "    pub bitrate_preset: BitratePreset,\n    pub bitrate_profiles: crate::config::schema::stream::BitrateProfiles,\n    pub fps: u32,",
    ),
    (
        "            bitrate_preset: BitratePreset::Balanced,\n            fps: 30,",
        "            bitrate_preset: BitratePreset::Balanced,\n            bitrate_profiles: crate::config::schema::stream::BitrateProfiles::default(),\n            fps: 30,",
    ),
    (
        "                bitrate_preset: config.bitrate_preset,\n                fps: config.fps,",
        "                bitrate_preset: config.bitrate_profiles.resolve(config.bitrate_preset),\n                fps: config.fps,",
    ),
    (
        "            bitrate_preset: config.bitrate_preset,\n            fps: config.fps,\n            audio_enabled:",
        "            bitrate_preset: config.bitrate_profiles.resolve(config.bitrate_preset),\n            fps: config.fps,\n            audio_enabled:",
    ),
    (
        "        // Update config\n        self.config.write().await.bitrate_preset = preset;",
        "        // Update config\n        let resolved = {\n            let mut config = self.config.write().await;\n            config.bitrate_preset = preset;\n            config.bitrate_profiles.resolve(preset)\n        };",
    ),
    (
        "    /// Set bitrate using preset\n",
        """    /// 更新三档码率配置（设置页保存后调用）。
    pub async fn update_bitrate_profiles(
        &self,
        profiles: crate::config::schema::stream::BitrateProfiles,
    ) {
        self.config.write().await.bitrate_profiles = profiles;
    }

    /// Set bitrate using preset
""",
    ),
    (
        "                match pipeline.set_bitrate_preset(preset).await {",
        "                match pipeline.set_bitrate_preset(resolved).await {",
    ),
], marker="bitrate_profiles")

# ---------- 4. builder ----------
patch("src/runtime/builder.rs", [
    (
        "        bitrate_preset: config.stream.bitrate_preset,\n        encoder_backend:",
        "        bitrate_preset: config.stream.bitrate_preset,\n        bitrate_profiles: config.stream.bitrate_profiles,\n        encoder_backend:",
    ),
], marker="bitrate_profiles")

# ---------- 5. 配置应用：profiles 变化时重下发当前预设 ----------
patch("src/runtime/config_apply.rs", [
    (
        "    if options.force || old_config.bitrate_preset != new_config.bitrate_preset {\n        state\n            .stream_manager\n            .set_bitrate_preset(new_config.bitrate_preset)\n            .await?;\n    }",
        """    let profiles_changed = old_config.bitrate_profiles.speed_kbps
        != new_config.bitrate_profiles.speed_kbps
        || old_config.bitrate_profiles.balanced_kbps
            != new_config.bitrate_profiles.balanced_kbps
        || old_config.bitrate_profiles.quality_kbps
            != new_config.bitrate_profiles.quality_kbps;

    if options.force || profiles_changed {
        state
            .webrtc
            .update_bitrate_profiles(new_config.bitrate_profiles)
            .await;
    }

    if options.force || profiles_changed || old_config.bitrate_preset != new_config.bitrate_preset {
        state
            .stream_manager
            .set_bitrate_preset(new_config.bitrate_preset)
            .await?;
    }""",
    ),
], marker="profiles_changed")

# ---------- 6. 生成的 TS 类型 ----------
patch("web/src/types/generated.ts", [
    (
        "export interface StreamConfig {\n\tmode: StreamMode;\n\tencoder: EncoderType;\n\tbitrate_preset: BitratePreset;",
        """export interface BitrateProfiles {
\tspeed_kbps: number;
\tbalanced_kbps: number;
\tquality_kbps: number;
}

export interface StreamConfig {
\tmode: StreamMode;
\tencoder: EncoderType;
\tbitrate_preset: BitratePreset;
\tbitrate_profiles: BitrateProfiles;""",
    ),
    (
        "export interface StreamConfigResponse {\n\tmode: StreamMode;\n\tencoder: EncoderType;\n\tbitrate_preset: BitratePreset;",
        """export interface StreamConfigResponse {
\tmode: StreamMode;
\tencoder: EncoderType;
\tbitrate_preset: BitratePreset;
\tbitrate_profiles: BitrateProfiles;""",
    ),
    (
        "export interface StreamConfigUpdate {\n\tmode?: StreamMode;\n\tencoder?: EncoderType;\n\tbitrate_preset?: BitratePreset;",
        """export interface StreamConfigUpdate {
\tmode?: StreamMode;
\tencoder?: EncoderType;
\tbitrate_preset?: BitratePreset;
\tbitrate_profiles?: BitrateProfiles;""",
    ),
], marker="interface BitrateProfiles")

# ---------- 7. 设置页表单 ----------
patch("web/src/views/SettingsView.vue", [
    (
        "  encoder_backend: 'auto',\n  stun_server: '',",
        """  encoder_backend: 'auto',
  bitrate_speed_kbps: 1000,
  bitrate_balanced_kbps: 4000,
  bitrate_quality_kbps: 8000,
  stun_server: '',""",
    ),
    (
        "      encoder_backend: stream.encoder || 'auto',\n      stun_server:",
        """      encoder_backend: stream.encoder || 'auto',
      bitrate_speed_kbps: stream.bitrate_profiles?.speed_kbps ?? 1000,
      bitrate_balanced_kbps: stream.bitrate_profiles?.balanced_kbps ?? 4000,
      bitrate_quality_kbps: stream.bitrate_profiles?.quality_kbps ?? 8000,
      stun_server:""",
    ),
    (
        "      await configStore.updateStream({ encoder: config.value.encoder_backend as any })",
        """      await configStore.updateStream({
        encoder: config.value.encoder_backend as any,
        bitrate_profiles: {
          speed_kbps: Math.max(256, Number(config.value.bitrate_speed_kbps) || 1000),
          balanced_kbps: Math.max(256, Number(config.value.bitrate_balanced_kbps) || 4000),
          quality_kbps: Math.max(256, Number(config.value.bitrate_quality_kbps) || 8000),
        },
      })""",
    ),
    (
        """                <div
                  v-if="config.encoder_backend !== 'auto' && selectedBackendFormats.length > 0"
                  class="settings-field space-y-2"
                >
                  <Label>{{ t('settings.supportedFormats') }}</Label>
                  <div class="flex flex-wrap gap-2">
                    <Badge
                      v-for="format in selectedBackendFormats"
                      :key="format"
                      variant="outline"
                      >{{ format.toUpperCase() }}</Badge
                    >
                  </div>
                </div>""",
        """                <div
                  v-if="config.encoder_backend !== 'auto' && selectedBackendFormats.length > 0"
                  class="settings-field space-y-2"
                >
                  <Label>{{ t('settings.supportedFormats') }}</Label>
                  <div class="flex flex-wrap gap-2">
                    <Badge
                      v-for="format in selectedBackendFormats"
                      :key="format"
                      variant="outline"
                      >{{ format.toUpperCase() }}</Badge
                    >
                  </div>
                </div>
                <div class="settings-field space-y-2">
                  <Label>{{ t('settings.bitrateProfiles') }}</Label>
                  <p class="text-xs text-muted-foreground">
                    {{ t('settings.bitrateProfilesDesc') }}
                  </p>
                  <div class="grid gap-3 sm:grid-cols-3">
                    <div class="space-y-1">
                      <Label for="bitrate-speed" class="text-xs">{{
                        t('actionbar.bitrateSpeed')
                      }}</Label>
                      <Input
                        id="bitrate-speed"
                        v-model.number="config.bitrate_speed_kbps"
                        type="number"
                        min="256"
                        step="100"
                      />
                    </div>
                    <div class="space-y-1">
                      <Label for="bitrate-balanced" class="text-xs">{{
                        t('actionbar.bitrateBalanced')
                      }}</Label>
                      <Input
                        id="bitrate-balanced"
                        v-model.number="config.bitrate_balanced_kbps"
                        type="number"
                        min="256"
                        step="100"
                      />
                    </div>
                    <div class="space-y-1">
                      <Label for="bitrate-quality" class="text-xs">{{
                        t('actionbar.bitrateQuality')
                      }}</Label>
                      <Input
                        id="bitrate-quality"
                        v-model.number="config.bitrate_quality_kbps"
                        type="number"
                        min="256"
                        step="100"
                      />
                    </div>
                  </div>
                  <p class="text-xs text-muted-foreground">kbps · 1000 = 1 Mbps</p>
                </div>""",
    ),
], marker="bitrate_speed_kbps")

# ---------- 8. i18n ----------
patch("web/src/i18n/zh-CN.ts", [
    (
        "    supportedFormats: '支持的编码格式',",
        "    supportedFormats: '支持的编码格式',\n    bitrateProfiles: '码率档位（kbps）',\n    bitrateProfilesDesc: '首页三个预设使用的码率上限，所有编码器有效',",
    ),
], marker="bitrateProfilesDesc")
patch("web/src/i18n/en-US.ts", [
    (
        "    supportedFormats: 'Supported Codecs',",
        "    supportedFormats: 'Supported Codecs',\n    bitrateProfiles: 'Bitrate presets (kbps)',\n    bitrateProfilesDesc: 'Bitrate caps used by the three home presets; applies to all encoders',",
    ),
], marker="bitrateProfilesDesc")

# ---------- 9. 首页显示自定义码率 ----------
patch("web/src/components/VideoConfigPopover.vue", [
    (
        "const selectedBitratePreset = ref<'Speed' | 'Balanced' | 'Quality'>('Balanced')",
        """function profileKbps(preset: 'Speed' | 'Balanced' | 'Quality'): number {
  const p = configStore.stream?.bitrate_profiles
  if (!p) return preset === 'Speed' ? 1000 : preset === 'Balanced' ? 4000 : 8000
  return preset === 'Speed' ? p.speed_kbps : preset === 'Balanced' ? p.balanced_kbps : p.quality_kbps
}

function formatProfileKbps(preset: 'Speed' | 'Balanced' | 'Quality'): string {
  const kbps = profileKbps(preset)
  return kbps >= 1000 ? `${Math.round(kbps / 100) / 10} Mbps` : `${kbps} kbps`
}

const selectedBitratePreset = ref<'Speed' | 'Balanced' | 'Quality'>('Balanced')""",
    ),
    (
        '<span class="text-[9px] text-muted-foreground">1 Mbps</span>',
        '<span class="text-[9px] text-muted-foreground">{{ formatProfileKbps(\'Speed\') }}</span>',
    ),
    (
        '<span class="text-[9px] text-muted-foreground">4 Mbps</span>',
        '<span class="text-[9px] text-muted-foreground">{{ formatProfileKbps(\'Balanced\') }}</span>',
    ),
    (
        '<span class="text-[9px] text-muted-foreground">8 Mbps</span>',
        '<span class="text-[9px] text-muted-foreground">{{ formatProfileKbps(\'Quality\') }}</span>',
    ),
], marker="formatProfileKbps")

print("码率档位设置补丁完成")

