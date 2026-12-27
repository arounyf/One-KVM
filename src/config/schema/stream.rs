use serde::{Deserialize, Serialize};
use typeshare::typeshare;

use super::BitratePreset;

#[typeshare]
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
#[serde(rename_all = "lowercase")]
#[derive(Default)]
pub enum StreamMode {
    WebRTC,
    #[default]
    Mjpeg,
}

#[typeshare]
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
#[serde(rename_all = "lowercase")]
#[derive(Default)]
pub enum RtspCodec {
    #[default]
    H264,
    H265,
}

#[typeshare]
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
#[serde(rename_all = "snake_case")]
#[derive(Default)]
pub enum VncEncoding {
    #[default]
    TightJpeg,
    H264,
}

#[typeshare]
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct VncConfig {
    pub enabled: bool,
    pub bind: String,
    pub port: u16,
    pub encoding: VncEncoding,
    pub allow_one_client: bool,
    #[typeshare(skip)]
    pub password: Option<String>,
}

impl Default for VncConfig {
    fn default() -> Self {
        Self {
            enabled: false,
            bind: "0.0.0.0".to_string(),
            port: 5900,
            encoding: VncEncoding::TightJpeg,
            allow_one_client: true,
            password: None,
        }
    }
}

#[typeshare]
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct RtspConfig {
    pub enabled: bool,
    pub bind: String,
    pub port: u16,
    pub path: String,
    pub allow_one_client: bool,
    pub codec: RtspCodec,
    pub username: Option<String>,
    #[typeshare(skip)]
    pub password: Option<String>,
}

impl Default for RtspConfig {
    fn default() -> Self {
        Self {
            enabled: false,
            bind: "0.0.0.0".to_string(),
            port: 8554,
            path: "live".to_string(),
            allow_one_client: true,
            codec: RtspCodec::H264,
            username: None,
            password: None,
        }
    }
}

#[typeshare]
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
#[serde(rename_all = "lowercase")]
#[derive(Default)]
pub enum EncoderType {
    #[default]
    Auto,
    Software,
    Vaapi,
    Nvenc,
    Qsv,
    Amf,
    Rkmpp,
    #[serde(alias = "amlogic")]
    V4l2m2m,
    /// Allwinner VE via the vendor libvencoder (A733 / ve2)
    Allwinner,
}

impl EncoderType {
    pub fn display_name(&self) -> &'static str {
        match self {
            EncoderType::Auto => "Auto (Recommended)",
            EncoderType::Software => "Software (CPU)",
            EncoderType::Vaapi => "VAAPI",
            EncoderType::Nvenc => "NVIDIA NVENC",
            EncoderType::Qsv => "Intel Quick Sync",
            EncoderType::Amf => "AMD AMF",
            EncoderType::Rkmpp => "Rockchip MPP",
            EncoderType::V4l2m2m => "V4L2 M2M",
            EncoderType::Allwinner => "Allwinner VE",
        }
    }
}

#[typeshare]
#[derive(Debug, Clone, Copy, Serialize, Deserialize)]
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

#[typeshare]
#[derive(Debug, Default, Clone, Copy, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub enum VideoDecoderMode {
    #[default]
    Software,
    Hardware,
}

#[typeshare]
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct StreamConfig {
    pub mode: StreamMode,
    pub keep_capture_alive: bool,
    pub encoder: EncoderType,
    pub decoder: VideoDecoderMode,
    pub bitrate_preset: BitratePreset,
    pub bitrate_profiles: BitrateProfiles,
    pub webrtc_udp_port_range: Option<String>,
    pub stun_server: Option<String>,
    pub turn_server: Option<String>,
    pub turn_username: Option<String>,
    pub turn_password: Option<String>,
    #[typeshare(skip)]
    pub auto_pause_enabled: bool,
    #[typeshare(skip)]
    pub auto_pause_delay_secs: u64,
    #[typeshare(skip)]
    pub client_timeout_secs: u64,
}

impl Default for StreamConfig {
    fn default() -> Self {
        Self {
            mode: StreamMode::Mjpeg,
            keep_capture_alive: false,
            encoder: EncoderType::Auto,
            decoder: VideoDecoderMode::default(),
            bitrate_preset: BitratePreset::Balanced,
            bitrate_profiles: BitrateProfiles::default(),
            webrtc_udp_port_range: None,
            stun_server: None,
            turn_server: None,
            turn_username: None,
            turn_password: None,
            auto_pause_enabled: false,
            auto_pause_delay_secs: 10,
            client_timeout_secs: 30,
        }
    }
}

impl StreamConfig {
    pub fn is_using_public_ice_servers(&self) -> bool {
        let no_custom_stun = self
            .stun_server
            .as_ref()
            .map_or(true, |s| s.trim().is_empty());
        let no_custom_turn = self
            .turn_server
            .as_ref()
            .map_or(true, |s| s.trim().is_empty());
        no_custom_stun && no_custom_turn
    }
}

#[typeshare]
#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct RedfishConfig {
    pub enabled: bool,
}

impl Default for RedfishConfig {
    fn default() -> Self {
        Self { enabled: false }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn mjpeg_decoder_defaults_to_software_and_requires_an_explicit_hardware_choice() {
        let old_config: StreamConfig = serde_json::from_str("{}").unwrap();
        assert_eq!(old_config.decoder, VideoDecoderMode::Software);

        let config: StreamConfig = serde_json::from_str(r#"{"decoder":"hardware"}"#).unwrap();
        assert_eq!(config.decoder, VideoDecoderMode::Hardware);
        assert!(serde_json::from_str::<VideoDecoderMode>(r#""auto""#).is_err());
    }
}
