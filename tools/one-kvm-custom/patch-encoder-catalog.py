"""编码器目录:后端/编码器全部展示(带可用性标记),v4l2m2m 探测默认开启。"""
import pathlib
import sys

ROOT = pathlib.Path.home() / "one-kvm"


def patch(rel, old, new, label):
    p = ROOT / rel
    t = p.read_text()
    if new in t:
        print(f"SKIP {label}")
        return
    if old not in t:
        print(f"FAIL {label}")
        sys.exit(1)
    p.write_text(t.replace(old, new, 1))
    print(f"OK   {label}")


# 1) 注册表:静态目录
patch(
    "src/video/codec/registry.rs",
    """impl EncoderBackend {
    /// Detect backend from codec name""",
    """impl EncoderBackend {
    /// 全部后端(用于前端展示“支持哪些编码器”,与实际硬件探测无关)
    pub fn all() -> &'static [EncoderBackend] {
        &[
            EncoderBackend::Vaapi,
            EncoderBackend::Nvenc,
            EncoderBackend::Qsv,
            EncoderBackend::Amf,
            EncoderBackend::Rkmpp,
            EncoderBackend::V4l2m2m,
            EncoderBackend::Allwinner,
            EncoderBackend::Software,
        ]
    }

    /// 各后端理论上支持的编码格式
    pub fn static_formats(&self) -> &'static [VideoEncoderType] {
        use VideoEncoderType::*;
        match self {
            EncoderBackend::Vaapi => &[H264, H265, VP8, VP9],
            EncoderBackend::Nvenc => &[H264, H265],
            EncoderBackend::Qsv => &[H264, H265],
            EncoderBackend::Amf => &[H264, H265],
            EncoderBackend::Rkmpp => &[H264, H265],
            EncoderBackend::V4l2m2m => &[H264, H265],
            EncoderBackend::Allwinner => &[H264, H265],
            EncoderBackend::Software => &[H264, H265, VP8, VP9],
        }
    }

    /// Detect backend from codec name""",
    "registry catalog",
)

# 2) API:后端带 available 字段,按静态目录输出
patch(
    "src/web/handlers/stream.rs",
    """pub struct EncoderBackendInfo {
    /// Backend identifier (vaapi, nvenc, qsv, amf, rkmpp, v4l2m2m, software)
    pub id: String,
    /// Display name
    pub name: String,
    /// Whether this is a hardware backend
    pub is_hardware: bool,
    /// Supported video formats (h264, h265, vp8, vp9)
    pub supported_formats: Vec<String>,
}""",
    """pub struct EncoderBackendInfo {
    /// Backend identifier (vaapi, nvenc, qsv, amf, rkmpp, v4l2m2m, allwinner, software)
    pub id: String,
    /// Display name
    pub name: String,
    /// Whether this is a hardware backend
    pub is_hardware: bool,
    /// Supported video formats (h264, h265, vp8, vp9)
    pub supported_formats: Vec<String>,
    /// 当前平台是否真的可用(仅用于展示,不隐藏)
    pub available: bool,
}""",
    "backend struct",
)

patch(
    "src/web/handlers/stream.rs",
    """    let mut backends = Vec::new();
    for backend in registry.available_backends() {
        let formats = registry.formats_for_backend(backend);
        let format_ids: Vec<String> = formats
            .iter()
            .copied()
            .map(crate::video::codec_constraints::encoder_codec_to_id)
            .map(String::from)
            .collect();

        backends.push(EncoderBackendInfo {
            id: format!("{:?}", backend).to_lowercase(),
            name: backend.display_name().to_string(),
            is_hardware: backend.is_hardware(),
            supported_formats: format_ids,
        });
    }""",
    """    let detected = registry.available_backends();
    let mut backends = Vec::new();
    for backend in crate::video::codec::registry::EncoderBackend::all() {
        let mut format_ids: Vec<String> = backend
            .static_formats()
            .iter()
            .copied()
            .map(crate::video::codec_constraints::encoder_codec_to_id)
            .map(String::from)
            .collect();
        // 探测到的格式优先(并集)
        for format in registry.formats_for_backend(*backend) {
            let id = crate::video::codec_constraints::encoder_codec_to_id(format);
            if !format_ids.iter().any(|existing| existing == id) {
                format_ids.push(id.to_string());
            }
        }

        backends.push(EncoderBackendInfo {
            id: format!("{:?}", backend).to_lowercase(),
            name: backend.display_name().to_string(),
            is_hardware: backend.is_hardware(),
            supported_formats: format_ids,
            available: detected.contains(backend),
        });
    }""",
    "backend list",
)

# 3) hwcodec:v4l2m2m 探测默认开启(env=0 才关闭)
patch(
    "libs/hwcodec/cpp/common/platform/linux/linux.cpp",
    """  auto v4l2m2m_allowed = []() -> bool {
    const char *env = std::getenv("ONE_KVM_V4L2M2M_ALLOW");
    if (env == nullptr) {
      return false;
    }
    if (env[0] == '\\0') {
      return false;
    }
    return std::strcmp(env, "0") != 0;
  };""",
    """  // 默认允许探测 V4L2 M2M;只有显式设置 ONE_KVM_V4L2M2M_ALLOW=0 才关闭。
  auto v4l2m2m_allowed = []() -> bool {
    const char *env = std::getenv("ONE_KVM_V4L2M2M_ALLOW");
    if (env == nullptr) {
      return true;
    }
    return std::strcmp(env, "0") != 0;
  };""",
    "v4l2m2m default on",
)

print("done")
