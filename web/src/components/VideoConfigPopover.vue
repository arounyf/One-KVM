<script setup lang="ts">
import { focusConsolePanel } from "@/composables/useConsoleAppearance"
import { ref, computed, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { toast } from 'vue-sonner'
import { Button } from '@/components/ui/button'
import { Label } from '@/components/ui/label'
import { Separator } from '@/components/ui/separator'
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from '@/components/ui/popover'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
} from '@/components/ui/select'
import { Monitor, RefreshCw, Loader2, Zap, Scale, Image } from 'lucide-vue-next'
import HelpTooltip from '@/components/HelpTooltip.vue'
import {
  configApi,
  streamApi,
  type VideoCodecInfo,
  type EncoderBackendInfo,
  type BitratePreset,
  type StreamConstraintsResponse,
  type VideoDevice,
} from '@/api'
import { getVideoFormatState, isVideoFormatSelectable } from '@/lib/video-format-support'
import { toConfigFps } from '@/lib/fps'
import { formatVideoDeviceLabel } from '@/lib/video-device-label'
import { useConfigStore } from '@/stores/config'
import { useVideoDeviceConfiguration } from '@/composables/useVideoDeviceConfiguration'
import type { VideoRotation } from '@/composables/useVideoScaling'
import VideoInputFields from '@/components/VideoInputFields.vue'
import { isWebCodecsAvailable } from '@/composables/useH264Direct'

export type VideoMode = 'mjpeg' | 'h264' | 'h265' | 'vp8' | 'vp9'

const props = defineProps<{
  open: boolean
  videoMode: VideoMode
  transport?: 'h264' | 'webrtc' | 'host'
  videoRotation: VideoRotation
  side?: 'top' | 'right' | 'bottom' | 'left'
}>()

const emit = defineEmits<{
  (e: 'update:open', value: boolean): void
  (e: 'update:videoMode', value: VideoMode): void
  (e: 'update:transport', value: 'h264' | 'webrtc' | 'host'): void
  (e: 'update:videoRotation', value: VideoRotation): void
}>()

const { t } = useI18n()

const webCodecsAvailable = isWebCodecsAvailable()
const displayMode = computed<'mjpeg' | 'webrtc' | 'direct' | 'host'>(() => {
  if (props.videoMode === 'mjpeg') return 'mjpeg'
  const transport = props.transport ?? 'webrtc'
  if (transport === 'h264') return 'direct'
  if (transport === 'host') return 'host'
  return 'webrtc'
})
function handleDisplayModeChange(value: unknown) {
  const mode = String(value ?? '')
  if (mode === 'mjpeg') {
    emit('update:transport', 'webrtc')
    handleVideoModeChange('mjpeg')
    return
  }
  if (mode === 'host') {
    if (props.videoMode === 'mjpeg') handleVideoModeChange('h264')
    emit('update:transport', 'host')
    return
  }
  if (mode === 'direct') {
    handleVideoModeChange('h264')
    emit('update:transport', 'h264')
    return
  }
  if (props.videoMode === 'mjpeg') handleVideoModeChange('h264')
  emit('update:transport', 'webrtc')
}
const configStore = useConfigStore()

// Device list
const devices = ref<VideoDevice[]>([])
const loadingDevices = ref(false)

const codecs = ref<VideoCodecInfo[]>([])
const loadingCodecs = ref(false)

// Backend list
const backends = ref<EncoderBackendInfo[]>([])
const constraints = ref<StreamConstraintsResponse | null>(null)
const currentEncoderBackend = computed(() => configStore.stream?.encoder || 'auto')
const isServiceActive = (status: string | undefined) => status === 'starting' || status === 'running'
const isRtspEnabled = computed(() => isServiceActive(configStore.rtspStatus?.service_status))
const isRustdeskEnabled = computed(() => isServiceActive(configStore.rustdeskStatus?.service_status))
const isRtspCodecLocked = computed(() => isRtspEnabled.value)
const isRustdeskWebrtcLocked = computed(() => !isRtspEnabled.value && isRustdeskEnabled.value)
const codecLockSources = computed(() => {
  if (isRtspCodecLocked.value) {
    return isRustdeskEnabled.value ? 'RTSP/RustDesk' : 'RTSP'
  }
  if (isRustdeskWebrtcLocked.value) return 'RustDesk'
  return ''
})
const codecLockMessage = computed(() => {
  if (!codecLockSources.value) return ''
  return t('actionbar.multiSourceCodecLocked', { sources: codecLockSources.value })
})
const videoParamWarningSources = computed(() => {
  if (isRtspEnabled.value && isRustdeskEnabled.value) return 'RTSP/RustDesk'
  if (isRtspEnabled.value) return 'RTSP'
  if (isRustdeskEnabled.value) return 'RustDesk'
  return ''
})
const videoParamWarningMessage = computed(() => {
  if (!videoParamWarningSources.value) return ''
  return t('actionbar.multiSourceVideoParamsWarning', { sources: videoParamWarningSources.value })
})
const isCodecLocked = computed(() => !!codecLockMessage.value)

