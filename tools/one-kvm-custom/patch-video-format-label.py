"""首页「编码器」改为「视频格式」，Direct H.264 显示只读 H.264 + 后端。

- 后端 codec 名称去掉 "/ WebRTC"（传输方式由视频模式表达）
- 标签「编码器」→「视频格式」
- Direct H.264 下不再显示可选下拉，只显示 `H.264 [RKMPP]`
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
            sys.exit(f"[FAIL] {rel}: 匹配 {n} 次 -> {old[:80]!r}")
        s = s.replace(old, new, 1)
    open(path, "w", encoding="utf-8", newline="\n").write(s)
    print(f"[OK] {rel}")


patch("src/web/handlers/stream.rs", [
    ('name: "MJPEG / HTTP".to_string()', 'name: "MJPEG".to_string()'),
    ('name: "H.264 / WebRTC".to_string()', 'name: "H.264".to_string()'),
    ('name: "H.265 / WebRTC".to_string()', 'name: "H.265".to_string()'),
    ('name: "VP8 / WebRTC".to_string()', 'name: "VP8".to_string()'),
    ('name: "VP9 / WebRTC".to_string()', 'name: "VP9".to_string()'),
], marker='name: "H.264".to_string()')

patch("web/src/i18n/zh-CN.ts", [
    ("    codec: '编码器',", "    codec: '视频格式',"),
], marker="codec: '视频格式'")
patch("web/src/i18n/en-US.ts", [
    ("    codec: 'Encoder',", "    codec: 'Video format',"),
], marker="codec: 'Video format'")

patch("web/src/components/VideoConfigPopover.vue", [
    (
        "{ id: 'h264', name: 'H.264 / WebRTC', protocol: 'webrtc'",
        "{ id: 'h264', name: 'H.264', protocol: 'webrtc'",
    ),
    (
        """const selectedEncoderOption = computed(
  () => encoderOptions.value.find(option => option.value === selectedEncoderValue.value) || null,
)""",
        """const selectedEncoderOption = computed(
  () => encoderOptions.value.find(option => option.value === selectedEncoderValue.value) || null,
)

// Direct H.264 固定为 H.264，只展示实际使用的后端
const directBackendName = computed(() => {
  const fixed = fixedBackend.value
  if (fixed) return fixed.name
  const codecBackend = codecs.value.find(codec => codec.id === 'h264')?.backend
  if (!codecBackend) return ''
  const found = backends.value.find(backend => backend.id === codecBackend)
  return found ? found.name : String(codecBackend).toUpperCase()
})""",
    ),
    (
        """            <Select
              :model-value="selectedEncoderValue"
              @update:model-value="handleEncoderChange"
              :disabled="loadingCodecs || encoderOptions.length === 0 || isRtspCodecLocked"
            >""",
        """            <div
              v-if="displayMode === 'direct'"
              class="flex items-center gap-2 h-8 px-2 rounded-md border bg-muted/30"
            >
              <span class="text-xs font-medium">H.264</span>
              <span
                v-if="directBackendName"
                class="text-[10px] px-1.5 py-0.5 rounded bg-info/10 text-info"
              >
                {{ directBackendName }}
              </span>
            </div>
            <Select
              v-else
              :model-value="selectedEncoderValue"
              @update:model-value="handleEncoderChange"
              :disabled="loadingCodecs || encoderOptions.length === 0 || isRtspCodecLocked"
            >""",
    ),
], marker="directBackendName")

print("视频格式标签补丁完成")
