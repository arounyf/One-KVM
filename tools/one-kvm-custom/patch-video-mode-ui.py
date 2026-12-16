"""视频设置:拆成「视频模式(MJPEG/WebRTC/直连)」+「编码器(H.264/H.265)」两个下拉。"""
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


# ---------- VideoConfigPopover ----------
patch(
    "web/src/components/VideoConfigPopover.vue",
    "import VideoInputFields from '@/components/VideoInputFields.vue'",
    "import VideoInputFields from '@/components/VideoInputFields.vue'\n"
    "import { isWebCodecsAvailable, isPrivateOrOverlayHost } from '@/composables/useH264Direct'",
    "popover import",
)

patch(
    "web/src/components/VideoConfigPopover.vue",
    """const props = defineProps<{
  open: boolean
  videoMode: VideoMode
  videoRotation: VideoRotation""",
    """const props = defineProps<{
  open: boolean
  videoMode: VideoMode
  transport?: 'auto' | 'h264' | 'webrtc'
  videoRotation: VideoRotation""",
    "popover props",
)

patch(
    "web/src/components/VideoConfigPopover.vue",
    """  (e: 'update:videoMode', value: VideoMode): void""",
    """  (e: 'update:videoMode', value: VideoMode): void
  (e: 'update:transport', value: 'auto' | 'h264' | 'webrtc'): void""",
    "popover emits",
)

patch(
    "web/src/components/VideoConfigPopover.vue",
    "const { t } = useI18n()",
    """const { t } = useI18n()

const webCodecsAvailable = isWebCodecsAvailable()
const displayMode = computed<'mjpeg' | 'webrtc' | 'direct'>(() => {
  if (props.videoMode === 'mjpeg') return 'mjpeg'
  const transport = props.transport ?? 'auto'
  if (transport === 'h264') return 'direct'
  if (transport === 'auto' && isPrivateOrOverlayHost() && webCodecsAvailable) return 'direct'
  return 'webrtc'
})
function handleDisplayModeChange(value: string) {
  if (value === 'mjpeg') {
    emit('update:transport', 'auto')
    handleVideoModeChange('mjpeg')
    return
  }
  if (value === 'direct') {
    handleVideoModeChange('h264')
    emit('update:transport', 'h264')
    return
  }
  if (props.videoMode === 'mjpeg') handleVideoModeChange('h264')
  emit('update:transport', 'webrtc')
}""",
    "popover displayMode",
)

# 在「Mode Selection」块之前插入新的视频模式下拉
patch(
    "web/src/components/VideoConfigPopover.vue",
    """          <!-- Mode Selection -->
          <div class="space-y-2">
            <div class="flex items-center gap-1">
              <Label class="text-xs text-muted-foreground">{{ t('actionbar.videoMode') }}</Label>""",
    """          <!-- Video Mode: MJPEG / WebRTC / Direct H.264 -->
          <div class="space-y-2">
            <div class="flex items-center gap-1">
              <Label class="text-xs text-muted-foreground">{{ t('actionbar.videoMode') }}</Label>
              <HelpTooltip :content="t('actionbar.videoModeTransportHint')" icon-size="sm" side="right" />
            </div>
            <Select
              :model-value="displayMode"
              @update:model-value="handleDisplayModeChange"
              :disabled="loadingCodecs || isRtspCodecLocked"
            >
              <SelectTrigger size="sm" class="w-full text-xs">
                <span class="truncate">
                  {{ displayMode === 'mjpeg' ? 'MJPEG' : displayMode === 'direct' ? t('actionbar.modeDirect') : 'WebRTC' }}
                </span>
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="mjpeg" class="text-xs">MJPEG</SelectItem>
                <SelectItem value="webrtc" class="text-xs">WebRTC</SelectItem>
                <SelectItem value="direct" class="text-xs" :disabled="!webCodecsAvailable">
                  {{ t('actionbar.modeDirect') }}
                </SelectItem>
              </SelectContent>
            </Select>
          </div>

          <!-- Encoder -->
          <div class="space-y-2">
            <div class="flex items-center gap-1">
              <Label class="text-xs text-muted-foreground">{{ t('actionbar.codec') }}</Label>""",
    "popover mode select",
)