// Browser supported codecs (WebRTC receive capabilities)
const browserSupportedCodecs = ref<Set<string>>(new Set())

// Check browser WebRTC codec support
function detectBrowserCodecSupport() {
  const supported = new Set<string>()

  // MJPEG is always supported (HTTP streaming, no WebRTC)
  supported.add('mjpeg')

  // Check WebRTC receive capabilities
  if (typeof RTCRtpReceiver !== 'undefined' && RTCRtpReceiver.getCapabilities) {
    const capabilities = RTCRtpReceiver.getCapabilities('video')
    if (capabilities?.codecs) {
      for (const codec of capabilities.codecs) {
        const mimeType = codec.mimeType.toLowerCase()
        if (mimeType.includes('h264') || mimeType.includes('avc')) {
          supported.add('h264')
        }
        if (mimeType.includes('h265') || mimeType.includes('hevc')) {
          supported.add('h265')
        }
        if (mimeType.includes('vp8')) {
          supported.add('vp8')
        }
        if (mimeType.includes('vp9')) {
          supported.add('vp9')
        }
        if (mimeType.includes('av1')) {
          supported.add('av1')
        }
      }
    }
  } else {
    supported.add('h264')
    supported.add('vp8')
    supported.add('vp9')
  }

  browserSupportedCodecs.value = supported
  console.info('[VideoConfig] Browser supported codecs:', Array.from(supported))
}

// Check if a codec is supported by browser
const isBrowserSupported = (codecId: string): boolean => {
  if (codecId === 'mjpeg') return true
  return browserSupportedCodecs.value.has(codecId)
}

const getFormatState = (formatName: string) =>
  getVideoFormatState(formatName, props.videoMode, currentEncoderBackend.value)

const isFormatUnsupported = (formatName: string): boolean =>
  getFormatState(formatName) === 'unsupported'

// Translate backend name for display
const selectedDevice = ref<string>('')
const selectedFormat = ref<string>('')
const selectedResolution = ref<string>('')
const selectedFps = ref<number | null>(30)
const selectedBitratePreset = ref<'Speed' | 'Balanced' | 'Quality'>('Balanced')
watch(
  () => configStore.stream?.bitrate_preset,
  preset => {
    if (preset && preset.type !== 'Custom') {
      selectedBitratePreset.value = preset.type
    }
  },
  { immediate: true },
)
const isDirty = ref(false)

const videoConfiguration = useVideoDeviceConfiguration({
  devices,
  selection: {
    device: selectedDevice,
    format: selectedFormat,
    resolution: selectedResolution,
    fps: selectedFps,
  },
  active: computed(() => props.open),
  listenForStreamEvents: true,
  preferredFormat: device => device.formats.find(format =>
    isVideoFormatSelectable(format.format, props.videoMode, currentEncoderBackend.value),
  )?.format,
})
const {
  selectedDevice: selectedDeviceInfo,
  isSourceFollowing,
  availableFormats,
  availableResolutions,
  availableFps,
  refreshInputStatus,
  refreshingInputStatus,
} = videoConfiguration

const applying = ref(false)
const applyingBitrate = ref(false)

const currentConfig = computed(() => ({
  device: configStore.video?.device || '',
  format: configStore.video?.format || '',
  width: configStore.video?.width || 1920,
  height: configStore.video?.height || 1080,
  fps: configStore.video?.fps || 30,
}))

const buttonText = computed(() => t('actionbar.videoConfig'))
const videoRotationOptions: VideoRotation[] = [0, 90, 180, 270]

const availableFormatOptions = computed(() => {
  return availableFormats.value.map(format => ({
    ...format,
    state: getFormatState(format.format),
    disabled: isFormatUnsupported(format.format),
  }))
})

