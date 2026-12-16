"""编码器展示再调整:
- 后端目录按 CPU 架构过滤(arm64 不出现 VAAPI/NVENC/QSV/AMF)
- 首页视频配置的编码器下拉只列当前可用的
"""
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


patch(
    "src/web/handlers/stream.rs",
    """    let detected = registry.available_backends();
    let mut backends = Vec::new();
    for backend in crate::video::codec::registry::EncoderBackend::all() {""",
    """    use crate::video::codec::registry::EncoderBackend;

    let detected = registry.available_backends();
    let mut backends = Vec::new();
    // 按 CPU 架构过滤:arm 平台不展示 x86 专属后端
    let catalog: &[EncoderBackend] = match std::env::consts::ARCH {
        "x86_64" | "x86" => &[
            EncoderBackend::Vaapi,
            EncoderBackend::Nvenc,
            EncoderBackend::Qsv,
            EncoderBackend::Amf,
            EncoderBackend::Software,
        ],
        "aarch64" => &[
            EncoderBackend::Rkmpp,
            EncoderBackend::V4l2m2m,
            EncoderBackend::Allwinner,
            EncoderBackend::Software,
        ],
        "arm" => &[
            EncoderBackend::V4l2m2m,
            EncoderBackend::Allwinner,
            EncoderBackend::Software,
        ],
        _ => &[EncoderBackend::Software],
    };
    for backend in catalog {""",
    "backend arch filter",
)

# 首页下拉:只保留可用项
p = ROOT / "web/src/components/VideoConfigPopover.vue"
t = p.read_text()
old = """  return options
})

const selectedEncoderValue = computed(() => {"""
new = """  // 首页只展示当前可用的编码器;不可用的后端/编码器留给设置页展示
  return options.filter(option => option.available)
})

const selectedEncoderValue = computed(() => {"""
if new in t:
    print("SKIP popover available filter")
elif old in t:
    t = t.replace(old, new, 1)
    p.write_text(t)
    print("OK   popover available filter")
else:
    print("FAIL popover available filter")
    sys.exit(1)

print("done")
