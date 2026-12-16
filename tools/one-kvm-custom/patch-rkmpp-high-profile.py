"""RKMPP DMA 编码切换 High profile + CABAC + 8x8，提高同码率画质。

原来写死 Baseline(66)、关闭 CABAC 和 8x8 变换，压缩效率低，
1080p 桌面文字/细节容易糊。现代浏览器（Chrome/Edge/Firefox/Safari）
都支持 H.264 High profile，可以安全切换。
"""
import os
import sys

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
ROOT = ARGS[0] if ARGS else "/root/Repositories/opensource/One-KVM"

p = os.path.join(ROOT, "libs/hwcodec/cpp/ffmpeg_hw/rkmpp_dmabuf.cpp")
s = open(p, encoding="utf-8").read()

if "h264:profile\", 100" in s:
    print("[SKIP] rkmpp_dmabuf.cpp（已打过）")
    sys.exit(0)

old = """    // Match the browser-friendly baseline profile used by the existing RKMPP
    // byte encoder, rather than inheriting MPP's High-profile default.
    const int level = int64_t(width) * height * fps <= int64_t(1920) * 1080 * 60 ? 42 : 52;
    if (!codec && (!set_cfg(e, "h264:profile", 66) || !set_cfg(e, "h264:level", level) ||
                   !set_cfg(e, "h264:cabac_en", 0) || !set_cfg(e, "h264:trans8x8", 0))) {
        delete e; return nullptr;
    }"""
new = """    // High profile + CABAC + 8x8: better compression at the same bitrate.
    // Modern browsers all support H.264 High profile.
    const int level = int64_t(width) * height * fps <= int64_t(1920) * 1080 * 60 ? 42 : 52;
    if (!codec && (!set_cfg(e, "h264:profile", 100) || !set_cfg(e, "h264:level", level) ||
                   !set_cfg(e, "h264:cabac_en", 1) || !set_cfg(e, "h264:trans8x8", 1))) {
        delete e; return nullptr;
    }"""
if s.count(old) != 1:
    sys.exit(f"[FAIL] 匹配 {s.count(old)} 次")
open(p, "w", encoding="utf-8", newline="\n").write(s.replace(old, new, 1))
print("[OK] RKMPP DMA: High profile + CABAC + 8x8")