interface EncoderOption {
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

// Direct H.264 固定为 H.264，只展示实际使用的后端
const directBackendName = computed(() => {
  const fixed = fixedBackend.value
  if (fixed) return fixed.name
  const codecBackend = codecs.value.find(codec => codec.id === 'h264')?.backend
  if (!codecBackend) return ''
  const found = backends.value.find(backend => backend.id === codecBackend)
  return found ? found.name : String(codecBackend).toUpperCase()
})

async function handleEncoderChange(value: unknown) {
  const codecId = String(value ?? '')
  if (!codecId) return
  if (isRtspCodecLocked.value) {
    toast.warning(codecLockMessage.value)
    return
  }
  handleVideoModeChange(codecId)
}

// Load devices
async function loadDevices() {
  loadingDevices.value = true
  try {
    const result = await configApi.listDevices()
    devices.value = result.video
  } catch (e) {
    console.info('[VideoConfig] Failed to load devices')
    toast.error(t('config.loadDevicesFailed'))
  } finally {
    loadingDevices.value = false
  }
}

// Load available codecs and backends
async function loadCodecs() {
  loadingCodecs.value = true
  try {
    const result = await streamApi.getCodecs()
    codecs.value = result.codecs
    backends.value = result.backends || []
  } catch (e) {
    console.info('[VideoConfig] Failed to load codecs')
    codecs.value = [
      { id: 'mjpeg', name: 'MJPEG / HTTP', protocol: 'http', hardware: false, backend: 'software', available: true },
      { id: 'h264', name: 'H.264', protocol: 'webrtc', hardware: false, backend: 'software', available: true },
    ]
  } finally {
    loadingCodecs.value = false
  }
}

async function loadConstraints() {
  try {
    constraints.value = await streamApi.getConstraints()
  } catch {
    constraints.value = null
  }
}

function initializeFromCurrent() {
  const config = currentConfig.value
  selectedDevice.value = config.device
  selectedFormat.value = config.format
  selectedResolution.value = `${config.width}x${config.height}`
  selectedFps.value = config.fps
  isDirty.value = false
}

function syncFromCurrentIfChanged() {
  const config = currentConfig.value
  const nextResolution = `${config.width}x${config.height}`

  if (selectedDevice.value === config.device
      && selectedFormat.value === config.format
      && selectedResolution.value === nextResolution
      && selectedFps.value === config.fps) {
    return
  }

  selectedDevice.value = config.device
  selectedFormat.value = config.format
  selectedResolution.value = nextResolution
  selectedFps.value = config.fps
  isDirty.value = false
}

function handleVideoModeChange(mode: unknown) {
  if (typeof mode !== 'string') return

  if (isRtspCodecLocked.value) {
    toast.warning(codecLockMessage.value)
    return
  }

  if (isRustdeskWebrtcLocked.value && mode === 'mjpeg') {
    toast.warning(codecLockMessage.value)
    return
  }

  if (constraints.value?.allowed_codecs?.length && !constraints.value.allowed_codecs.includes(mode)) {
    toast.error(constraints.value.reason || t('actionbar.selectMode'))
    return
  }

  emit('update:videoMode', mode as VideoMode)
}

function findFirstSelectableFormat(
  formats: VideoDevice['formats'],
): VideoDevice['formats'][number] | undefined {
  return formats.find(format =>
    isVideoFormatSelectable(format.format, props.videoMode, currentEncoderBackend.value),
  )
}

function clearFormatSelection() {
  selectedFormat.value = ''
  selectedResolution.value = ''
  selectedFps.value = 30
}

function selectFormatWithDefaults(format: string) {
  if (isFormatUnsupported(format)) return

  selectedFormat.value = format

  const formatData = availableFormats.value.find(f => f.format === format)
  const resolution = formatData?.resolutions[0]
  if (!resolution) {
    selectedResolution.value = ''
    selectedFps.value = 30
    return
  }

  selectedResolution.value = `${resolution.width}x${resolution.height}`
  selectedFps.value = resolution.fps[0] || 30
}

// Handle device change
function handleDeviceChange(devicePath: unknown) {
  if (typeof devicePath !== 'string') return
  selectedDevice.value = devicePath
  isDirty.value = true

  const device = devices.value.find(d => d.path === devicePath)
  if (device?.control_mode === 'source_following') {
    clearFormatSelection()
    return
  }
  const format = device ? findFirstSelectableFormat(device.formats) : undefined
  if (!format) {
    clearFormatSelection()
    return
  }

  selectFormatWithDefaults(format.format)
}

function handleFormatChange(format: unknown) {
  if (typeof format !== 'string') return
  if (isFormatUnsupported(format)) return

  selectFormatWithDefaults(format)
  isDirty.value = true
}

function handleResolutionChange(resolution: unknown) {
  if (typeof resolution !== 'string') return
  selectedResolution.value = resolution
  isDirty.value = true

  const resolutionData = availableResolutions.value.find(
    r => `${r.width}x${r.height}` === resolution
  )
  if (resolutionData?.fps[0]) {
    selectedFps.value = resolutionData.fps[0]
  }
}

function handleFpsChange(fps: unknown) {
  if (typeof fps !== 'string' && typeof fps !== 'number') return
  selectedFps.value = typeof fps === 'string' ? Number(fps) : fps
  isDirty.value = true
}

async function applyBitratePreset(preset: 'Speed' | 'Balanced' | 'Quality') {
  if (applyingBitrate.value) return
  applyingBitrate.value = true
  try {
    const bitratePreset: BitratePreset = { type: preset }
    await streamApi.setBitratePreset(bitratePreset)
  } catch (e) {
    console.info('[VideoConfig] Failed to apply bitrate preset:', e)
    toast.error(t('actionbar.bitrateApplyFailed'))
  } finally {
    applyingBitrate.value = false
  }
}

function handleBitratePresetChange(preset: 'Speed' | 'Balanced' | 'Quality') {
  selectedBitratePreset.value = preset
  if (props.videoMode !== 'mjpeg') {
    applyBitratePreset(preset)
  }
}

async function applyVideoConfig() {
  const [width, height] = selectedResolution.value.split('x').map(Number)

  applying.value = true
  try {
    await configStore.updateVideo(isSourceFollowing.value
      ? { device: selectedDevice.value }
      : {
          device: selectedDevice.value,
          format: selectedFormat.value,
          width,
          height,
          fps: toConfigFps(selectedFps.value ?? 30),
        })

    isDirty.value = false
    // Stream state will be updated via WebSocket system.device_info event
  } catch (e) {
    console.info('[VideoConfig] Failed to apply config:', e)
  } finally {
    applying.value = false
  }
}

watch(() => props.open, (isOpen) => {
  if (!isOpen) {
    isDirty.value = false
    return
  }

  // Detect browser codec support on first open
  if (browserSupportedCodecs.value.size === 0) {
    detectBrowserCodecSupport()
  }
  // Load devices on first open
  if (devices.value.length === 0) {
    loadDevices()
  }
  // Load codecs and backends on first open
  if (codecs.value.length === 0) {
    loadCodecs()
  }

  loadConstraints()

  Promise.all([
    configStore.refreshVideo(),
    configStore.refreshStream(),
    configStore.refreshRtspStatus(),
    configStore.refreshRustdeskStatus(),
  ]).then(() => {
    initializeFromCurrent()
  }).catch(() => {
    initializeFromCurrent()
  })
})

// Sync selected values when backend config changes (e.g., auto format switch on mode change)
watch(currentConfig, () => {
  if (applying.value) return
  if (props.open && isDirty.value) return
  syncFromCurrentIfChanged()
}, { deep: true })

watch(
  [availableFormatOptions, () => props.videoMode, currentEncoderBackend],
  () => {
    if (!selectedDevice.value) return

    const currentFormat = availableFormatOptions.value.find(
      format => format.format === selectedFormat.value,
    )
    if (currentFormat && !currentFormat.disabled) {
      return
    }

    const fallback = availableFormatOptions.value.find(format => !format.disabled)
    if (!fallback) {
      clearFormatSelection()
      return
    }

    selectFormatWithDefaults(fallback.format)
  },
  { deep: true },
)
</script>

<template>
  <Popover :open="open" @update:open="emit('update:open', $event)">
    <PopoverTrigger as-child>
      <Button
        variant="ghost"
        size="sm"
        class="size-8 sm:w-auto p-0 sm:px-2 sm:gap-1.5 text-xs"
        :aria-label="buttonText"
        :title="buttonText"
      >
        <Monitor class="size-3.5 sm:size-4" />
        <span class="hidden sm:inline">{{ buttonText }}</span>
      </Button>
    </PopoverTrigger>
    <PopoverContent
      @open-auto-focus="focusConsolePanel"
      class="console-config-panel w-[min(320px,92vw)] p-3"
      align="start"
      :side="props.side ?? 'bottom'"
    >
      <div class="space-y-3">
        <h4 class="text-sm font-medium">{{ t('actionbar.videoConfig') }}</h4>

