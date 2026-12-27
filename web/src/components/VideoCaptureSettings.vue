<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { toast } from 'vue-sonner'
import { Loader2, RefreshCw, Save } from 'lucide-vue-next'
import { configApi, type DeviceList } from '@/api'
import { formatVideoDeviceLabel } from '@/lib/video-device-label'
import { getVideoFormatState } from '@/lib/video-format-support'
import { toConfigFps } from '@/lib/fps'
import { edidPresets } from '@/lib/edidPresets'
import { useConfigStore } from '@/stores/config'
import { useVideoDeviceConfiguration } from '@/composables/useVideoDeviceConfiguration'
import VideoInputFields from '@/components/VideoInputFields.vue'
import CaptureActivityControl from '@/components/CaptureActivityControl.vue'
import CardTitle from '@/components/SettingsCardTitle.vue'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader } from '@/components/ui/card'
import { Label } from '@/components/ui/label'
import { Switch } from '@/components/ui/switch'
import { Select, SelectTrigger, SelectValue, SelectContent, SelectItem } from '@/components/ui/select'

const props = defineProps<{ active: boolean }>()
const { t } = useI18n()
const configStore = useConfigStore()
const EMPTY_SELECT_VALUE = '__one-kvm-empty-select-value__'

const devices = ref<Pick<DeviceList, 'video' | 'loopout_supported'>>({
  video: [],
  loopout_supported: false,
})

const config = ref({
  video_device: '',
  video_format: '',
  video_width: 1920,
  video_height: 1080,
  video_fps: 30,
  video_loop_out: false,
  video_edid: '',
})

const currentEncoderBackend = computed(() => configStore.stream?.encoder || 'auto')

const defaultEdidPreset = edidPresets.find((preset) => preset.id === 'one-kvm-1080p')
const defaultEdidHex = defaultEdidPreset?.hex ?? ''
const availableEdidPresets = computed(() =>
  edidPresets.filter(
    (preset) => !preset.bridgeKind || preset.bridgeKind === selectedDevice.value?.bridge_kind,
  ),
)
const edidPresetOptions = computed(() =>
  availableEdidPresets.value.filter((preset) => preset.id !== 'one-kvm-1080p'),
)
const videoEdidChoice = ref<string>('default')
function onEdidChoiceChange(value: unknown) {
  const choice = String(value ?? '')
  videoEdidChoice.value = choice
  if (choice === 'default') {
    config.value.video_edid = defaultEdidHex
  } else if (choice !== 'custom') {
    config.value.video_edid =
      availableEdidPresets.value.find((preset) => preset.id === choice)?.hex ?? ''
  }
}

const videoDeviceSelection = computed({
  get: () => config.value.video_device,
  set: (value) => {
    config.value.video_device = value
  },
})
const videoFormatSelection = computed({
  get: () => config.value.video_format,
  set: (value) => {
    config.value.video_format = value
  },
})
const videoResolutionSelection = computed({
  get: () => `${config.value.video_width}x${config.value.video_height}`,
  set: (value) => {
    const [width, height] = value.split('x').map(Number)
    if (width && height) {
      config.value.video_width = width
      config.value.video_height = height
    }
  },
})
const videoFpsSelection = computed<number | null>({
  get: () => config.value.video_fps,
  set: (value) => {
    if (value !== null) config.value.video_fps = value
  },
})

const videoConfiguration = useVideoDeviceConfiguration({
  devices: computed(() => devices.value.video),
  selection: {
    device: videoDeviceSelection,
    format: videoFormatSelection,
    resolution: videoResolutionSelection,
    fps: videoFpsSelection,
  },
  active: computed(() => props.active),
  listenForStreamEvents: true,
  preferredFormat: (device) =>
    device.formats.find(
      (format) =>
        getVideoFormatState(format.format, 'config', currentEncoderBackend.value) !== 'unsupported',
    )?.format,
})
const {
  selectedDevice,
  isSourceFollowing,
  availableFormats,
  availableResolutions,
  availableFps,
  refreshInputStatus,
  refreshingInputStatus,
} = videoConfiguration

// RK628 与 RK3588 原生 rk_hdmirx 均支持 EDID 注入（后端按采集硬件返回 edid_supported）
const edidSupported = computed(() => selectedDevice.value?.edid_supported === true)

const availableFormatOptions = computed(() => {
  return availableFormats.value.map((format) => {
    const state = getVideoFormatState(format.format, 'config', currentEncoderBackend.value)
    return {
      ...format,
      state,
      disabled: state === 'unsupported',
    }
  })
})

const selectableFormats = computed(() => {
  return availableFormatOptions.value.filter((format) => !format.disabled)
})

watch(
  selectableFormats,
  () => {
    if (selectableFormats.value.length === 0) {
      config.value.video_format = ''
      return
    }

    const isValid = selectableFormats.value.some((f) => f.format === config.value.video_format)
    if (!isValid) {
      config.value.video_format = selectableFormats.value[0]?.format || ''
    }
  },
  { deep: true },
)

const videoSaving = ref(false)

async function loadDeviceConfig() {
  try {
    devices.value = await configApi.listDevices()
  } catch {}
}