# 编码器选项里去掉 mjpeg(视频模式已单独选择)
patch(
    "web/src/components/VideoConfigPopover.vue",
    'v-for="codec in availableCodecs"',
    'v-for="codec in availableCodecs.filter(c => c.id !== \'mjpeg\')"',
    "popover codec options",
)

# ---------- ActionBar ----------
patch(
    "web/src/components/ActionBar.vue",
    "  videoMode?: VideoMode\n  videoRotation?: VideoRotation",
    "  videoMode?: VideoMode\n  transport?: 'auto' | 'h264' | 'webrtc'\n  videoRotation?: VideoRotation",
    "actionbar props",
)

patch(
    "web/src/components/ActionBar.vue",
    "  (e: 'update:videoMode', mode: VideoMode): void",
    "  (e: 'update:videoMode', mode: VideoMode): void\n  (e: 'update:transport', mode: 'auto' | 'h264' | 'webrtc'): void",
    "actionbar emits",
)

patch(
    "web/src/components/ActionBar.vue",
    """            :video-mode="props.videoMode || 'mjpeg'"
            :video-rotation="props.videoRotation ?? 0\"""",
    """            :video-mode="props.videoMode || 'mjpeg'"
            :transport="props.transport || 'auto'"
            :video-rotation="props.videoRotation ?? 0\"""",
    "actionbar pass transport",
)

patch(
    "web/src/components/ActionBar.vue",
    """            @update:video-mode="emit('update:videoMode', $event)\"""",
    """            @update:video-mode="emit('update:videoMode', $event)"
            @update:transport="emit('update:transport', $event)\"""",
    "actionbar emit transport",
)

# ---------- ConsoleView ----------
patch(
    "web/src/views/ConsoleView.vue",
    """        :video-mode="videoMode\"""",
    """        :video-mode="videoMode"
        :transport="directTransport\"""",
    "console pass transport",
)

p = ROOT / "web/src/views/ConsoleView.vue"
t = p.read_text()
if "@update:transport=\"handleTransportChange\"" not in t:
    # 在 ActionBar 的 @update:video-mode 后插入
    anchor = """        @update:video-mode="handleVideoModeChange\""""
    if anchor not in t:
        # 找其他传递方式
        anchor = None
    if anchor:
        t = t.replace(anchor, anchor + '\n        @update:transport="handleTransportChange"', 1)
        p.write_text(t)
        print("OK   console update handler")
    else:
        print("WARN console: 找不到 @update:video-mode 挂载点,需手工接")
else:
    print("SKIP console update handler")

# 处理函数 + 重连
p = ROOT / "web/src/views/ConsoleView.vue"
t = p.read_text()
if "function handleTransportChange" not in t:
    anchor = "async function stopWebRTCClientActivity() {"
    add = """async function handleTransportChange(value: 'auto' | 'h264' | 'webrtc') {
  directTransport.value = value
  try {
    localStorage.setItem('videoTransport', value)
  } catch {
    /* ignore */
  }
  if (videoMode.value === 'mjpeg') return
  h264Direct.disconnect()
  await webrtc.disconnect()
  void connectWebRTCSerial('transport-change')
}

""" + anchor
    if anchor not in t:
        print("FAIL console handler anchor")
        sys.exit(1)
    t = t.replace(anchor, add, 1)
    p.write_text(t)
    print("OK   transport change handler")
else:
    print("SKIP transport change handler")

# ---------- i18n ----------
for loc, codec, direct, hint in [
    ("zh-CN", "编码器", "直连 H.264", "MJPEG 兼容性最好;WebRTC 适合公网;直连 H.264 走 443,零中继"),
    ("en-US", "Encoder", "Direct H.264", "MJPEG for compatibility; WebRTC for public internet; Direct H.264 over 443 without relay"),
]:
    rel = f"web/src/i18n/{loc}.ts"
    p = ROOT / rel
    t = p.read_text()
    if "modeDirect:" in t:
        print(f"SKIP i18n {loc}")
        continue
    anchor = "    videoMode:"
    idx = t.find(anchor)
    if idx < 0:
        print(f"FAIL i18n {loc}")
        sys.exit(1)
    line_end = t.find("\n", idx)
    insert = f"\n    codec: '{codec}',\n    modeDirect: '{direct}',\n    videoModeTransportHint: '{hint}',"
    t = t[:line_end] + insert + t[line_end:]
    p.write_text(t)
    print(f"OK   i18n {loc}")

print("done")