        <Separator />

        <!-- Stream Settings Section -->
        <div class="space-y-3">
          <h5 class="text-xs font-medium text-muted-foreground">{{ t('actionbar.streamSettings') }}</h5>

          <!-- Video Mode: MJPEG / WebRTC / Direct H.264 -->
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
                  {{ displayMode === 'mjpeg' ? 'MJPEG'
                    : displayMode === 'direct' ? t('actionbar.modeDirect')
                    : displayMode === 'host' ? t('actionbar.modeWebrtcDirect')
                    : 'WebRTC' }}
                </span>
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="mjpeg" class="text-xs">MJPEG</SelectItem>
                <SelectItem value="webrtc" class="text-xs">WebRTC</SelectItem>
                <SelectItem value="host" class="text-xs">{{ t('actionbar.modeWebrtcDirect') }}</SelectItem>
                <SelectItem value="direct" class="text-xs" :disabled="!webCodecsAvailable">
                  {{ t('actionbar.modeDirect') }}
                </SelectItem>
              </SelectContent>
            </Select>
          </div>

          <!-- Encoder (MJPEG 模式不需要) -->
          <div v-if="displayMode !== 'mjpeg'" class="space-y-2">
            <div class="flex items-center gap-1">
              <Label class="text-xs text-muted-foreground">{{ t('actionbar.codec') }}</Label>
              <HelpTooltip :content="t('actionbar.videoModeHint')" icon-size="sm" side="right" />
            </div>
            <div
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
            >
              <SelectTrigger size="sm" class="w-full text-xs">
                <div v-if="selectedEncoderOption" class="flex items-center gap-1.5 truncate">
                  <span class="truncate">{{ selectedEncoderOption.name }}</span>
                  <span
                    v-if="fixedBackend"
                    class="text-[10px] px-1 py-0.5 rounded shrink-0"
                    :class="selectedEncoderOption.hardware ? 'bg-info/10 text-info' : 'bg-warning/10 text-warning'"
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
                  class="text-xs"
                >
                  <div class="flex items-center gap-2">
                    <span>{{ option.name }}</span>
                    <span
                      v-if="fixedBackend"
                      class="text-[10px] px-1.5 py-0.5 rounded"
                      :class="option.hardware ? 'bg-info/10 text-info' : 'bg-warning/10 text-warning'"
                    >
                      {{ option.backendName }}
                    </span>
                  </div>
                </SelectItem>
              </SelectContent>
            </Select>
            <p v-if="isCodecLocked" class="text-xs text-warning">
              {{ codecLockMessage }}
            </p>
          </div>

