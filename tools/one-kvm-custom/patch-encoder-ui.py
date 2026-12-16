"""编码器下拉展示全部 编码器×后端 组合,不可用的置灰并标注。"""
import pathlib
import sys

ROOT = pathlib.Path.home() / "one-kvm"
p = ROOT / "web/src/components/VideoConfigPopover.vue"
t = p.read_text()


def insert_after(anchor, addition, label):
    global t
    if addition in t:
        print(f"SKIP {label}")
        return
    if anchor not in t:
        print(f"FAIL {label}")
        sys.exit(1)
    t = t.replace(anchor, anchor + addition, 1)
    print(f"OK   {label}")


insert_after(
    """const selectedCodecInfo = computed(() => {
  const codec = availableCodecs.value.find(c => c.id === props.videoMode)
  return codec || null
})""",
    """

interface EncoderOption {
  value: string
  codecId: VideoMode
  backendId: string
  name: string
  backendName: string
  hardware: boolean
  available: boolean
  browserUnsupported: boolean
}

// 全部 编码器 × 后端 组合(不可用的也展示,便于了解支持范围)
const encoderOptions = computed<EncoderOption[]>(() => {
  const allowed = constraints.value?.allowed_codecs
  const options: EncoderOption[] = []
  const directMode = displayMode.value === 'direct'

  for (const codec of codecs.value) {
    if (codec.id === 'mjpeg') continue
    if (allowed?.length && !allowed.includes(codec.id)) continue
    const browserOk = isBrowserSupported(codec.id)
    const directBlocked = directMode && codec.id !== 'h264'

    options.push({
      value: `${codec.id}:auto`,
      codecId: codec.id as VideoMode,
      backendId: 'auto',
      name: codec.name,
      backendName: t('actionbar.backendAuto'),
      hardware: codec.hardware,
      available: codec.available && browserOk && !directBlocked,
      browserUnsupported: !browserOk,
    })

    for (const backend of backends.value) {
      if (!backend.supported_formats.includes(codec.id)) continue
      options.push({
        value: `${codec.id}:${backend.id}`,
        codecId: codec.id as VideoMode,
        backendId: backend.id,
        name: codec.name,
        backendName: backend.name,
        hardware: backend.is_hardware,
        available: codec.available && backend.available !== false && browserOk && !directBlocked,
        browserUnsupported: !browserOk,
      })
    }
  }
  return options
})

const selectedEncoderValue = computed(() => {
  const backend = currentEncoderBackend.value || 'auto'
  return `${props.videoMode}:${backend}`
})

const selectedEncoderOption = computed(
  () => encoderOptions.value.find(option => option.value === selectedEncoderValue.value) || null,
)

async function handleEncoderChange(value: unknown) {
  const text = String(value ?? '')
  const [codecId, backendId] = text.split(':')
  if (!codecId || !backendId) return
  if (isRtspCodecLocked.value) {
    toast.warning(codecLockMessage.value)
    return
  }
  if (backendId !== (currentEncoderBackend.value || 'auto')) {
    try {
      await configStore.updateStream({ encoder: backendId as any })
    } catch {
      /* ignore */
    }
  }
  handleVideoModeChange(codecId)
}""",
    "encoder options logic",
)

# 替换编码器 Select 块
start_marker = "          <!-- Encoder -->"
start = t.find(start_marker)
if start < 0:
    print("FAIL encoder marker")
    sys.exit(1)
sel_start = t.find("<Select", start)
sel_end = t.find("</Select>", sel_start)
if sel_start < 0 or sel_end < 0:
    print("FAIL encoder select block")
    sys.exit(1)
sel_end += len("</Select>")

new_select = """<Select
              :model-value="selectedEncoderValue"
              @update:model-value="handleEncoderChange"
              :disabled="loadingCodecs || encoderOptions.length === 0 || isRtspCodecLocked"
            >
              <SelectTrigger size="sm" class="w-full text-xs">
                <div v-if="selectedEncoderOption" class="flex items-center gap-1.5 truncate">
                  <span class="truncate">{{ selectedEncoderOption.name }}</span>
                  <span
                    class="text-[10px] px-1 py-0.5 rounded shrink-0"
                    :class="selectedEncoderOption.available
                      ? (selectedEncoderOption.hardware ? 'bg-info/10 text-info' : 'bg-warning/10 text-warning')
                      : 'bg-muted text-muted-foreground'"
                  >
                    {{ selectedEncoderOption.backendName }}
                  </span>
                </div>
                <span v-else class="text-muted-foreground">{{ loadingCodecs ? t('common.loading') : t('actionbar.selectMode') }}</span>
              </SelectTrigger>
              <SelectContent>
                <SelectItem
                  v-for="option in encoderOptions"
                  :key="option.value"
                  :value="option.value"
                  :disabled="!option.available"
                  :class="['text-xs', { 'opacity-50': !option.available }]"
                >
                  <div class="flex items-center gap-2">
                    <span>{{ option.name }}</span>
                    <span
                      class="text-[10px] px-1.5 py-0.5 rounded"
                      :class="option.hardware ? 'bg-info/10 text-info' : 'bg-warning/10 text-warning'"
                    >
                      {{ option.backendName }}
                    </span>
                    <span v-if="!option.available" class="text-[10px] text-muted-foreground">
                      ({{ t('actionbar.encoderUnavailable') }})
                    </span>
                    <span v-else-if="option.browserUnsupported" class="text-[10px] text-muted-foreground">
                      ({{ t('actionbar.browserUnsupported') }})
                    </span>
                  </div>
                </SelectItem>
              </SelectContent>
            </Select>"""

t = t[:sel_start] + new_select + t[sel_end:]
print("OK   encoder select template")

p.write_text(t)

# i18n
for loc, text in [("zh-CN", "当前平台不可用"), ("en-US", "Unavailable on this platform")]:
    path = ROOT / f"web/src/i18n/{loc}.ts"
    s = path.read_text()
    if "encoderUnavailable:" in s:
        print(f"SKIP i18n {loc}")
        continue
    anchor = "    codec:"
    idx = s.find(anchor)
    if idx < 0:
        print(f"FAIL i18n {loc}")
        sys.exit(1)
    line_end = s.find("\n", idx)
    s = s[:line_end] + f"\n    encoderUnavailable: '{text}'," + s[line_end:]
    path.write_text(s)
    print(f"OK   i18n {loc}")

print("done")