async function load() {
  try {
    const [video] = await Promise.all([
      configStore.refreshVideo(),
      configStore.refreshStream(),
      loadDeviceConfig(),
    ])
    const savedEdid = (video.edid || '').toLowerCase()
    const defaultEdidLower = defaultEdidHex.toLowerCase()
    const isDefaultEdid = !savedEdid || (!!defaultEdidLower && savedEdid === defaultEdidLower)
    const savedPreset = availableEdidPresets.value.find(
      (preset) => preset.hex.toLowerCase() === savedEdid,
    )
    videoEdidChoice.value = isDefaultEdid ? 'default' : savedPreset ? savedPreset.id : 'custom'
    config.value = {
      video_device: video.device || '',
      video_edid: isDefaultEdid ? defaultEdidHex : video.edid || '',
      video_format: video.format || '',
      video_width: video.width || 1920,
      video_height: video.height || 1080,
      video_fps: video.fps || 30,
      video_loop_out: video.loop_out_enabled ?? false,
    }
  } catch {}
}

async function saveCapture() {
  if (videoSaving.value) return
  videoSaving.value = true
  try {
    await configStore.updateVideo(
      isSourceFollowing.value
        ? {
            device: config.value.video_device || undefined,
            ...(edidSupported.value ? { edid: config.value.video_edid } : {}),
            loop_out_enabled: config.value.video_loop_out,
          }
        : {
            device: config.value.video_device || undefined,
            format: config.value.video_format || undefined,
            width: config.value.video_width,
            height: config.value.video_height,
            fps: toConfigFps(config.value.video_fps),
            ...(edidSupported.value ? { edid: config.value.video_edid } : {}),
            loop_out_enabled: config.value.video_loop_out,
          },
    )
    toast.success(t('settingsUi.saveDone'))
  } catch (error) {
    toast.error(t('settingsUi.saveFailed'), {
      description: error instanceof Error ? error.message : undefined,
    })
  } finally {
    videoSaving.value = false
  }
}

watch(
  () => props.active,
  async (active) => {
    if (active) await load()
  },
  { immediate: true },
)
</script>

<template>
  <div v-show="active" class="space-y-4">
    <!-- Video Device Settings -->
    <Card>
      <CardHeader class="settings-card-heading"
        ><CardTitle :help="t('settings.videoSettingsDesc')">{{
          t('settings.videoSettings')
        }}</CardTitle>
        <div class="settings-card-actions">
          <Button
            variant="ghost"
            size="icon-sm"
            :aria-label="t('common.refresh')"
            @click="loadDeviceConfig"
          >
            <RefreshCw class="size-4" />
          </Button>
          <div class="settings-save-action">
            <Button :disabled="videoSaving" @click="saveCapture"
              ><Loader2 v-if="videoSaving" class="size-4 animate-spin" /><Save
                v-else
                class="size-4"
              />{{ t('settingsUi.saveCapture') }}</Button
            >
          </div>
        </div></CardHeader
      >
      <CardContent class="space-y-4">
        <div class="settings-field space-y-2">
          <Label for="video-device">{{ t('settings.videoDevice') }}</Label>
          <div class="space-y-2">
            <Select
              :model-value="config.video_device"
              @update:model-value="
                (value) => (config.video_device = value === EMPTY_SELECT_VALUE ? '' : String(value))
              "
            >
              <SelectTrigger id="video-device" class="w-full"
                ><SelectValue :placeholder="t('settings.selectDevice')"
              /></SelectTrigger>
              <SelectContent>
                <SelectItem :value="EMPTY_SELECT_VALUE">{{
                  t('settings.selectDevice')
                }}</SelectItem>
                <SelectItem v-for="dev in devices.video" :key="dev.path" :value="dev.path">{{
                  formatVideoDeviceLabel(dev)
                }}</SelectItem>
              </SelectContent>
            </Select>
          </div>
        </div>
        <VideoInputFields
          v-if="selectedDevice && selectedDevice.control_mode !== 'source_following'"
          :device="selectedDevice"
          :formats="availableFormatOptions"
          :resolutions="availableResolutions"
          :fps-options="availableFps"
          :format="config.video_format"
          :resolution="videoResolutionSelection"
          :fps="config.video_fps"
          :refreshing="refreshingInputStatus"
          @update:format="config.video_format = $event"
          @update:resolution="videoResolutionSelection = $event"
          @update:fps="config.video_fps = $event"
          @refresh="refreshInputStatus"
        />
        <CaptureActivityControl :active="active" />
        <div v-if="edidSupported" class="flex items-start gap-6 border-t border-border/60 pt-4">
          <Label for="video-edid" class="w-[180px] shrink-0 pt-2">{{ t('settingsUi.edid') }}</Label>
          <div class="min-w-0 flex-1 space-y-2">
            <Select :model-value="videoEdidChoice" @update:model-value="onEdidChoiceChange">
              <SelectTrigger id="video-edid" class="w-full">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="default">{{ t('settingsUi.edidDefault') }}</SelectItem>
                <SelectItem v-for="preset in edidPresetOptions" :key="preset.id" :value="preset.id">
                  {{ preset.name }}
                </SelectItem>
                <SelectItem value="custom">{{ t('settingsUi.edidCustom') }}</SelectItem>
              </SelectContent>
            </Select>
            <textarea
              v-if="videoEdidChoice === 'custom'"
              v-model="config.video_edid"
              rows="4"
              spellcheck="false"
              class="w-full rounded-md border border-input bg-background px-3 py-2 font-mono text-xs"
              :placeholder="t('settingsUi.edidPlaceholder')"
            />
          </div>
        </div>
        <div
          v-if="devices.loopout_supported"
          class="flex items-center gap-6 border-t border-border/60 pt-4"
        >
          <Label for="video-loop-out" class="w-[180px] shrink-0">{{ t('settingsUi.loopOut') }}</Label>
          <Switch id="video-loop-out" v-model="config.video_loop_out" />
        </div>
      </CardContent>
    </Card>
  </div>
</template>