          <!-- Display Rotation -->
          <div class="space-y-2">
            <Label class="text-xs text-muted-foreground">{{ t('actionbar.videoRotation') }}</Label>
            <div class="grid grid-cols-4 gap-1.5">
              <Button
                v-for="rotation in videoRotationOptions"
                :key="rotation"
                variant="outline"
                size="sm"
                :class="[
                  'h-8 px-1 text-xs tabular-nums',
                  props.videoRotation === rotation && 'border-primary bg-primary/10',
                ]"
                :aria-pressed="props.videoRotation === rotation"
                @click="emit('update:videoRotation', rotation)"
              >
                {{ rotation }}°
              </Button>
            </div>
          </div>

          <!-- Bitrate Preset - Only shown for WebRTC modes -->
          <div v-if="props.videoMode !== 'mjpeg'" class="space-y-2">
            <div class="flex items-center gap-1">
              <Label class="text-xs text-muted-foreground">{{ t('actionbar.bitratePreset') }}</Label>
              <HelpTooltip :content="t('help.videoBitratePreset')" icon-size="sm" />
            </div>
            <div class="grid grid-cols-3 gap-1.5">
              <Button
                :variant="selectedBitratePreset === 'Speed' ? 'secondary' : 'outline'"
                size="sm"
                class="h-auto py-1.5 px-2 flex flex-col items-center gap-0.5"
                :class="selectedBitratePreset === 'Speed' ? 'border-primary shadow-inner' : ''"
                :aria-pressed="selectedBitratePreset === 'Speed'"
                :disabled="applyingBitrate"
                @click="handleBitratePresetChange('Speed')"
              >
                <Zap class="size-3.5" />
                <span class="text-[10px] font-medium">{{ t('actionbar.bitrateSpeed') }}</span>
              </Button>
              <Button
                :variant="selectedBitratePreset === 'Balanced' ? 'secondary' : 'outline'"
                size="sm"
                class="h-auto py-1.5 px-2 flex flex-col items-center gap-0.5"
                :class="selectedBitratePreset === 'Balanced' ? 'border-primary shadow-inner' : ''"
                :aria-pressed="selectedBitratePreset === 'Balanced'"
                :disabled="applyingBitrate"
                @click="handleBitratePresetChange('Balanced')"
              >
                <Scale class="size-3.5" />
                <span class="text-[10px] font-medium">{{ t('actionbar.bitrateBalanced') }}</span>
              </Button>
              <Button
                :variant="selectedBitratePreset === 'Quality' ? 'secondary' : 'outline'"
                size="sm"
                class="h-auto py-1.5 px-2 flex flex-col items-center gap-0.5"
                :class="selectedBitratePreset === 'Quality' ? 'border-primary shadow-inner' : ''"
                :aria-pressed="selectedBitratePreset === 'Quality'"
                :disabled="applyingBitrate"
                @click="handleBitratePresetChange('Quality')"
              >
                <Image class="size-3.5" />
                <span class="text-[10px] font-medium">{{ t('actionbar.bitrateQuality') }}</span>
              </Button>
            </div>
          </div>

        </div>

        <!-- Device Settings Section -->
        <Separator />

        <div class="space-y-3">
          <p v-if="videoParamWarningMessage" class="text-xs text-warning">
            {{ videoParamWarningMessage }}
          </p>

          <div class="flex items-center justify-between">
            <h5 class="text-xs font-medium text-muted-foreground">{{ t('actionbar.deviceSettings') }}</h5>
            <Button
              variant="ghost"
              size="icon-xs"
              :disabled="loadingDevices"
              @click="loadDevices"
            >
              <RefreshCw :class="['size-3.5', loadingDevices && 'animate-spin']" />
            </Button>
          </div>

          <!-- Device Selection -->
          <div class="space-y-2">
            <Label class="text-xs text-muted-foreground">{{ t('actionbar.videoDevice') }}</Label>
            <Select
              :model-value="selectedDevice"
              @update:model-value="handleDeviceChange"
              :disabled="loadingDevices || devices.length === 0"
            >
              <SelectTrigger size="sm" class="w-full text-xs">
                <span v-if="selectedDeviceInfo" class="min-w-0 truncate">
                  {{ formatVideoDeviceLabel(selectedDeviceInfo) }}
                </span>
                <span v-else class="text-muted-foreground">
                  {{ loadingDevices ? t('common.loading') : t('actionbar.selectDevice') }}
                </span>
              </SelectTrigger>
              <SelectContent class="max-w-[min(360px,calc(100vw-2rem))]">
                <SelectItem
                  v-for="device in devices"
                  :key="device.path"
                  :value="device.path"
                  class="text-xs"
                >
                  <span class="block min-w-0 truncate" :title="formatVideoDeviceLabel(device)">
                    {{ formatVideoDeviceLabel(device) }}
                  </span>
                </SelectItem>
              </SelectContent>
            </Select>
          </div>

          <VideoInputFields
            v-if="selectedDeviceInfo"
            compact
            :device="selectedDeviceInfo"
            :formats="availableFormatOptions"
            :resolutions="availableResolutions"
            :fps-options="availableFps"
            :format="selectedFormat"
            :resolution="selectedResolution"
            :fps="selectedFps"
            :refreshing="refreshingInputStatus"
            @update:format="handleFormatChange"
            @update:resolution="handleResolutionChange"
            @update:fps="handleFpsChange"
            @refresh="refreshInputStatus"
          />

          <!-- Apply Button -->
          <Button
            size="sm"
            class="w-full text-xs"
            :disabled="applying || !selectedDevice || (!isSourceFollowing && !selectedFormat)"
            @click="applyVideoConfig"
          >
            <Loader2 v-if="applying" class="size-3.5 mr-1.5 animate-spin" />
            <span>{{ applying ? t('actionbar.applying') : t('common.apply') }}</span>
          </Button>
          </div>
      </div>
    </PopoverContent>
  </Popover>
</template>
