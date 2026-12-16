"""首页编码器列表简化:
- 跟设置页选的后端走(设置里选了 RKMPP,这里就只列 RKMPP 支持的编码)
- 去掉每个编码器各带一个「自动」的重复项
"""
import pathlib
import sys

ROOT = pathlib.Path.home() / "one-kvm"
p = ROOT / "web/src/components/VideoConfigPopover.vue"
t = p.read_text()

start = t.find("interface EncoderOption {")
end = t.find("// Load devices")
if start < 0 or end < 0 or end <= start:
    print("FAIL locate encoder block")
    sys.exit(1)

new_block = """interface EncoderOption {
  value: string
  codecId: VideoMode
  backendId: string
  name: string
  backendName: string
  hardware: boolean
}

// 设置页选定的后端;为 auto 时不限
const fixedBackend = computed(() => {
  const id = currentEncoderBackend.value || 'auto'
  if (id === 'auto') return null
  return backends.value.find(backend => backend.id === id) || null
})

// 首页只列当前可用、且满足设置页后端筛选的编码器
const encoderOptions = computed<EncoderOption[]>(() => {
  const allowed = constraints.value?.allowed_codecs
  const options: EncoderOption[] = []
  const directMode = displayMode.value === 'direct'
  const backend = fixedBackend.value

  for (const codec of codecs.value) {
    if (codec.id === 'mjpeg') continue
    if (allowed?.length && !allowed.includes(codec.id)) continue
    if (backend && !backend.supported_formats.includes(codec.id)) continue

    const browserOk = isBrowserSupported(codec.id)
    const directBlocked = directMode && codec.id !== 'h264'
    const backendOk = !backend || backend.available !== false
    if (!codec.available || !browserOk || directBlocked || !backendOk) continue

    options.push({
      value: codec.id,
      codecId: codec.id as VideoMode,
      backendId: backend?.id ?? 'auto',
      name: codec.name,
      backendName: backend ? backend.name : t('actionbar.backendAuto'),
      hardware: backend ? backend.is_hardware : codec.hardware,
    })
  }
  return options
})

const selectedEncoderValue = computed(() => props.videoMode)
const selectedEncoderOption = computed(
  () => encoderOptions.value.find(option => option.value === selectedEncoderValue.value) || null,
)

async function handleEncoderChange(value: unknown) {
  const codecId = String(value ?? '')
  if (!codecId) return
  if (isRtspCodecLocked.value) {
    toast.warning(codecLockMessage.value)
    return
  }
  handleVideoModeChange(codecId)
}

"""

t = t[:start] + new_block + t[end:]
p.write_text(t)
print("OK   encoder options simplified")

# 模板:自动时不再每条都显示「自动」徽标
t = p.read_text()
old_trigger_badge = """                  <span
                    class="text-[10px] px-1 py-0.5 rounded shrink-0"
                    :class="selectedEncoderOption.available
                      ? (selectedEncoderOption.hardware ? 'bg-info/10 text-info' : 'bg-warning/10 text-warning')
                      : 'bg-muted text-muted-foreground'"
                  >
                    {{ selectedEncoderOption.backendName }}
                  </span>"""
new_trigger_badge = """                  <span
                    v-if="fixedBackend"
                    class="text-[10px] px-1 py-0.5 rounded shrink-0"
                    :class="selectedEncoderOption.hardware ? 'bg-info/10 text-info' : 'bg-warning/10 text-warning'"
                  >
                    {{ selectedEncoderOption.backendName }}
                  </span>"""
if new_trigger_badge in t:
    print("SKIP trigger badge")
elif old_trigger_badge in t:
    t = t.replace(old_trigger_badge, new_trigger_badge, 1)
    print("OK   trigger badge")
else:
    print("FAIL trigger badge")
    sys.exit(1)

old_item = """                    <span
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
                    </span>"""
new_item = """                    <span
                      v-if="fixedBackend"
                      class="text-[10px] px-1.5 py-0.5 rounded"
                      :class="option.hardware ? 'bg-info/10 text-info' : 'bg-warning/10 text-warning'"
                    >
                      {{ option.backendName }}
                    </span>"""
if new_item in t:
    print("SKIP item badge")
elif old_item in t:
    t = t.replace(old_item, new_item, 1)
    print("OK   item badge")
else:
    print("FAIL item badge")
    sys.exit(1)

p.write_text(t)
print("done")
