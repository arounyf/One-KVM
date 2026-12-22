<script setup lang="ts">
import { ref, onMounted, onUnmounted, onActivated, onDeactivated, computed, watch, nextTick } from 'vue'
import { useI18n } from 'vue-i18n'
import { useElementSize } from '@vueuse/core'
import { useRouter } from 'vue-router'
import { useSystemStore } from '@/stores/system'
import { useConfigStore } from '@/stores/config'
import { useAuthStore } from '@/stores/auth'
import { useWebSocket } from '@/composables/useWebSocket'
import { useConsoleEvents } from '@/composables/useConsoleEvents'
import { useHidWebSocket } from '@/composables/useHidWebSocket'
import { useWebRTC } from '@/composables/useWebRTC'
import { useH264Direct, isWebCodecsAvailable } from '@/composables/useH264Direct'
import { useVideoSession } from '@/composables/useVideoSession'
import { useVideoScaling, type VideoRotation } from '@/composables/useVideoScaling'
import { useFeatureVisibility } from '@/composables/useFeatureVisibility'
import { useTheme } from '@/composables/useTheme'
import { useConsoleLayout } from '@/composables/useConsoleLayout'
import { getUnifiedAudio } from '@/composables/useUnifiedAudio'
import { getMicrophone } from '@/composables/useMicrophone'
import { streamApi, hidApi, atxApi, atxConfigApi, authApi, uacApi } from '@/api'
import { CanonicalKey, HidBackend } from '@/types/generated'
import type { HidKeyboardEvent, HidMouseEvent } from '@/types/hid'
import { keyboardEventToCanonicalKey, updateModifierMaskForKey } from '@/lib/keyboardMappings'
import { executeKeyboardShortcut, type KeyboardShortcut } from '@/lib/keyboardShortcuts'
import { toast } from 'vue-sonner'
import { generateUUID } from '@/lib/utils'
import { formatFpsValue } from '@/lib/fps'
import { getHidStatus } from '@/lib/hidStatus'
import { videoDebugLog } from '@/lib/debugLog'
import { formatVideoDeviceLabel } from '@/lib/video-device-label'
import { isAudioDeviceLostStateReason, isAudioStreamDeviceLostPayload } from '@/lib/streamSignal'
import type { StreamDeviceLostEventData, StreamStateChangedEventData } from '@/types/websocket'
import type { VideoMode } from '@/components/VideoConfigPopover.vue'

import StatusCard, { type StatusDetail, type ConnectionStatus } from '@/components/StatusCard.vue'
import ActionBar from '@/components/ActionBar.vue'
import ConsoleHeaderActions from '@/components/ConsoleHeaderActions.vue'
import { provideConsoleAppearance } from '@/composables/useConsoleAppearance'
import ConsoleStatusSummary, { type ConsoleStatusItem } from '@/components/ConsoleStatusSummary.vue'
import VirtualKeyboard from '@/components/VirtualKeyboard.vue'
import InfoBar from '@/components/InfoBar.vue'
import StatsSheet from '@/components/StatsSheet.vue'
import TerminalDialog from '@/components/TerminalDialog.vue'
import KeyboardShortcutsPanel from '@/components/KeyboardShortcutsPanel.vue'
import LanguageToggleButton from '@/components/LanguageToggleButton.vue'
import BrandMark from '@/components/BrandMark.vue'
import { Button } from '@/components/ui/button'
import { Spinner } from '@/components/ui/spinner'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogFooter,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  MonitorOff,
  RefreshCw,
  LogOut,
  Sun,
  Moon,
  ChevronDown,
  KeyRound,
  Loader2,
  Settings,
  X,
} from 'lucide-vue-next'

const { t, te } = useI18n()
const router = useRouter()
const systemStore = useSystemStore()
const configStore = useConfigStore()
const authStore = useAuthStore()
const { connected: wsConnected, networkError: wsNetworkError } = useWebSocket()
const hidWs = useHidWebSocket()
const webrtc = useWebRTC()
const unifiedAudio = getUnifiedAudio()
const microphone = getMicrophone()
const uacEnabled = ref(false)
const microphoneTransferEnabled = computed(() => (
  systemStore.platform?.otg.available === true
  && uacEnabled.value && configStore.hid?.backend === HidBackend.Otg
))
const videoSession = useVideoSession()

const consoleEvents = useConsoleEvents({
  onStreamConfigChanging: handleStreamConfigChanging,
  onStreamConfigApplied: handleStreamConfigApplied,
  onStreamStatsUpdate: handleStreamStatsUpdate,
  onStreamModeChanged: handleStreamModeChanged,
  onStreamModeSwitching: handleStreamModeSwitching,
  onStreamModeReady: handleStreamModeReady,
  onWebRTCReady: handleWebRTCReady,
  onStreamStateChanged: handleStreamStateChanged,
  onStreamDeviceLost: handleStreamDeviceLost,
  onStreamRecovered: handleStreamRecovered,
  onDeviceInfo: handleDeviceInfo,
})

const videoMode = ref<VideoMode>('mjpeg')
const VIDEO_ROTATIONS: VideoRotation[] = [0, 90, 180, 270]
const storedVideoRotation = Number(localStorage.getItem('videoRotation'))
const videoRotation = ref<VideoRotation>(
  VIDEO_ROTATIONS.includes(storedVideoRotation as VideoRotation)
    ? storedVideoRotation as VideoRotation
    : 0,
)

function setVideoRotation(rotation: VideoRotation) {
  if (!VIDEO_ROTATIONS.includes(rotation)) return
  videoRotation.value = rotation
  localStorage.setItem('videoRotation', String(rotation))
}

const videoRef = ref<HTMLImageElement | null>(null)
const webrtcVideoRef = ref<HTMLVideoElement | null>(null)
const h264CanvasRef = ref<HTMLCanvasElement | null>(null)
const storedTransport = typeof localStorage !== 'undefined'
  ? localStorage.getItem('videoTransport')
  : null
// 只有显式选择 h264/host 才偏离原生 WebRTC；旧值 auto 归一为 webrtc
const directTransport = ref<'h264' | 'webrtc' | 'host'>(
  storedTransport === 'h264' || storedTransport === 'host' ? storedTransport : 'webrtc',
)
try {
  if (storedTransport && storedTransport !== directTransport.value) {
    localStorage.setItem('videoTransport', directTransport.value)
  }
} catch {
  /* ignore */
}
const useDirectH264 = computed(
  () =>
    videoMode.value !== 'mjpeg' &&
    isWebCodecsAvailable() &&
    // 私有/overlay 默认走 WebRTC host-only；直连必须手动选择
    directTransport.value === 'h264',
)
const h264Direct = useH264Direct(h264CanvasRef)
const videoContainerRef = ref<HTMLDivElement | null>(null)
const isFullscreen = ref(false)
const videoLoading = ref(true)
const videoError = ref(false)
const videoErrorMessage = ref('')
const videoRestarting = ref(false)
const webrtcElementUsable = ref(false)
const mjpegFrameReceived = ref(false)
let recoveryEventHandled = false
// 当前 WebRTC 接收端实际解码的源分辨率；源端热切分辨率后，Chrome 的
// 自适应抖动缓冲会把延迟抬高到 50~100ms 并缓慢衰减，只有重建 PeerConnection
// （相当于只刷新视频会话、不刷新整页）才能立即恢复低延迟。
let lastWebRTCResolution: { width: number; height: number } | null = null
// 上一次由后端确认/已重置过的采集分辨率。只在 stream.config_applied 和首次
// 可用帧时更新；不能用 <video> 当前尺寸做比较，否则源端切换时 <video>
// 的 resize 事件可能先于 config_applied 把尺寸改成新分辨率，导致漏判。
let lastAppliedCaptureResolution: { width: number; height: number } | null = null
let webrtcSourceResetInFlight = false
let streamRecoveredRebindFallbackTimer: number | null = null

/** From `stream.state_changed`: ok | no_signal | device_lost | device_busy */
type StreamSignalState = 'ok' | 'no_signal' | 'device_lost' | 'device_busy'
const streamSignalState = ref<StreamSignalState>('ok')
const streamSignalReason = ref<string | null>(null)
const streamNextRetryMs = ref<number | null>(null)

const {
  workspaceRef: videoWorkspaceRef,
  scaleMode: videoScaleMode,
  sourceSize: videoSourceSize,
  sourceSizeAvailable,
  stageClass: videoStageClass,
  containerStyle: videoContainerStyle,
  contentStyle: videoContentStyle,
  updateSourceSize: updateVideoSourceSize,
  clearSourceSize: clearVideoSourceSize,
  setScaleMode: setVideoScaleMode,
} = useVideoScaling({ rotation: videoRotation })

// H.264 直连:把解码尺寸同步给缩放逻辑;失败时自动回落 WebRTC
watch(
  () => [h264Direct.stats.value.width, h264Direct.stats.value.height, h264Direct.state.value] as const,
  ([width, height, state]) => {
    if (streamSignalState.value === 'ok' && width >= 160 && height >= 90) {
      videoSourceSize.value = { width, height }
    }
    if (state === 'connected') {
      videoLoading.value = false
      videoError.value = false
    }
    if (
      sourceSwitchAwaitingFrame.value
      && streamSignalState.value === 'ok'
      && state === 'connected'
      && width >= 160
      && height >= 90
    ) {
      finishSourceSwitchTransition()
    }
    if (state === 'failed' && useDirectH264.value) {
      console.warn('[h264-direct] failed, falling back to WebRTC')
      directTransport.value = 'webrtc'
      void connectWebRTCSerial('h264-direct-fallback')
    }
  },
)

watch(
  () => h264Direct.stats.value.fps,
  (fps) => {
    if (useDirectH264.value) backendFps.value = fps
  },
)

const backendFps = ref(0)
// 服务端采集层帧率（V4L2 出队计数，USB/CSI/任意编码器通用）
const serverCaptureFps = ref(0)
const serverEncodedFps = ref(0)
const liveFps = computed(() => (serverCaptureFps.value > 0 ? serverCaptureFps.value : backendFps.value))

let serverFpsTimer: ReturnType<typeof setInterval> | undefined
async function refreshServerFps() {
  try {
    const status = await streamApi.status()
    if (status.state === 'streaming') {
      serverCaptureFps.value = Number(status.capture_fps ?? 0)
      serverEncodedFps.value = Number(status.fps ?? 0)
    } else {
      serverCaptureFps.value = 0
      serverEncodedFps.value = 0
    }
  } catch {
    // 轮询失败保持上一次值，避免界面闪烁
  }
}

interface ClientStat {
  id: string
  fps: number
  connected_secs: number
}
const clientsStats = ref<Record<string, ClientStat>>({})

const myClientId = generateUUID()

const mouseMode = ref<'absolute' | 'relative'>('absolute')
const pressedKeys = ref<CanonicalKey[]>([])
const keyboardLed = computed(() => ({
  capsLock: systemStore.hid?.ledState.capsLock ?? false,
  numLock: systemStore.hid?.ledState.numLock ?? false,
  scrollLock: systemStore.hid?.ledState.scrollLock ?? false,
}))
const keyboardLedEnabled = computed(() => systemStore.hid?.keyboardLedsEnabled ?? false)
const keyboardLockPending = ref(false)
const shortcutBusy = ref(false)
let shortcutController: AbortController | null = null
const activeModifierMask = ref(0)
const mousePosition = ref({ x: 0, y: 0 })
const lastMousePosition = ref({ x: 0, y: 0 })
const isPointerLocked = ref(false)

const localCrosshairPos = ref<{ x: number; y: number } | null>(null)

interface TouchPointerState {
  pointerId: number
  mode: 'absolute' | 'relative'
  startX: number
  startY: number
  lastX: number
  lastY: number
  maxDistanceSquared: number
  longPressTimer: ReturnType<typeof setTimeout> | null
  leftButtonDown: boolean
  doubleTapCandidate: boolean
}

interface PendingTouchTap {
  mode: 'absolute' | 'relative'
  x: number
  y: number
  timestamp: number
  timer: ReturnType<typeof setTimeout> | null
}

const TOUCH_TAP_MOVE_THRESHOLD_PX = 8
const TOUCH_LONG_PRESS_MS = 450
const TOUCH_DOUBLE_TAP_MS = 300
const TOUCH_DOUBLE_TAP_DISTANCE_PX = 24
let touchPointer: TouchPointerState | null = null
let pendingTouchTap: PendingTouchTap | null = null

const DEFAULT_MOUSE_MOVE_SEND_INTERVAL_MS = 8
let mouseMoveSendIntervalMs = DEFAULT_MOUSE_MOVE_SEND_INTERVAL_MS
let mouseFlushTimer: ReturnType<typeof setTimeout> | null = null
let lastMouseMoveSendTime = 0
let pendingMouseMove: { type: 'move' | 'move_abs'; x: number; y: number } | null = null
let accumulatedDelta = { x: 0, y: 0 }

const cursorVisible = ref(localStorage.getItem('hidShowCursor') !== 'false')
let interactionListenersBound = false
const isConsoleActive = ref(false)

function syncMouseModeFromConfig() {
  const mouseAbsolute = configStore.hid?.mouse_absolute
  if (typeof mouseAbsolute !== 'boolean') return
  const nextMode: 'absolute' | 'relative' = mouseAbsolute && configStore.hid?.backend !== 'bluetooth' ? 'absolute' : 'relative'
  if (mouseMode.value !== nextMode) {
    resetTouchInput()
    mouseMode.value = nextMode
  }
}

const virtualKeyboardVisible = ref(false)
const virtualKeyboardAttached = ref(true)
type RightDockPanel = 'stats' | 'shortcuts'
const rightDockPanel = ref<RightDockPanel | null>(null)
const statsSheetOpen = computed(() => rightDockPanel.value === 'stats')
const shortcutsPanelOpen = computed(() => rightDockPanel.value === 'shortcuts')
const consoleRowRef = ref<HTMLDivElement | null>(null)
const { width: consoleRowWidth, height: consoleRowHeight } = useElementSize(consoleRowRef)

const CONSOLE_VIDEO_GUTTER = 24
const CONSOLE_VIDEO_RIGHT_GAP = 24
const CONSOLE_DOCK_MIN = 240
const CONSOLE_DOCK_MAX = 720
const PANEL_DOCK_MAX = 352
const MANUAL_DOCK_MIN = 280
const MANUAL_DOCK_MAX = 960
const manualDockWidth = ref<number | null>(
  Number(localStorage.getItem('consoleDockWidth')) || null,
)
function startDockResize(event: PointerEvent) {
  const host = (event.currentTarget as HTMLElement).parentElement
  if (!host) return
  const target = event.currentTarget as HTMLElement
  const startX = event.clientX
  const startWidth = host.getBoundingClientRect().width
  target.setPointerCapture(event.pointerId)
  const move = (e: PointerEvent) => {
    const raw = startWidth + (startX - e.clientX)
    const max = Math.min(MANUAL_DOCK_MAX, Math.max(MANUAL_DOCK_MIN, consoleRowWidth.value * 0.75))
    manualDockWidth.value = Math.round(Math.min(max, Math.max(MANUAL_DOCK_MIN, raw)))
  }
  const up = () => {
    target.removeEventListener('pointermove', move)
    target.removeEventListener('pointerup', up)
    if (manualDockWidth.value) {
      try { localStorage.setItem('consoleDockWidth', String(manualDockWidth.value)) } catch { /* ignore */ }
    }
  }
  target.addEventListener('pointermove', move)
  target.addEventListener('pointerup', up)
}
function resetDockWidth() {
  manualDockWidth.value = null
  try { localStorage.removeItem('consoleDockWidth') } catch { /* ignore */ }
}

// 视频先按行高做等比缩放，剩下的宽度全给右栏。
// 打开右栏时视频保持满高，宽度不够时按比例缩小。
const closingDockWidth = ref('0px')
const rightDockWidth = computed(() => {
  if (!rightDockPanel.value) return closingDockWidth.value
  if (manualDockWidth.value) return `${manualDockWidth.value}px`
  const size = videoSourceSize.value
  const rowWidth = consoleRowWidth.value
  const rowHeight = consoleRowHeight.value
  if (rowWidth <= 0 || rowHeight <= 0) return `${PANEL_DOCK_MAX}px`

  // 无画面时按 16:9（1080p）占位计算，与有画面时保持一致宽度
  const quarterTurn = videoRotation.value === 90 || videoRotation.value === 270
  const fallbackWidth = 1920
  const fallbackHeight = 1080
  const sourceWidth = quarterTurn
    ? (size?.height ?? fallbackHeight)
    : (size?.width ?? fallbackWidth)
  const sourceHeight = quarterTurn
    ? (size?.width ?? fallbackWidth)
    : (size?.height ?? fallbackHeight)
  const idealVideoWidth = rowHeight * (sourceWidth / sourceHeight)
  const available = rowWidth - idealVideoWidth
    - CONSOLE_VIDEO_GUTTER - CONSOLE_VIDEO_RIGHT_GAP
  const width = Math.min(CONSOLE_DOCK_MAX, Math.max(CONSOLE_DOCK_MIN, available))
  const capped = Math.min(width, PANEL_DOCK_MAX)
  return `${Math.round(capped)}px`
})
const showConnectionStats = computed(() => videoMode.value !== 'mjpeg')
const virtualKeyboardConsumerEnabled = computed(() => {
  const hid = configStore.hid
  if (!hid) return true
  if (hid.backend !== HidBackend.Otg) return true
  return hid.otg_functions?.consumer !== false
})

const changePasswordDialogOpen = ref(false)
const currentPassword = ref('')
const newPassword = ref('')
const confirmPassword = ref('')
const changingPassword = ref(false)

const ttydStatus = ref<{ available: boolean; running: boolean } | null>(null)
const showTerminalDialog = ref(false)
const featureVisibility = useFeatureVisibility()
const { isDark, toggleTheme } = useTheme()
const { consoleLayout } = useConsoleLayout()
provideConsoleAppearance(consoleLayout)
const terminalAvailable = computed(() => ttydStatus.value?.available !== false)
const showPower = computed(() => featureVisibility.value.power)
const showTerminal = computed(() => terminalAvailable.value && featureVisibility.value.webTerminal)
const showPasteText = computed(() => featureVisibility.value.pasteText)

const videoStatus = computed<ConnectionStatus>(() => {
  if (wsNetworkError.value) return 'connecting'
  if (streamSignalState.value === 'no_signal') return 'no_signal'
  if (streamSignalState.value === 'device_busy') return 'busy'
  if (streamSignalState.value === 'device_lost') return 'error'

  if (videoError.value) return 'error'
  if (videoLoading.value) return 'connecting'
  if (videoMode.value !== 'mjpeg') {
    if (useDirectH264.value) {
      if (h264Direct.state.value === 'connected') return 'connected'
      if (h264Direct.state.value === 'failed') return 'error'
      return 'connecting'
    }
    if (webrtc.isConnected.value) return 'connected'
    // 画面已经可用但 WebRTC 状态事件偶发滞后时，按已实际出图处理
    if (webrtcElementUsable.value && streamSignalState.value === 'ok') return 'connected'
    if (webrtc.isConnecting.value) return 'connecting'
  }
  if (videoMode.value === 'mjpeg' && mjpegFrameReceived.value) return 'connected'
  if (systemStore.stream?.online) return 'connected'
  return 'disconnected'
})

// Optional idle devices are neutral; video and HID must stay visible when unavailable.
const consoleStatusItems = computed<ConsoleStatusItem[]>(() => {
  const items: ConsoleStatusItem[] = [
    { id: 'video', title: t('statusCard.video'), status: videoStatus.value,
      quickInfo: videoQuickInfo.value, details: videoDetails.value, required: true,
      errorMessage: showSignalOverlay.value ? signalOverlayInfo.value.title : videoErrorMessage.value },
    { id: 'audio', title: t('statusCard.audio'), status: audioStatus.value,
      quickInfo: audioQuickInfo.value, details: audioDetails.value, errorMessage: audioErrorMessage.value },
    { id: 'hid', title: t('statusCard.hid'), status: hidStatus.value,
      quickInfo: hidQuickInfo.value, details: hidDetails.value, errorMessage: hidErrorMessage.value, required: true },
  ]
  if (showMsdStatusCard.value) items.push({
    id: 'msd', title: t('statusCard.msd'), status: msdStatus.value,
    quickInfo: msdQuickInfo.value, details: msdDetails.value, errorMessage: msdErrorMessage.value,
  })
  return items
})

let dockShiftTimer: number | undefined
function clearDockShift() {
  if (dockShiftTimer) {
    window.clearTimeout(dockShiftTimer)
    dockShiftTimer = undefined
  }
  const workspace = videoWorkspaceRef.value
  if (workspace) {
    workspace.style.transition = ''
    workspace.style.transform = ''
  }
}

function setRightDock(panel: RightDockPanel | null) {
  const video = videoContainerRef.value
  const beforeLeft = video?.getBoundingClientRect().left ?? 0
  clearDockShift()
  if (rightDockPanel.value === 'shortcuts' && panel !== 'shortcuts' && shortcutBusy.value) {
    cancelShortcut()
  }
  if (!panel && rightDockPanel.value) {
    closingDockWidth.value = rightDockWidth.value
  }
  rightDockPanel.value = panel

  const workspace = videoWorkspaceRef.value
  if (!workspace || !video) return
  nextTick(() => {
    const afterLeft = video.getBoundingClientRect().left
    const delta = beforeLeft - afterLeft
    if (Math.abs(delta) < 0.5) return
    workspace.style.transition = 'none'
    workspace.style.transform = `translateX(${delta}px)`
    void workspace.offsetWidth
    workspace.style.transition = 'transform 260ms cubic-bezier(0.4, 0, 0.2, 1)'
    workspace.style.transform = 'translateX(0)'
    dockShiftTimer = window.setTimeout(clearDockShift, 320)
  })
}

function openStatsSheet() {
  if (!showConnectionStats.value) return
  setRightDock(rightDockPanel.value === 'stats' ? null : 'stats')
}

function toggleShortcutsPanel() {
  setRightDock(rightDockPanel.value === 'shortcuts' ? null : 'shortcuts')
}

function closeRightDock() {
  setRightDock(null)
}

watch(showConnectionStats, (canShow) => {
  if (!canShow && rightDockPanel.value === 'stats') {
    setRightDock(null)
  }
})

function getResolutionShortName(width: number, height: number): string {
  if (height === 2160 || (height === 2160 && width === 4096)) return '4K'
  if (height === 1440) return '2K'
  if (height === 1080) return '1080p'
  if (height === 720) return '720p'
  if (height === 768) return '768p'
  if (height === 600) return '600p'
  if (height === 1024 && width === 1280) return '1024p'
  if (height === 960) return '960p'
  return `${height}p`
}

const isMjpegPaused = computed(() => {
  if (videoMode.value !== 'mjpeg') return false
  const stream = systemStore.stream
  if (!stream) return false
  return stream.online === false
})

const videoQuickInfo = computed(() => {
  if (videoStatus.value === 'no_signal' || videoStatus.value === 'busy') return t(`status.${videoStatus.value}`)
  const stream = systemStore.stream
  if (!stream?.resolution) return ''
  const resShort = getResolutionShortName(stream.resolution[0], stream.resolution[1])
  if (isMjpegPaused.value) return `${resShort} ${t('statusCard.paused')}`
  return `${resShort} ${formatFpsValue(liveFps.value)}fps`
})

const videoDetails = computed<StatusDetail[]>(() => {
  const stream = systemStore.stream
  if (!stream) return []
  const receivedFps = liveFps.value
  const paused = isMjpegPaused.value

  const inputFmt = stream.format || 'MJPEG'
  const outputFmt = videoMode.value === 'mjpeg' ? 'MJPEG' : useDirectH264.value ? 'H264 (Direct)' : `${videoMode.value.toUpperCase()} (WebRTC)`
  const formatDisplay = inputFmt === outputFmt ? inputFmt : `${inputFmt} → ${outputFmt}`

  const targetFpsValue = formatFpsValue(stream.targetFps ?? 0)
  const signalUnavailable = streamSignalState.value !== 'ok'
  const actualFpsValue = signalUnavailable ? videoQuickInfo.value : paused ? t('statusCard.paused') : formatFpsValue(receivedFps)
  const actualStatus: StatusDetail['status'] = signalUnavailable ? 'warning' : paused
    ? undefined
    : receivedFps > 5 ? 'ok'
      : receivedFps > 0 ? 'warning'
        : 'error'

  const details: StatusDetail[] = [
    { label: t('statusCard.device'), value: stream.device ? formatVideoDeviceLabel({ path: stream.device }) : '-' },
    { label: t('statusCard.format'), value: formatDisplay },
    { label: t('statusCard.resolution'), value: stream.resolution ? `${stream.resolution[0]}x${stream.resolution[1]}` : '-' },
    { label: t('statusCard.fpsTarget'), value: targetFpsValue },
    { label: t('statusCard.fpsActual'), value: actualFpsValue, status: actualStatus },
  ]

  if (videoMode.value !== 'mjpeg' && serverEncodedFps.value > 0) {
    details.push({ label: t('statusCard.fpsEncode'), value: formatFpsValue(serverEncodedFps.value) })
  }

  if (useDirectH264.value) {
    details.push({ label: 'Bitrate', value: `${h264Direct.stats.value.kbps} kbps` })
  }

  return details
})

const hidStatus = computed(() => getHidStatus(systemStore.hid, {
  useWebRtc: videoMode.value !== 'mjpeg',
  dataChannelReady: webrtc.dataChannelReady.value,
  rtcConnecting: webrtc.isConnecting.value,
  rtcConnected: webrtc.isConnected.value,
  wsConnected: hidWs.connected.value,
  wsNetworkError: hidWs.networkError.value,
  wsHidUnavailable: hidWs.hidUnavailable.value,
}))

const hidQuickInfo = computed(() => {
  const hid = systemStore.hid
  if (!hid?.available) return ''
  return mouseMode.value === 'absolute' ? t('statusCard.absolute') : t('statusCard.relative')
})

function extractCh9329Command(reason?: string | null): string | null {
  if (!reason) return null
  const match = reason.match(/cmd 0x([0-9a-f]{2})/i)
  const cmd = match?.[1]
  return cmd ? `0x${cmd.toUpperCase()}` : null
}

function hidErrorHint(errorCode?: string | null, backend?: string | null, reason?: string | null): string {
  const ch9329Command = extractCh9329Command(reason)

  switch (errorCode) {
    case 'udc_not_configured':
      return t('hid.errorHints.udcNotConfigured')
    case 'disabled':
      return t('hid.errorHints.disabled')
    case 'enoent':
      return t('hid.errorHints.hidDeviceMissing')
    case 'not_opened':
      return t('hid.errorHints.notOpened')
    case 'port_not_found':
      return t('hid.errorHints.portNotFound')
    case 'invalid_config':
      return t('hid.errorHints.invalidConfig')
    case 'no_response':
      return t(ch9329Command ? 'hid.errorHints.noResponseWithCmd' : 'hid.errorHints.noResponse', {
        cmd: ch9329Command ?? '',
      })
    case 'protocol_error':
    case 'invalid_response':
      return t('hid.errorHints.protocolError')
    case 'enxio':
    case 'enodev':
      return t('hid.errorHints.deviceDisconnected')
    case 'eio':
    case 'epipe':
    case 'eshutdown':
    case 'io_error':
    case 'write_failed':
    case 'read_failed':
    case 'device_unavailable':
      if (backend === 'otg') return t('hid.errorHints.otgIoError')
      if (backend === 'ch9329') return t('hid.errorHints.ch9329IoError')
      return t('hid.errorHints.ioError')
    case 'serial_error':
      return t('hid.errorHints.serialError')
    case 'init_failed':
      return t('hid.errorHints.initFailed')
    case 'shutdown':
      return t('hid.errorHints.shutdown')
    default:
      return ''
  }
}

function buildHidErrorMessage(reason?: string | null, errorCode?: string | null, backend?: string | null): string {
  if (!reason && !errorCode) return ''
  const hint = hidErrorHint(errorCode, backend, reason)
  if (hint) return hint
  if (reason) return reason
  return hint || t('common.error')
}

const hidErrorMessage = computed(() => {
  const hid = systemStore.hid
  return buildHidErrorMessage(hid?.error, hid?.errorCode, hid?.backend)
})

const hidDetails = computed<StatusDetail[]>(() => {
  const hid = systemStore.hid
  if (!hid) return []
  const errorMessage = buildHidErrorMessage(hid.error, hid.errorCode, hid.backend)
  const hidErrorStatus: StatusDetail['status'] =
    hid.errorCode === 'udc_not_configured' ? 'warning' : 'error'

  const details: StatusDetail[] = []

  const backendStr = hid.backend || t('common.unknown')
  const deviceStr = hid.device ? ` @ ${hid.device}` : ''
  details.push({ label: t('statusCard.backend'), value: `${backendStr}${deviceStr}` })

  if (errorMessage) {
    const codeSuffix = hid.errorCode ? ` (${hid.errorCode})` : ''
    details.push({ label: t('common.error'), value: `${errorMessage}${codeSuffix}`, status: hidErrorStatus })
  } else if (hid.online) {
    details.push({ label: t('statusCard.currentMode'), value: mouseMode.value === 'absolute' ? t('statusCard.absolute') : t('statusCard.relative'), status: 'ok' })
    if (hid.keyboardLedsEnabled) {
      details.push({
        label: t('settings.otgKeyboardLeds'),
        value: `Caps:${hid.ledState.capsLock ? t('common.on') : t('common.off')} Num:${hid.ledState.numLock ? t('common.on') : t('common.off')} Scroll:${hid.ledState.scrollLock ? t('common.on') : t('common.off')}`,
        status: 'ok',
      })
    }
  }

  let channelValue: string
  let channelStatus: StatusDetail['status']
  if (videoMode.value !== 'mjpeg') {
    if (webrtc.dataChannelReady.value) {
      channelValue = 'DataChannel (WebRTC)'
      channelStatus = 'ok'
    } else if (webrtc.isConnecting.value || webrtc.isConnected.value) {
      channelValue = 'DataChannel'
      channelStatus = 'warning'
    } else {
      channelValue = 'WebSocket (fallback)'
      channelStatus = hidWs.connected.value ? 'ok' : 'warning'
    }
  } else {
    channelValue = 'WebSocket'
    channelStatus = hidWs.connected.value ? 'ok' : 'warning'
  }
  if (videoMode.value === 'mjpeg' || !webrtc.dataChannelReady.value) {
    if (hidWs.networkError.value) {
      channelValue += ` (${t('statusCard.networkError')})`
      channelStatus = 'warning'
    } else if (!hidWs.connected.value) {
      channelValue += ` (${t('statusCard.disconnected')})`
      channelStatus = 'warning'
    } else if (hidWs.hidUnavailable.value) {
      channelValue += ` (${t('statusCard.hidUnavailable')})`
      channelStatus = 'warning'
    }
  }
  details.push({ label: t('statusCard.channel'), value: channelValue, status: channelStatus })

  return details
})

function translateAudioQuality(quality: string | undefined): string {
  if (!quality) return t('common.unknown')
  const qualityLower = quality.toLowerCase()
  if (qualityLower === 'voice') return t('actionbar.qualityVoice')
  if (qualityLower === 'balanced') return t('actionbar.qualityBalanced')
  if (qualityLower === 'high') return t('actionbar.qualityHigh')
  return quality
}

const microphoneTransferStatus = computed<{
  text: string
  card: 'connected' | 'connecting' | 'disconnected' | 'error'
  detail?: StatusDetail['status']
}>(() => {
  switch (microphone.state.value) {
    case 'starting':
      return { text: t('statusCard.transferStarting'), card: 'connecting', detail: 'warning' }
    case 'streaming':
      if (microphone.targetState.value === 'active') {
        return { text: t('statusCard.transferActive'), card: 'connected', detail: 'ok' }
      }
      if (microphone.targetState.value === 'stalled') {
        return { text: t('statusCard.transferStalled'), card: 'connecting', detail: 'warning' }
      }
      return { text: t('statusCard.transferWaiting'), card: 'connecting', detail: 'warning' }
    case 'stopping':
      return { text: t('statusCard.transferStopping'), card: 'connecting', detail: 'warning' }
    case 'error':
      return { text: t('statusCard.transferError'), card: 'error', detail: 'error' }
    case 'idle':
    default:
      return { text: t('statusCard.transferIdle'), card: 'disconnected' }
  }
})

const audioStatus = computed<'connected' | 'connecting' | 'disconnected' | 'error'>(() => {
  const transfer = microphoneTransferEnabled.value ? microphoneTransferStatus.value : null
  if (systemStore.audio?.error || transfer?.card === 'error') return 'error'
  if (transfer?.card === 'connecting') return 'connecting'
  if (systemStore.audio?.streaming || transfer?.card === 'connected') return 'connected'
  return 'disconnected'
})

const audioQuickInfo = computed(() => {
  const audio = systemStore.audio
  const playback = audio?.streaming
    ? t('statusCard.playbackActive')
    : t('statusCard.playbackStopped')
  return microphoneTransferEnabled.value
    ? `${playback} · ${microphoneTransferStatus.value.text}`
    : playback
})

const audioErrorMessage = computed(() => {
  if (systemStore.audio?.error) return systemStore.audio.error
  if (!microphoneTransferEnabled.value) return ''
  const code = microphone.errorCode.value
  if (microphone.state.value === 'error' && code) {
    return t(`actionbar.micError.${code}`)
  }
  return ''
})

const audioDetails = computed<StatusDetail[]>(() => {
  const audio = systemStore.audio
  const details: StatusDetail[] = [
    {
      label: t('statusCard.audioPlayback'),
      value: audio?.streaming ? t('statusCard.playbackActive') : t('statusCard.playbackStopped'),
      status: audio?.error ? 'error' : audio?.streaming ? 'ok' : undefined,
    },
  ]
  if (microphoneTransferEnabled.value) {
    details.push({
      label: t('statusCard.audioTransfer'),
      value: microphoneTransferStatus.value.text,
      status: microphoneTransferStatus.value.detail,
    })
  }
  details.push(
    { label: t('statusCard.device'), value: audio?.device || t('statusCard.defaultDevice') },
    { label: t('statusCard.quality'), value: translateAudioQuality(audio?.quality) },
  )
  return details
})

const msdStatus = computed<'connected' | 'connecting' | 'disconnected' | 'error'>(() => {
  const msd = systemStore.msd
  if (!msd?.available) return 'disconnected'
  if (msd.error) return 'error'
  if (msd.mountedCount > 0) return 'connected'
  return 'disconnected'
})

const msdQuickInfo = computed(() => {
  const msd = systemStore.msd
  if (!msd?.available) return ''
  if (msd.mountedCount === 0) return t('statusCard.msdStandby')
  return msd.diskMode === 'single' ? t('msd.singleDiskMode') : t('msd.multiDiskMode')
})

const msdErrorMessage = computed(() => {
  return systemStore.msd?.error || ''
})

const msdDetails = computed<StatusDetail[]>(() => {
  const msd = systemStore.msd
  if (!msd) return []

  const details: StatusDetail[] = []

  if (msd.mountedCount === 0) {
    details.push({
      label: t('statusCard.msdStatus'),
      value: t('statusCard.msdStandby'),
      status: undefined
    })
  } else {
    details.push({
      label: t('statusCard.msdStatus'),
      value: t('statusCard.connected'),
      status: 'ok'
    })
  }

  details.push({
    label: t('statusCard.currentMode'),
    value: msd.diskMode === 'single' ? t('msd.singleDiskMode') : t('msd.multiDiskMode'),
    status: msd.mountedCount > 0 ? 'ok' : undefined
  })

  return details
})

const WEBRTC_PROGRESS_STAGES = [
  'fetching_ice_servers',
  'creating_peer_connection',
  'creating_data_channel',
  'creating_offer',
  'waiting_server_answer',
  'setting_remote_description',
  'applying_ice_candidates',
  'waiting_connection',
] as const

const MJPEG_PROGRESS_STAGES = [
  'connecting_websocket',
  'requesting_stream',
  'waiting_first_frame',
] as const

type MjpegProgressStage = (typeof MJPEG_PROGRESS_STAGES)[number]

const mjpegConnectStage = computed<MjpegProgressStage | null>(() => {
  if (videoMode.value !== 'mjpeg') return null
  if (videoRestarting.value) return null

  if (!wsConnected.value || wsNetworkError.value) return 'connecting_websocket'
  if (mjpegTimestamp.value === 0) return 'requesting_stream'
  if (!mjpegFrameReceived.value) return 'waiting_first_frame'
  return null
})

const webrtcLoadingMessage = computed(() => {
  if (videoMode.value === 'mjpeg') {
    if (videoRestarting.value) return t('console.videoRestarting')
    switch (mjpegConnectStage.value) {
      case 'connecting_websocket':
        return t('console.mjpegPhaseWebsocket')
      case 'requesting_stream':
        return t('console.mjpegPhaseStream')
      case 'waiting_first_frame':
        return t('console.mjpegPhaseFirstFrame')
      default:
        return t('console.connecting')
    }
  }

  switch (webrtc.connectStage.value) {
    case 'fetching_ice_servers':
      return t('console.webrtcPhaseIceServers')
    case 'creating_peer_connection':
      return t('console.webrtcPhaseCreatePeer')
    case 'creating_data_channel':
      return t('console.webrtcPhaseCreateChannel')
    case 'creating_offer':
      return t('console.webrtcPhaseCreateOffer')
    case 'waiting_server_answer':
      return t('console.webrtcPhaseWaitAnswer')
    case 'setting_remote_description':
      return t('console.webrtcPhaseSetRemote')
    case 'applying_ice_candidates':
      return t('console.webrtcPhaseApplyIce')
    case 'waiting_connection':
      return t('console.webrtcPhaseNegotiating')
    case 'connected':
      return t('console.webrtcConnected')
    case 'failed':
      return t('console.webrtcFailed')
    default:
      return videoRestarting.value ? t('console.videoRestarting') : t('console.connecting')
  }
})

const connectProgress = computed<{ current: number; total: number } | null>(() => {
  if (videoMode.value === 'mjpeg') {
    const stage = mjpegConnectStage.value
    if (!stage) return null
    return {
      current: MJPEG_PROGRESS_STAGES.indexOf(stage) + 1,
      total: MJPEG_PROGRESS_STAGES.length,
    }
  }

  const stage = webrtc.connectStage.value
  const idx = WEBRTC_PROGRESS_STAGES.indexOf(stage as (typeof WEBRTC_PROGRESS_STAGES)[number])
  if (idx < 0) return null

  return {
    current: idx + 1,
    total: WEBRTC_PROGRESS_STAGES.length,
  }
})

function handleWebRTCVideoResize() {
  if (videoMode.value === 'mjpeg') return
  const video = webrtcVideoRef.value
  if (!video) return
  const usable = video.videoWidth >= 160 && video.videoHeight >= 90
  webrtcElementUsable.value = usable
  if (!usable || streamSignalState.value !== 'ok') return
  const nextResolution = { width: video.videoWidth, height: video.videoHeight }
  if (
    !webrtcSourceResetInFlight
    && !useDirectH264.value
    && lastAppliedCaptureResolution
    && (lastAppliedCaptureResolution.width !== nextResolution.width
      || lastAppliedCaptureResolution.height !== nextResolution.height)
  ) {
    // 兜底：config_applied 还没到/丢失时，从 <video> 新尺寸发现分辨率变化，
    // 同样重建 WebRTC 接收端以清掉 Chrome 抖动缓冲残留延迟。
    lastAppliedCaptureResolution = nextResolution
    lastWebRTCResolution = nextResolution
    void resetWebRTCReceiverForSourceChange('video-resize')
    return
  }
  lastWebRTCResolution = nextResolution
  if (!lastAppliedCaptureResolution) lastAppliedCaptureResolution = nextResolution
  updateVideoSourceSize(video.videoWidth, video.videoHeight)
  if (sourceSwitchAwaitingFrame.value && video.readyState >= 2) {
    finishSourceSwitchTransition()
  }
}


const showMsdStatusCard = computed(() => {
  return !!(systemStore.msd?.available)
})

const hidHoverAlign = computed<'start' | 'end'>(() => {
  return showMsdStatusCard.value ? 'start' : 'end'
})

let retryTimeoutId: number | null = null
let retryCount = 0
let gracePeriodTimeoutId: number | null = null
let consecutiveErrors = 0
const BASE_RETRY_DELAY = 2000
const GRACE_PERIOD = 2000
const MAX_CONSECUTIVE_ERRORS = 2
let pendingWebRTCReadyGate = false
let webrtcConnectTask: Promise<boolean> | null = null

let webrtcRecoveryTimerId: number | null = null
let webrtcRecoveryAttempts = 0
let webrtcReconnectTimeout: ReturnType<typeof setTimeout> | null = null
let webrtcReconnectFailures = 0
const MAX_WEBRTC_RECOVERY_ATTEMPTS = 8
const WEBRTC_RECOVERY_BASE_DELAY = 2000

const frameOverlayUrl = ref<string | null>(null)
const frameOverlayFading = ref(false)
let frameOverlayFadeTimer: number | null = null

// 后台滚动保存最近几秒的干净画面快照；源端热切分辨率时用“较早前的快照”
// 作为过渡背景，避免切换瞬间已经失真的帧被冻结放大显示。
const cleanFrameSnapshots: Array<{ at: number; url: string }> = []
let cleanFrameSnapshotTimer: number | null = null
const CLEAN_FRAME_SNAPSHOT_INTERVAL_MS = 400
const CLEAN_FRAME_SNAPSHOT_KEEP_MS = 4000
const CLEAN_FRAME_SNAPSHOT_SAFE_AGE_MS = 900

// 被控机源端切换分辨率时的过渡：保留上一帧 -> 淡出遮罩/旧帧 -> 新画面淡入。
const sourceSwitchOverlay = ref(false)
const sourceSwitchAwaitingFrame = ref(false)
let sourceSwitchFallbackTimer: number | null = null
const SOURCE_SWITCH_FALLBACK_MS = 5000
const FRAME_OVERLAY_FADE_MS = 520

function clearFrameOverlay() {
  if (frameOverlayFadeTimer !== null) {
    clearTimeout(frameOverlayFadeTimer)
    frameOverlayFadeTimer = null
  }
  frameOverlayUrl.value = null
  frameOverlayFading.value = false
}

function snapshotCurrentFrame(): string | null {
  try {
    const canvas = document.createElement('canvas')
    const ctx = canvas.getContext('2d')
    if (!ctx) return null

    const MAX_WIDTH = 1280

    if (videoMode.value === 'mjpeg') {
      const img = videoRef.value
      if (!img || !img.naturalWidth || !img.naturalHeight) return null

      const scale = Math.min(1, MAX_WIDTH / img.naturalWidth)
      canvas.width = Math.max(1, Math.round(img.naturalWidth * scale))
      canvas.height = Math.max(1, Math.round(img.naturalHeight * scale))
      ctx.drawImage(img, 0, 0, canvas.width, canvas.height)
    } else if (useDirectH264.value) {
      const source = h264CanvasRef.value
      if (!source || !source.width || !source.height) return null

      const scale = Math.min(1, MAX_WIDTH / source.width)
      canvas.width = Math.max(1, Math.round(source.width * scale))
      canvas.height = Math.max(1, Math.round(source.height * scale))
      ctx.drawImage(source, 0, 0, canvas.width, canvas.height)
    } else {
      const video = webrtcVideoRef.value
      if (!video || !video.videoWidth || !video.videoHeight) return null

      const scale = Math.min(1, MAX_WIDTH / video.videoWidth)
      canvas.width = Math.max(1, Math.round(video.videoWidth * scale))
      canvas.height = Math.max(1, Math.round(video.videoHeight * scale))
      ctx.drawImage(video, 0, 0, canvas.width, canvas.height)
    }

    return canvas.toDataURL('image/jpeg', 0.7)
  } catch {
    return null
  }
}

function refreshCleanFrameSnapshot() {
  if (typeof document !== 'undefined' && document.hidden) return
  if (streamSignalState.value !== 'ok' || sourceSwitchAwaitingFrame.value) return
  const url = snapshotCurrentFrame()
  if (!url) return
  const now = Date.now()
  cleanFrameSnapshots.push({ at: now, url })
  while (cleanFrameSnapshots.length) {
    const oldest = cleanFrameSnapshots[0]
    if (!oldest || now - oldest.at <= CLEAN_FRAME_SNAPSHOT_KEEP_MS) break
    cleanFrameSnapshots.shift()
  }
}

function pickCleanFrameOverlayUrl(): string | null {
  if (!cleanFrameSnapshots.length) return null
  const now = Date.now()
  let pick: { at: number; url: string } | null = null
  for (const snapshot of cleanFrameSnapshots) {
    if (now - snapshot.at >= CLEAN_FRAME_SNAPSHOT_SAFE_AGE_MS) pick = snapshot
  }
  const fallback = cleanFrameSnapshots[0]
  if (!fallback) return null
  return (pick ?? fallback).url
}

function captureFrameOverlay(useHistoricalSnapshot = false): boolean {
  const url = useHistoricalSnapshot ? pickCleanFrameOverlayUrl() : null
  const finalUrl = url ?? snapshotCurrentFrame()
  if (!finalUrl) return false
  if (frameOverlayFadeTimer !== null) {
    clearTimeout(frameOverlayFadeTimer)
    frameOverlayFadeTimer = null
  }
  frameOverlayFading.value = false
  frameOverlayUrl.value = finalUrl
  return true
}

function clearSourceSwitchFallbackTimer() {
  if (sourceSwitchFallbackTimer !== null) {
    clearTimeout(sourceSwitchFallbackTimer)
    sourceSwitchFallbackTimer = null
  }
}

function beginSourceSwitchTransition() {
  if (sourceSwitchOverlay.value) return
  if (!captureFrameOverlay(true)) return
  sourceSwitchOverlay.value = true
  sourceSwitchAwaitingFrame.value = true
  clearSourceSwitchFallbackTimer()
  sourceSwitchFallbackTimer = window.setTimeout(() => {
    sourceSwitchFallbackTimer = null
    if (!sourceSwitchOverlay.value) return
    if (streamSignalState.value === 'ok') {
      finishSourceSwitchTransition()
    } else {
      sourceSwitchOverlay.value = false
      sourceSwitchAwaitingFrame.value = false
      clearFrameOverlay()
    }
  }, SOURCE_SWITCH_FALLBACK_MS)
}

function finishSourceSwitchTransition() {
  if (!sourceSwitchOverlay.value && !sourceSwitchAwaitingFrame.value) return
  clearSourceSwitchFallbackTimer()
  sourceSwitchOverlay.value = false
  sourceSwitchAwaitingFrame.value = false
  if (!frameOverlayUrl.value) return
  frameOverlayFading.value = true
  if (frameOverlayFadeTimer !== null) clearTimeout(frameOverlayFadeTimer)
  frameOverlayFadeTimer = window.setTimeout(() => {
    frameOverlayFadeTimer = null
    if (frameOverlayFading.value) {
      frameOverlayUrl.value = null
      frameOverlayFading.value = false
    }
  }, FRAME_OVERLAY_FADE_MS)
}

function abortSourceSwitchTransition() {
  clearSourceSwitchFallbackTimer()
  sourceSwitchOverlay.value = false
  sourceSwitchAwaitingFrame.value = false
}


function waitForVideoFirstFrame(el: HTMLVideoElement, timeoutMs = 2000): Promise<boolean> {
  return new Promise((resolve) => {
    let done = false

    const cleanup = () => {
      el.removeEventListener('loadeddata', onReady)
      el.removeEventListener('playing', onReady)
    }

    const onReady = () => {
      if (done) return
      done = true
      cleanup()
      resolve(true)
    }

    el.addEventListener('loadeddata', onReady)
    el.addEventListener('playing', onReady)

    setTimeout(() => {
      if (done) return
      done = true
      cleanup()
      resolve(false)
    }, timeoutMs)
  })
}

function shouldSuppressAutoReconnect(): boolean {
  return videoMode.value === 'mjpeg'
    || !isConsoleActive.value
    || videoSession.localSwitching.value
    || videoSession.backendSwitching.value
    || videoRestarting.value
}

function markWebRTCFailure(reason: string, description?: string) {
  videoDebugLog('Marking WebRTC failure', {
    reason,
    description,
    videoMode: videoMode.value,
    webrtcState: webrtc.state.value,
    webrtcStage: webrtc.connectStage.value,
    sessionId: webrtc.sessionId.value,
  })
  pendingWebRTCReadyGate = false
  videoError.value = true
  videoErrorMessage.value = reason
  videoLoading.value = false
  systemStore.setStreamOnline(false)

  toast.error(reason, {
    description: description ?? '',
    duration: 5000,
  })
}

async function waitForWebRTCReadyGate(reason: string, timeoutMs = 3000): Promise<void> {
  if (!pendingWebRTCReadyGate) return
  videoDebugLog('Waiting for WebRTC backend ready gate', { reason, timeoutMs })
  const ready = await videoSession.waitForWebRTCReadyAny(timeoutMs)
  if (!ready) {
    console.warn(`[WebRTC] Ready gate timeout (${reason}), attempting connection anyway`)
  }
  videoDebugLog('WebRTC backend ready gate completed', { reason, ready })
  pendingWebRTCReadyGate = false
}

async function ensureDirectAudio() {
  await unifiedAudio.switchMode('ws')
  // WebTransport 自带音频通道时，关掉独立的 /api/ws/audio，避免双声道
  if (h264Direct.stats.value.transport === 'webtransport') {
    unifiedAudio.disconnect()
  } else {
    await unifiedAudio.connect()
  }
}

async function connectWebRTCSerial(reason: string): Promise<boolean> {
  if (videoMode.value === 'mjpeg') {
    videoDebugLog('Skipping stale WebRTC connect request in MJPEG mode', { reason })
    return false
  }

  if (webrtcConnectTask) {
    videoDebugLog('Reusing serialized WebRTC connect task', {
      reason,
      stage: webrtc.connectStage.value,
      sessionId: webrtc.sessionId.value,
    })
    return webrtcConnectTask
  }

  videoDebugLog('Starting serialized WebRTC connect task', {
    reason,
    videoMode: videoMode.value,
    stage: webrtc.connectStage.value,
    sessionId: webrtc.sessionId.value,
  })
  webrtcConnectTask = (async () => {
    await waitForWebRTCReadyGate(reason)
    if (videoMode.value === 'mjpeg') {
      videoDebugLog('Discarding WebRTC connect after mode changed to MJPEG', { reason })
      return false
    }
    if (useDirectH264.value) {
      videoDebugLog('Connecting via direct H.264 (WebCodecs)', { reason })
      await h264Direct.connect()
      await ensureDirectAudio()
      return true
    }
    return webrtc.connect()
  })()

  try {
    const result = await webrtcConnectTask
    videoDebugLog('Serialized WebRTC connect task finished', {
      reason,
      result,
      stage: webrtc.connectStage.value,
      sessionId: webrtc.sessionId.value,
    })
    return result
  } finally {
    webrtcConnectTask = null
  }
}

function handleVideoLoad() {
  if (videoMode.value === 'mjpeg') {
    mjpegFrameReceived.value = true
    systemStore.setStreamOnline(true)
    const img = videoRef.value
    if (streamSignalState.value === 'ok' && img && img.naturalWidth && img.naturalHeight) {
      updateVideoSourceSize(img.naturalWidth, img.naturalHeight)
    }
    if (sourceSwitchAwaitingFrame.value && streamSignalState.value === 'ok') {
      finishSourceSwitchTransition()
    }
  }

  if (!videoLoading.value) {
    return
  }

  if (retryTimeoutId !== null) {
    clearTimeout(retryTimeoutId)
    retryTimeoutId = null
  }
  if (gracePeriodTimeoutId !== null) {
    clearTimeout(gracePeriodTimeoutId)
    gracePeriodTimeoutId = null
  }

  videoLoading.value = false
  videoError.value = false
  videoErrorMessage.value = ''
  videoRestarting.value = false
  retryCount = 0
  consecutiveErrors = 0
  if (!frameOverlayFading.value) clearFrameOverlay()

  const container = videoContainerRef.value
  if (container && typeof container.focus === 'function') {
    container.focus()
  }
}

function handleVideoError() {
  if (videoMode.value !== 'mjpeg') {
    return
  }

  if (isModeSwitching.value) {
    return
  }

  if (isRefreshingVideo) {
    return
  }

  if (streamSignalState.value !== 'ok') {
    if (retryTimeoutId !== null) {
      clearTimeout(retryTimeoutId)
      retryTimeoutId = null
    }
    videoLoading.value = false
    mjpegFrameReceived.value = false
    return
  }

  consecutiveErrors++

  if (consecutiveErrors > MAX_CONSECUTIVE_ERRORS && gracePeriodTimeoutId !== null) {
    clearTimeout(gracePeriodTimeoutId)
    gracePeriodTimeoutId = null
    videoRestarting.value = false
  }

  if (videoRestarting.value || gracePeriodTimeoutId !== null) {
    return
  }

  if (retryTimeoutId !== null) {
    clearTimeout(retryTimeoutId)
    retryTimeoutId = null
  }

  videoLoading.value = true
  mjpegFrameReceived.value = false

  retryCount++
  const delay = BASE_RETRY_DELAY * Math.pow(1.5, Math.min(retryCount - 1, 5))

  retryTimeoutId = window.setTimeout(() => {
    retryTimeoutId = null
    refreshVideo()
  }, delay)
}

function handleStreamDeviceLost(data: StreamDeviceLostEventData) {
  videoDebugLog('Stream device lost event', data)
  if (isAudioStreamDeviceLostPayload(data)) {
    return
  }
  videoError.value = true
  videoErrorMessage.value = t('console.deviceLostDesc', { device: data.device, reason: data.reason })

  if (videoMode.value !== 'mjpeg') {
    scheduleWebRTCRecovery()
  }
}

function scheduleWebRTCRecovery() {
  videoDebugLog('Scheduling WebRTC recovery check', {
    attempts: webrtcRecoveryAttempts,
    videoMode: videoMode.value,
    videoError: videoError.value,
    sessionId: webrtc.sessionId.value,
  })
  if (webrtcRecoveryTimerId !== null) {
    clearTimeout(webrtcRecoveryTimerId)
    webrtcRecoveryTimerId = null
  }

  if (webrtcRecoveryAttempts >= MAX_WEBRTC_RECOVERY_ATTEMPTS) {
    console.warn('[Recovery] Max WebRTC recovery attempts reached, giving up')
    webrtcRecoveryAttempts = 0
    return
  }

  const delay = Math.min(
    WEBRTC_RECOVERY_BASE_DELAY * Math.pow(2, webrtcRecoveryAttempts),
    30000,
  )

  console.log(
    `[Recovery] Scheduling WebRTC reconnect attempt ${webrtcRecoveryAttempts + 1}/${MAX_WEBRTC_RECOVERY_ATTEMPTS} in ${delay}ms`,
  )

  webrtcRecoveryTimerId = window.setTimeout(async () => {
    webrtcRecoveryTimerId = null
    webrtcRecoveryAttempts++

    if (videoMode.value === 'mjpeg' || !videoError.value) {
      webrtcRecoveryAttempts = 0
      return
    }

    console.log(`[Recovery] Attempting WebRTC reconnect (attempt ${webrtcRecoveryAttempts})`)
    try {
      await webrtc.disconnect()
      const ok = await connectWebRTCSerial('device-recovery')
      if (ok) {
        console.log('[Recovery] WebRTC reconnected successfully')
        videoError.value = false
        videoErrorMessage.value = ''
        webrtcRecoveryAttempts = 0
      } else {
        scheduleWebRTCRecovery()
      }
    } catch {
      scheduleWebRTCRecovery()
    }
  }, delay)
}

function cancelWebRTCRecovery() {
  videoDebugLog('Cancelling WebRTC recovery', {
    attempts: webrtcRecoveryAttempts,
    hadTimer: webrtcRecoveryTimerId !== null,
  })
  if (webrtcRecoveryTimerId !== null) {
    clearTimeout(webrtcRecoveryTimerId)
    webrtcRecoveryTimerId = null
  }
  webrtcRecoveryAttempts = 0
}

async function handleTransportChange(value: 'h264' | 'webrtc' | 'host') {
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

async function stopWebRTCClientActivity() {
  cancelWebRTCRecovery()
  if (webrtcReconnectTimeout) {
    clearTimeout(webrtcReconnectTimeout)
    webrtcReconnectTimeout = null
  }
  h264Direct.disconnect()
  await webrtc.disconnect()
}

function clearStreamRecoveredRebindFallback() {
  if (streamRecoveredRebindFallbackTimer !== null) {
    clearTimeout(streamRecoveredRebindFallbackTimer)
    streamRecoveredRebindFallbackTimer = null
  }
}

function scheduleStreamRecoveredRebindFallback() {
  clearStreamRecoveredRebindFallback()
  streamRecoveredRebindFallbackTimer = window.setTimeout(() => {
    streamRecoveredRebindFallbackTimer = null
    if (webrtcSourceResetInFlight) return
    if (videoMode.value === 'mjpeg' || !webrtc.isConnected.value) return
    if (sourceSwitchAwaitingFrame.value) {
      void rebindWebRTCVideo().then(() => {
        videoLoading.value = false
      })
    }
  }, 600)
}

function handleStreamRecovered(_data: { device: string }) {
  videoDebugLog('Stream recovered event', _data)
  cancelWebRTCRecovery()
  recoveryEventHandled = true

  videoError.value = false
  videoErrorMessage.value = ''
  if (videoMode.value === 'mjpeg') {
    refreshVideo()
  } else if (webrtc.isConnected.value) {
    if (webrtcSourceResetInFlight) return
    // 分辨率切换时延后到 stream.config_applied：若分辨率变化会重建
    // WebRTC 会话重置抖动缓冲；若只是短暂无信号/断线，再复用当前会话。
    if (sourceSwitchAwaitingFrame.value) {
      scheduleStreamRecoveredRebindFallback()
      return
    }
    void rebindWebRTCVideo().then(() => {
      videoLoading.value = false
    })
  } else if (!webrtc.isConnecting.value) {
    void connectWebRTCSerial('stream recovered').then(async connected => {
      if (connected) {
        await rebindWebRTCVideo()
        videoLoading.value = false
      }
    })
  }
}

async function handleAudioStateChanged(data: { streaming: boolean; device: string | null }) {
  if (!data.streaming) {
    unifiedAudio.disconnect()
    return
  }

  if (videoMode.value !== 'mjpeg' && webrtc.isConnected.value) {
    if (!webrtc.audioTrack.value) {
      await webrtc.disconnect()
      await new Promise(resolve => setTimeout(resolve, 300))
      await connectWebRTCSerial('audio track refresh')
    } else {
      const currentStream = webrtcVideoRef.value?.srcObject as MediaStream | null
      if (currentStream && currentStream.getAudioTracks().length === 0) {
        currentStream.addTrack(webrtc.audioTrack.value)
      }
    }
  }

  await unifiedAudio.connect()
}

function handleStreamConfigChanging(_data: any) {
  videoDebugLog('Stream config changing event', {
    data: _data,
    videoMode: videoMode.value,
    webrtcState: webrtc.state.value,
    webrtcStage: webrtc.connectStage.value,
    sessionId: webrtc.sessionId.value,
  })
  if (retryTimeoutId !== null) {
    clearTimeout(retryTimeoutId)
    retryTimeoutId = null
  }
  if (gracePeriodTimeoutId !== null) {
    clearTimeout(gracePeriodTimeoutId)
    gracePeriodTimeoutId = null
  }

  videoRestarting.value = true
  pendingWebRTCReadyGate = true
  videoLoading.value = true
  videoError.value = false
  retryCount = 0
  consecutiveErrors = 0

  backendFps.value = 0
}

function configAppliedResolution(data: any): { width: number; height: number } | null {
  const resolution = data?.resolution
  if (Array.isArray(resolution) && resolution.length >= 2) {
    const width = Number(resolution[0])
    const height = Number(resolution[1])
    if (Number.isFinite(width) && Number.isFinite(height) && width > 0 && height > 0) {
      return { width, height }
    }
  }
  return null
}

async function resetWebRTCReceiverForSourceChange(reason: string) {
  if (webrtcSourceResetInFlight) return
  if (videoMode.value === 'mjpeg' || useDirectH264.value) return
  if (!webrtc.isConnected.value && !webrtc.sessionId.value) return

  webrtcSourceResetInFlight = true
  videoRestarting.value = true
  cancelWebRTCRecovery()
  if (webrtcReconnectTimeout) {
    clearTimeout(webrtcReconnectTimeout)
    webrtcReconnectTimeout = null
  }
  videoDebugLog('Resetting WebRTC receiver after source resolution change', {
    reason,
    previousResolution: lastWebRTCResolution,
    sessionId: webrtc.sessionId.value,
  })
  try {
    // 保留现有过渡遮罩/旧帧，重建 PeerConnection 后由 rebindWebRTCVideo
    // 等待新会话首帧再结束过渡；新接收端抖动缓冲从最低延迟重新开始。
    await webrtc.disconnect()
    clearStreamRecoveredRebindFallback()
    const connected = await connectWebRTCSerial(`source-change:${reason}`)
    if (connected) {
      await rebindWebRTCVideo()
      videoLoading.value = false
      videoError.value = false
      videoErrorMessage.value = ''
    } else {
      scheduleWebRTCRecovery()
    }
  } catch (err) {
    videoDebugLog('WebRTC receiver reset failed', { reason, error: err })
    scheduleWebRTCRecovery()
  } finally {
    webrtcSourceResetInFlight = false
    videoRestarting.value = false
  }
}

async function handleStreamConfigApplied(_data: any) {
  videoDebugLog('Stream config applied event', {
    data: _data,
    videoMode: videoMode.value,
    isModeSwitching: isModeSwitching.value,
    webrtcState: webrtc.state.value,
    webrtcStage: webrtc.connectStage.value,
  })
  consecutiveErrors = 0
  clearStreamRecoveredRebindFallback()

  const appliedResolution = configAppliedResolution(_data)
  const previousAppliedResolution =
    lastAppliedCaptureResolution ?? lastWebRTCResolution
  const geometryChanged = Boolean(
    appliedResolution
    && previousAppliedResolution
    && (appliedResolution.width !== previousAppliedResolution.width
      || appliedResolution.height !== previousAppliedResolution.height),
  )
  if (appliedResolution) {
    lastAppliedCaptureResolution = appliedResolution
  }

  if (webrtcSourceResetInFlight) {
    recoveryEventHandled = false
    return
  }

  if (isModeSwitching.value) {
    console.log('[StreamConfigApplied] Mode switch in progress, waiting for WebRTCReady')
    // 仍需要消费掉 recovered 标记，避免下次误跳过配置应用
    recoveryEventHandled = false
    return
  }

  if (
    videoMode.value !== 'mjpeg'
    && !useDirectH264.value
    && webrtc.isConnected.value
    && geometryChanged
  ) {
    // 源端分辨率变化：复用当前页面但重建 WebRTC 接收端，避免 Chrome
    // 自适应抖动缓冲残留高延迟（表现为切换后鼠标延迟变大，刷新页面才恢复）。
    recoveryEventHandled = false
    void resetWebRTCReceiverForSourceChange('geometry-change')
    return
  }

  // A source-following recovery emits `stream.recovered` followed by the
  // actual geometry. If geometry did not change, reuse the existing session.
  if (recoveryEventHandled) {
    recoveryEventHandled = false
    videoRestarting.value = false
    if (videoMode.value !== 'mjpeg' && webrtc.isConnected.value) {
      void rebindWebRTCVideo().then(() => {
        videoLoading.value = false
      })
    }
    return
  }

  gracePeriodTimeoutId = window.setTimeout(() => {
    gracePeriodTimeoutId = null
    consecutiveErrors = 0
  }, GRACE_PERIOD)

  videoRestarting.value = true

  if (videoMode.value !== 'mjpeg') {
    await switchToWebRTC(videoMode.value)
  } else {
    refreshVideo()
  }

  videoRestarting.value = false
}

function handleWebRTCReady(data: { codec: string; hardware: boolean; transition_id?: string }) {
  console.log(`[WebRTCReady] Backend ready: codec=${data.codec}, hardware=${data.hardware}, transition_id=${data.transition_id || '-'}`)
  videoDebugLog('WebRTC backend ready event', {
    ...data,
    pendingWebRTCReadyGate,
    activeTransitionId: videoSession.activeTransitionId.value,
    expectedTransitionId: videoSession.expectedTransitionId.value,
  })
  pendingWebRTCReadyGate = false
  videoSession.onWebRTCReady(data)
}

function handleStreamModeReady(data: { transition_id: string; mode: string }) {
  videoDebugLog('Stream mode ready event', {
    data,
    videoMode: videoMode.value,
    localSwitching: videoSession.localSwitching.value,
    backendSwitching: videoSession.backendSwitching.value,
  })
  videoSession.onModeReady(data)
  if (data.mode === 'mjpeg') {
    pendingWebRTCReadyGate = false
  }
  videoRestarting.value = false
}

function handleStreamModeSwitching(data: { transition_id: string; to_mode: string; from_mode: string }) {
  videoDebugLog('Stream mode switching event', {
    data,
    videoMode: videoMode.value,
    localSwitching: videoSession.localSwitching.value,
    backendSwitching: videoSession.backendSwitching.value,
  })
  if (!isModeSwitching.value) {
    videoRestarting.value = true
    videoLoading.value = true
    captureFrameOverlay()
  }
  pendingWebRTCReadyGate = true
  videoSession.onModeSwitching(data)
}

function handleStreamStateChanged(data: StreamStateChangedEventData) {
  videoDebugLog('Stream state changed event', {
    data,
    videoMode: videoMode.value,
    previousSignalState: streamSignalState.value,
    webrtcState: webrtc.state.value,
    webrtcStage: webrtc.connectStage.value,
  })
  const state = typeof data?.state === 'string' ? data.state : ''
  const reason = typeof data?.reason === 'string' && data.reason.length > 0 ? data.reason : null
  const nextRetry = typeof data?.next_retry_ms === 'number' && data.next_retry_ms > 0
    ? data.next_retry_ms
    : null

  streamSignalReason.value = reason
  streamNextRetryMs.value = nextRetry

  const previous = streamSignalState.value

  switch (state) {
    case 'streaming':
    case 'ready':
    case 'uninitialized':
      streamSignalState.value = 'ok'
      break
    case 'no_signal':
      streamSignalState.value = 'no_signal'
      break
    case 'device_lost':
      streamSignalState.value = 'device_lost'
      break
    case 'device_busy':
      streamSignalState.value = 'device_busy'
      break
  }

  const sourceSwitchCandidate = state === 'no_signal'
    && previous === 'ok'
    && (reason === null || reason === 'no_signal' || reason === 'no_sync')

  if (state === 'error') {
    abortSourceSwitchTransition()
    videoError.value = true
    videoErrorMessage.value = t('console.streamError')
  } else if (state === 'no_signal' && videoMode.value !== 'mjpeg') {
    cancelWebRTCRecovery()
    videoRestarting.value = false
    videoLoading.value = false
    videoError.value = false
    videoErrorMessage.value = ''
    systemStore.setStreamOnline(false)
    webrtcElementUsable.value = false
    if (sourceSwitchCandidate) beginSourceSwitchTransition()
    // Remove the stale decoded frame without closing the peer connection.
    // The live WebRTC subscription is what keeps a source-following capture
    // pipeline probing indefinitely; disconnecting here would drop the final
    // subscriber and make recovery impossible without a page refresh.
    if (webrtcVideoRef.value) {
      webrtcVideoRef.value.pause()
      webrtcVideoRef.value.srcObject = null
    }
  } else if (state === 'no_signal' && videoMode.value === 'mjpeg') {
    systemStore.setStreamOnline(false)
    videoLoading.value = false
    mjpegFrameReceived.value = false
    mjpegTimestamp.value = 0
    if (sourceSwitchCandidate) beginSourceSwitchTransition()
    if (videoRef.value) {
      videoRef.value.src = ''
      videoRef.value.removeAttribute('src')
    }
  } else if (state === 'device_busy' && videoMode.value !== 'mjpeg') {
    abortSourceSwitchTransition()
    cancelWebRTCRecovery()
    videoRestarting.value = true
    videoLoading.value = true
    videoError.value = false
    videoErrorMessage.value = ''
    if (previous !== 'device_busy') {
      captureFrameOverlay()
    }
  } else if (state === 'device_lost' && videoMode.value !== 'mjpeg') {
    if (
      !isAudioDeviceLostStateReason(reason)
      && webrtcRecoveryTimerId === null
      && webrtcRecoveryAttempts === 0
    ) {
      scheduleWebRTCRecovery()
    }
  } else if (state === 'streaming') {
    cancelWebRTCRecovery()
    videoError.value = false
    videoErrorMessage.value = ''
    videoRestarting.value = false
    if (sourceSwitchAwaitingFrame.value) {
      nextTick(() => {
        if (!sourceSwitchAwaitingFrame.value) return
        if (videoMode.value === 'mjpeg') return
        if (useDirectH264.value) {
          const stats = h264Direct.stats.value
          if (stats.width >= 160 && stats.height >= 90) finishSourceSwitchTransition()
          return
        }
        handleWebRTCVideoResize()
      })
    }
  }
}

const showSignalOverlay = computed(() => streamSignalState.value !== 'ok' && !sourceSwitchOverlay.value)

watch(showSignalOverlay, (noSignal) => {
  if (noSignal) clearVideoSourceSize()
}, { immediate: true })

// 只有真正有画面时才把 video/img 淡入（JetKVM 的做法：opacity 0→1）；
// 连接中 / 出错时保持透明，露出的始终是界面底色而不是一块黑。
const videoFrameReady = computed(() => (
  !videoLoading.value
  && !videoError.value
  && !sourceSwitchAwaitingFrame.value
  && (videoMode.value === 'mjpeg' || useDirectH264.value || webrtcElementUsable.value)
))

const signalOverlayInfo = computed(() => {
  const reason = streamSignalReason.value
  const reasonHintKey = reason ? `console.signal.reason.${reason}` : ''
  const hint = reasonHintKey && te(reasonHintKey) ? t(reasonHintKey) : ''

  if (streamSignalState.value === 'no_signal' && reason) {
    const titleKey = `console.signal.${reason}.title`
    const detailKey = `console.signal.${reason}.detail`
    if (te(titleKey) && te(detailKey)) {
      return {
        title: t(titleKey),
        detail: t(detailKey),
        hint,
        tone: 'info' as const,
      }
    }
  }

  switch (streamSignalState.value) {
    case 'no_signal':
      return {
        title: t('console.signal.noSignal.title'),
        detail: hint || t('console.signal.noSignal.detail'),
        hint: '',
        tone: 'info' as const,
      }
    case 'device_lost':
      if (isAudioDeviceLostStateReason(reason)) {
        return {
          title: t('console.signal.audioDeviceLost.title'),
          detail: t('console.signal.audioDeviceLost.detail'),
          hint,
          tone: 'error' as const,
        }
      }
      return {
        title: t('console.signal.deviceLost.title'),
        detail: t('console.signal.deviceLost.detail'),
        hint,
        tone: 'error' as const,
      }
    case 'device_busy':
      return {
        title: t('console.signal.deviceBusy.title'),
        detail: t('console.signal.deviceBusy.detail'),
        hint,
        tone: 'info' as const,
      }
    default:
      return { title: '', detail: '', hint: '', tone: 'info' as const }
  }
})

function handleStreamStatsUpdate(data: any) {
  if (typeof data.clients === 'number') {
    systemStore.updateStreamClients(data.clients)
  }

  if (videoMode.value !== 'mjpeg') {
    if (data.clients_stat && typeof data.clients_stat === 'object') {
      clientsStats.value = data.clients_stat
    }
    return
  }

  if (data.clients_stat && typeof data.clients_stat === 'object') {
    clientsStats.value = data.clients_stat
    const myStats = data.clients_stat[myClientId]
    if (myStats) {
      backendFps.value = myStats.fps || 0
    } else {
      const fpsList = Object.values(data.clients_stat)
        .map((s: any) => s?.fps || 0)
        .filter(f => f > 0)
      backendFps.value = fpsList.length > 0 ? Math.min(...fpsList) : 0
    }
  } else {
    backendFps.value = 0
  }
}

let initialDeviceInfoReceived = false
let initialModeRestoreDone = false
let initialModeRestoreInProgress = false

function normalizeServerMode(mode: string | undefined): VideoMode | null {
  if (!mode) return null
  if (mode === 'webrtc') return 'h264'
  if (mode === 'mjpeg' || mode === 'h264' || mode === 'h265' || mode === 'vp8' || mode === 'vp9') {
    return mode
  }
  return null
}

async function restoreInitialMode(serverMode: VideoMode) {
  if (initialModeRestoreDone || initialModeRestoreInProgress) return
  initialModeRestoreInProgress = true
  videoDebugLog('Restoring initial video mode from backend', {
    serverMode,
    currentMode: videoMode.value,
  })

  try {
    initialDeviceInfoReceived = true
    if (serverMode !== videoMode.value) {
      videoMode.value = serverMode
      localStorage.setItem('videoMode', serverMode)
    }

    if (serverMode !== 'mjpeg') {
      await connectWebRTCOnly(serverMode)
    } else if (mjpegTimestamp.value === 0) {
      refreshVideo()
    }

    initialModeRestoreDone = true
  } finally {
    initialModeRestoreInProgress = false
  }
}

function handleDeviceInfo(data: any) {
  videoDebugLog('Device info event received', {
    streamMode: data.video?.stream_mode,
    configChanging: data.video?.config_changing,
    currentVideoMode: videoMode.value,
    initialDeviceInfoReceived,
    initialModeRestoreDone,
    initialModeRestoreInProgress,
  })
  const prevAudioStreaming = systemStore.audio?.streaming ?? false
  const prevAudioDevice = systemStore.audio?.device ?? null
  systemStore.updateFromDeviceInfo(data)
  ttydStatus.value = data.ttyd ?? null

  const nextAudioStreaming = systemStore.audio?.streaming ?? false
  const nextAudioDevice = systemStore.audio?.device ?? null
  if (
    prevAudioStreaming !== nextAudioStreaming ||
    prevAudioDevice !== nextAudioDevice
  ) {
    void handleAudioStateChanged({
      streaming: nextAudioStreaming,
      device: nextAudioDevice,
    })
  }

  if (data.video?.config_changing) {
    return
  }

  if (data.video?.stream_mode) {
    const serverMode = normalizeServerMode(data.video.stream_mode)
    if (!serverMode) return

    if (!initialDeviceInfoReceived) {
      initialDeviceInfoReceived = true
      if (!initialModeRestoreDone && !initialModeRestoreInProgress) {
        void restoreInitialMode(serverMode)
        return
      }
    }

    if (initialModeRestoreInProgress) return
    if (serverMode !== videoMode.value) {
      syncToServerMode(serverMode)
    }
  }
}

function handleStreamModeChanged(data: { mode: string; previous_mode: string }) {
  videoDebugLog('Stream mode changed event', {
    data,
    currentVideoMode: videoMode.value,
    localSwitching: isModeSwitching.value,
  })
  const newMode = normalizeServerMode(data.mode)
  if (!newMode) return

  if (isModeSwitching.value) {
    console.log('[StreamModeChanged] Mode switch in progress, ignoring event')
    return
  }

  if (newMode !== videoMode.value) {
    syncToServerMode(newMode)
  }
}

let isRefreshingVideo = false
const isModeSwitching = videoSession.localSwitching

function reloadPage() {
  window.location.reload()
}

function refreshVideo() {
  videoDebugLog('Refreshing MJPEG video', {
    videoMode: videoMode.value,
    previousTimestamp: mjpegTimestamp.value,
    streamSignalState: streamSignalState.value,
  })
  backendFps.value = 0
  videoError.value = false
  videoErrorMessage.value = ''
  mjpegFrameReceived.value = false

  isRefreshingVideo = true
  videoLoading.value = true
  mjpegTimestamp.value = Date.now()

  setTimeout(() => {
    isRefreshingVideo = false
    if (videoLoading.value) {
      videoLoading.value = false
    }
  }, 1500)
}

const mjpegTimestamp = ref(0)
const mjpegUrl = computed(() => {
  if (videoMode.value !== 'mjpeg') {
    return ''
  }
  if (mjpegTimestamp.value === 0) {
    return ''
  }
  if (streamSignalState.value !== 'ok') {
    return ''
  }
  return `${streamApi.getMjpegUrl(myClientId)}&t=${mjpegTimestamp.value}`
})

async function connectWebRTCOnly(codec: VideoMode = 'h264') {
  videoDebugLog('Connecting WebRTC without mode switch', {
    codec,
    currentMode: videoMode.value,
    webrtcState: webrtc.state.value,
    sessionId: webrtc.sessionId.value,
  })
  if (videoMode.value === codec && webrtc.isConnected.value && webrtc.videoTrack.value) {
    videoLoading.value = false
    return
  }
  if (retryTimeoutId !== null) {
    clearTimeout(retryTimeoutId)
    retryTimeoutId = null
  }
  if (gracePeriodTimeoutId !== null) {
    clearTimeout(gracePeriodTimeoutId)
    gracePeriodTimeoutId = null
  }
  retryCount = 0
  consecutiveErrors = 0

  mjpegTimestamp.value = 0
  if (videoRef.value) {
    videoRef.value.src = ''
    videoRef.value.removeAttribute('src')
  }

  videoLoading.value = true
  videoError.value = false
  videoErrorMessage.value = ''

  try {
    const success = await connectWebRTCSerial('connectWebRTCOnly')
    videoDebugLog('WebRTC-only connect result', {
      codec,
      success,
      stage: webrtc.connectStage.value,
      sessionId: webrtc.sessionId.value,
    })
    if (success) {
      await rebindWebRTCVideo()

      videoLoading.value = false
      videoMode.value = codec
      if (useDirectH264.value) {
        await ensureDirectAudio()
      } else {
        await unifiedAudio.switchMode('webrtc')
      }
    } else {
      throw new Error('WebRTC connection failed')
    }
  } catch {
    markWebRTCFailure(t('console.webrtcFailed'))
  }
}

async function rebindWebRTCVideo() {
  videoDebugLog('Rebinding WebRTC video element', {
    hasVideoElement: Boolean(webrtcVideoRef.value),
    hasVideoTrack: Boolean(webrtc.videoTrack.value),
    hasAudioTrack: Boolean(webrtc.audioTrack.value),
    sessionId: webrtc.sessionId.value,
  })
  if (!webrtcVideoRef.value) return

  webrtcElementUsable.value = false
  webrtcVideoRef.value.srcObject = null
  await nextTick()

  if (webrtc.videoTrack.value) {
    const stream = webrtc.getMediaStream()
    if (stream) {
      webrtcVideoRef.value.srcObject = stream
      try {
        await webrtcVideoRef.value.play()
      } catch {
      }
      await waitForVideoFirstFrame(webrtcVideoRef.value, 2000)
      const switching = sourceSwitchAwaitingFrame.value
      handleWebRTCVideoResize()
      if (!switching && !frameOverlayFading.value) clearFrameOverlay()
    }
  }
}

async function switchToWebRTC(codec: VideoMode = 'h264') {
  videoDebugLog('Switching to WebRTC mode', {
    codec,
    currentMode: videoMode.value,
    webrtcState: webrtc.state.value,
    sessionId: webrtc.sessionId.value,
  })
  if (retryTimeoutId !== null) {
    clearTimeout(retryTimeoutId)
    retryTimeoutId = null
  }
  if (gracePeriodTimeoutId !== null) {
    clearTimeout(gracePeriodTimeoutId)
    gracePeriodTimeoutId = null
  }
  retryCount = 0
  consecutiveErrors = 0

  mjpegTimestamp.value = 0
  if (videoRef.value) {
    videoRef.value.src = ''
  }

  videoLoading.value = true
  videoError.value = false
  videoErrorMessage.value = ''
  pendingWebRTCReadyGate = true

  try {
    if (webrtc.isConnected.value || webrtc.sessionId.value) {
      await webrtc.disconnect()
    }

    const modeResp = await streamApi.setMode(codec)
    videoDebugLog('Backend setMode response for WebRTC', {
      codec,
      response: modeResp,
    })
    if (modeResp.transition_id) {
      videoSession.registerTransition(modeResp.transition_id)
      const [mode, webrtcReady] = await Promise.all([
        videoSession.waitForModeReady(modeResp.transition_id, 5000),
        videoSession.waitForWebRTCReady(modeResp.transition_id, 3000),
      ])
      videoDebugLog('Backend WebRTC mode transition wait finished', {
        codec,
        transitionId: modeResp.transition_id,
        mode,
        webrtcReady,
      })

      if (mode && mode !== codec && mode !== 'webrtc') {
        console.warn(`[WebRTC] Backend mode_ready returned '${mode}', expected '${codec}', falling back`)
        throw new Error(`Backend switched to unexpected mode: ${mode}`)
      }

      if (!webrtcReady) {
        console.warn('[WebRTC] Backend not ready after timeout, attempting connection anyway')
      } else {
        console.log('[WebRTC] Backend ready signal received, connecting')
      }
    }

    const MAX_ATTEMPTS = 3
    const RETRY_DELAYS = [200, 800]
    let success = false
    for (let attempt = 0; attempt < MAX_ATTEMPTS && !success; attempt++) {
      videoDebugLog('WebRTC connect attempt for mode switch', {
        codec,
        attempt: attempt + 1,
        maxAttempts: MAX_ATTEMPTS,
        stage: webrtc.connectStage.value,
        sessionId: webrtc.sessionId.value,
      })
      if (attempt > 0) {
        const delay = RETRY_DELAYS[attempt - 1] ?? RETRY_DELAYS[RETRY_DELAYS.length - 1]
        console.log(`[WebRTC] Connection failed, retrying in ${delay}ms (${MAX_ATTEMPTS - attempt} attempts left)`)
        await new Promise(resolve => setTimeout(resolve, delay))
      }
      success = await connectWebRTCSerial('switchToWebRTC')
      videoDebugLog('WebRTC connect attempt finished for mode switch', {
        codec,
        attempt: attempt + 1,
        success,
        stage: webrtc.connectStage.value,
        sessionId: webrtc.sessionId.value,
      })
    }
    if (success) {
      await rebindWebRTCVideo()

      videoLoading.value = false

      if (useDirectH264.value) {
        await ensureDirectAudio()
      } else {
        await unifiedAudio.switchMode('webrtc')
      }
    } else {
      throw new Error('WebRTC connection failed')
    }
  } catch {
    markWebRTCFailure(t('console.webrtcFailed'))
  }
}

async function switchToMJPEG() {
  videoDebugLog('Switching to MJPEG mode', {
    currentMode: videoMode.value,
    webrtcState: webrtc.state.value,
    sessionId: webrtc.sessionId.value,
  })
  videoLoading.value = true
  videoError.value = false
  videoErrorMessage.value = ''
  pendingWebRTCReadyGate = false
  await stopWebRTCClientActivity()

  try {
    const modeResp = await streamApi.setMode('mjpeg')
    videoDebugLog('Backend setMode response for MJPEG', modeResp)
    if (modeResp.transition_id) {
      videoSession.registerTransition(modeResp.transition_id)
      const mode = await videoSession.waitForModeReady(modeResp.transition_id, 5000)
      if (mode && mode !== 'mjpeg') {
        console.warn(`[MJPEG] Backend mode_ready returned '${mode}', expected 'mjpeg'`)
      }
    }
  } catch (e) {
    console.error('Failed to switch to MJPEG mode:', e)
  }

  if (webrtcVideoRef.value) {
    webrtcVideoRef.value.srcObject = null
  }

  unifiedAudio.switchMode('ws')

  refreshVideo()
}

function syncToServerMode(mode: VideoMode) {
  videoDebugLog('Syncing frontend video mode to backend mode', {
    mode,
    currentMode: videoMode.value,
    localSwitching: videoSession.localSwitching.value,
    backendSwitching: videoSession.backendSwitching.value,
  })
  if (videoSession.localSwitching.value || videoSession.backendSwitching.value) return
  if (mode === videoMode.value) return

  videoMode.value = mode
  localStorage.setItem('videoMode', mode)

  if (mode !== 'mjpeg') {
    connectWebRTCOnly(mode)
  } else {
    void stopWebRTCClientActivity()
    refreshVideo()
  }
}

async function handleVideoModeChange(mode: VideoMode) {
  videoDebugLog('User requested video mode change', {
    requestedMode: mode,
    currentMode: videoMode.value,
    webrtcState: webrtc.state.value,
    sessionId: webrtc.sessionId.value,
  })
  if (mode === videoMode.value) return
  if (!videoSession.tryStartLocalSwitch()) {
    console.log('[VideoMode] Switch throttled or in progress, ignoring')
    return
  }

  try {
    captureFrameOverlay()

    if (mode !== 'mjpeg') {
      mjpegTimestamp.value = 0
      if (videoRef.value) {
        videoRef.value.src = ''
        videoRef.value.removeAttribute('src')
      }
      await new Promise(resolve => setTimeout(resolve, 50))
    }

    videoMode.value = mode
    localStorage.setItem('videoMode', mode)

    if (mode !== 'mjpeg') {
      await switchToWebRTC(mode)
    } else {
      await switchToMJPEG()
    }
  } finally {
    videoSession.endLocalSwitch()
  }
}

watch(() => webrtc.videoTrack.value, async (track) => {
  videoDebugLog('WebRTC video track ref changed', {
    hasTrack: Boolean(track),
    trackId: track?.id,
    readyState: track?.readyState,
    muted: track?.muted,
    videoMode: videoMode.value,
  })
  if (track && webrtcVideoRef.value && videoMode.value !== 'mjpeg') {
    await rebindWebRTCVideo()
  }
})

watch(showTerminal, (visible) => {
  if (!visible) showTerminalDialog.value = false
})


watch(() => webrtc.audioTrack.value, async (track) => {
  videoDebugLog('WebRTC audio track ref changed', {
    hasTrack: Boolean(track),
    trackId: track?.id,
    readyState: track?.readyState,
    muted: track?.muted,
    videoMode: videoMode.value,
  })
  if (track && webrtcVideoRef.value && videoMode.value !== 'mjpeg') {
    const currentStream = webrtcVideoRef.value.srcObject as MediaStream | null
    if (currentStream && currentStream.getAudioTracks().length === 0) {
      currentStream.addTrack(track)
    }
  }
})

watch(webrtcVideoRef, (el) => {
  unifiedAudio.setWebRTCElement(el)
}, { immediate: true })

watch(webrtc.stats, (stats) => {
  if (videoMode.value !== 'mjpeg' && stats.framesPerSecond > 0) {
    videoDebugLog('WebRTC video stats updated with active frames', {
      fps: stats.framesPerSecond,
      frameWidth: stats.frameWidth,
      frameHeight: stats.frameHeight,
      packetsReceived: stats.packetsReceived,
      packetsLost: stats.packetsLost,
      localCandidateType: stats.localCandidateType,
      remoteCandidateType: stats.remoteCandidateType,
      transportProtocol: stats.transportProtocol,
      isRelay: stats.isRelay,
    })
  }
  if (videoMode.value !== 'mjpeg' && stats.framesPerSecond > 0) {
    backendFps.value = Math.round(stats.framesPerSecond)
    systemStore.setStreamOnline(true)
  }
}, { deep: true })

watch(() => webrtc.state.value, (newState, oldState) => {
  console.log('[WebRTC] State changed:', oldState, '->', newState)
  videoDebugLog('WebRTC state watcher observed change', {
    oldState,
    newState,
    stage: webrtc.connectStage.value,
    sessionId: webrtc.sessionId.value,
    videoMode: videoMode.value,
    videoLoading: videoLoading.value,
    suppressAutoReconnect: shouldSuppressAutoReconnect(),
  })

  if (webrtcReconnectTimeout) {
    clearTimeout(webrtcReconnectTimeout)
    webrtcReconnectTimeout = null
  }

  if (videoMode.value !== 'mjpeg') {
    if (newState === 'connected') {
      systemStore.setStreamOnline(true)
      webrtcReconnectFailures = 0
      if (videoLoading.value) {
        void rebindWebRTCVideo().then(() => {
          videoLoading.value = false
        })
      }
    }
  }

  if (shouldSuppressAutoReconnect()) {
    return
  }

  if (newState === 'disconnected' && oldState === 'connected' && videoMode.value !== 'mjpeg') {
    videoDebugLog('Scheduling WebRTC auto reconnect after disconnect', {
      failures: webrtcReconnectFailures,
      sessionId: webrtc.sessionId.value,
    })
    webrtcReconnectTimeout = setTimeout(async () => {
      if (videoMode.value !== 'mjpeg' && webrtc.state.value === 'disconnected') {
        try {
          const success = await connectWebRTCSerial('auto reconnect')
          if (!success) {
            webrtcReconnectFailures += 1
            if (webrtcReconnectFailures >= 2) {
              markWebRTCFailure(t('console.webrtcFailed'))
            }
          }
        } catch {
          webrtcReconnectFailures += 1
          if (webrtcReconnectFailures >= 2) {
            markWebRTCFailure(t('console.webrtcFailed'))
          }
        }
      }
    }, 1000)
  }

  if (newState === 'failed' && videoMode.value !== 'mjpeg') {
    webrtcReconnectFailures += 1
    if (webrtcReconnectFailures >= 2) {
      markWebRTCFailure(t('console.webrtcFailed'))
    } else {
      webrtcReconnectTimeout = setTimeout(async () => {
        if (videoMode.value !== 'mjpeg' && webrtc.state.value !== 'connected') {
          const success = await connectWebRTCSerial('auto reconnect after failed')
          if (!success) {
            markWebRTCFailure(t('console.webrtcFailed'))
          }
        }
      }, 1000)
    }
  }
})

async function toggleFullscreen() {
  if (!videoWorkspaceRef.value) return
  if (!document.fullscreenElement) {
    await videoWorkspaceRef.value.requestFullscreen()
    isFullscreen.value = true
  } else {
    await document.exitFullscreen()
    isFullscreen.value = false
  }
}

async function logout() {
  await authStore.logout()
  router.push('/login')
}

async function handleChangePassword() {
  if (!newPassword.value || !confirmPassword.value) {
    toast.error(t('auth.passwordRequired'))
    return
  }

  if (newPassword.value !== confirmPassword.value) {
    toast.error(t('auth.passwordMismatch'))
    return
  }

  if (newPassword.value.length < 4) {
    toast.error(t('auth.passwordTooShort'))
    return
  }

  changingPassword.value = true
  try {
    await authApi.changePassword(currentPassword.value, newPassword.value)

    currentPassword.value = ''
    newPassword.value = ''
    confirmPassword.value = ''
    changePasswordDialogOpen.value = false
  } catch (e) {
    console.info('[ChangePassword] Failed:', e)
  } finally {
    changingPassword.value = false
  }
}

function openTerminal() {
  if (!showTerminal.value) return
  if (!ttydStatus.value?.running) return
  showTerminalDialog.value = true
}

async function handlePowerShort() {
  try {
    await atxApi.power('short')
    await systemStore.fetchAtxState()
  } catch {
  }
}

async function handlePowerLong() {
  try {
    await atxApi.power('long')
    await systemStore.fetchAtxState()
  } catch {
  }
}

async function handleReset() {
  try {
    await atxApi.power('reset')
    await systemStore.fetchAtxState()
  } catch {
  }
}

async function handleWol(mac: string) {
  try {
    await atxConfigApi.sendWol(mac)
  } catch (e) {
    toast.error(t('atx.wolFailed'))
  }
}

function handleHidError(_error: any, _operation: string) {
}

async function transmitKeyboardEvent(type: 'down' | 'up', key: CanonicalKey, modifier?: number) {
  if (videoMode.value !== 'mjpeg' && webrtc.dataChannelReady.value) {
    const event: HidKeyboardEvent = {
      type: type === 'down' ? 'keydown' : 'keyup',
      key,
      modifier,
    }
    const sent = webrtc.sendKeyboard(event)
    if (sent) return
  }
  await hidApi.keyboard(type, key, modifier)
}

function sendKeyboardEvent(type: 'down' | 'up', key: CanonicalKey, modifier?: number) {
  transmitKeyboardEvent(type, key, modifier).catch(err => handleHidError(err, `keyboard ${type}`))
}

function cancelShortcut() {
  shortcutController?.abort()
}

async function executeShortcut(shortcut: KeyboardShortcut) {
  if (shortcutBusy.value || !isConsoleActive.value || hidStatus.value !== 'connected') return
  if (pressedKeys.value.length || activeModifierMask.value || keyboardLockPending.value) {
    toast.info(t('shortcuts.releaseKeys'))
    return
  }
  const controller = new AbortController()
  shortcutController = controller
  shortcutBusy.value = true
  // Unlike the low-latency WebRTC channel (limited retransmissions), WebSocket
  // delivers the whole chord reliably and in order, independent of video mode.
  try {
    await executeKeyboardShortcut(shortcut, async (type, key, modifier) => {
      if (type === 'down' && hidStatus.value !== 'connected') throw new Error('HID disconnected')
      const event: HidKeyboardEvent = { type: type === 'down' ? 'keydown' : 'keyup', key, modifier }
      await hidWs.sendKeyboard(event)
    }, {
      signal: controller.signal,
    })
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') {
      if (isConsoleActive.value) toast.info(t('shortcuts.stopped'))
    } else {
      console.error('[Shortcuts] Send failed:', error)
      toast.error(t('shortcuts.failed'))
    }
  } finally {
    shortcutController = null
    shortcutBusy.value = false
  }
}

watch(hidStatus, status => {
  if (status !== 'connected') shortcutController?.abort(new Error('HID disconnected'))
}, { flush: 'sync' })
watch([hidWs.connected, hidWs.networkError, hidWs.hidUnavailable], ([connected, error, unavailable]) => {
  if (!connected || error || unavailable) shortcutController?.abort(new Error('HID WebSocket disconnected'))
}, { flush: 'sync' })
watch([videoMode, consoleLayout], cancelShortcut, { flush: 'sync' })

async function toggleKeyboardLock(key: CanonicalKey.CapsLock | CanonicalKey.NumLock | CanonicalKey.ScrollLock) {
  if (!keyboardLedEnabled.value || hidStatus.value !== 'connected'
    || shortcutBusy.value || keyboardLockPending.value || pressedKeys.value.includes(key)) return

  keyboardLockPending.value = true
  try {
    try {
      await transmitKeyboardEvent('down', key, activeModifierMask.value)
      await new Promise(resolve => setTimeout(resolve, 100))
    } finally {
      await transmitKeyboardEvent('up', key, activeModifierMask.value)
    }
  } catch {
    toast.error(t('infobar.toggleLockFailed'))
  } finally {
    keyboardLockPending.value = false
  }
}

function sendMouseEvent(data: { type: 'move' | 'move_abs' | 'down' | 'up' | 'scroll'; x?: number; y?: number; button?: 'left' | 'right' | 'middle'; scroll?: number }) {
  if (videoMode.value !== 'mjpeg' && webrtc.dataChannelReady.value) {
    const event: HidMouseEvent = {
      type: data.type === 'move_abs' ? 'moveabs' : data.type,
      x: data.x,
      y: data.y,
      button: data.button === 'left' ? 0 : data.button === 'middle' ? 1 : data.button === 'right' ? 2 : undefined,
      scroll: data.scroll,
    }
    const sent = webrtc.sendMouse(event)
    if (sent) return
  }
  hidApi.mouse(data).catch(err => handleHidError(err, `mouse ${data.type}`))
}

function shouldBlockKey(e: KeyboardEvent): boolean {
  if (isFullscreen.value) {
    return true
  }

  const key = e.key.toUpperCase()

  if (e.ctrlKey && ['W', 'T', 'N'].includes(key)) return false

  if (key === 'F11') return false

  if (e.altKey && key === 'TAB') return false

  return true
}

function handleKeyDown(e: KeyboardEvent) {
  if (shortcutBusy.value || document.querySelector('[data-keyboard-shortcuts]')
    || (e.target instanceof Element && e.target.closest('[data-shortcut-surface]'))) return
  const container = videoContainerRef.value
  if (!container) return

  if (!isFullscreen.value && !container.contains(document.activeElement)) return

  if (shouldBlockKey(e)) {
    e.preventDefault()
    e.stopPropagation()
  }

  if (!isFullscreen.value && (e.metaKey || e.key === 'Meta')) {
  }

  const canonicalKey = keyboardEventToCanonicalKey(e.code, e.key)
  if (canonicalKey === undefined) {
    console.warn(`[HID] Unmapped key down: code=${e.code}, key=${e.key}`)
    return
  }

  if (!pressedKeys.value.includes(canonicalKey)) {
    pressedKeys.value = [...pressedKeys.value, canonicalKey]
  }

  const modifierMask = updateModifierMaskForKey(activeModifierMask.value, canonicalKey, true)
  activeModifierMask.value = modifierMask
  sendKeyboardEvent('down', canonicalKey, modifierMask)
}

function handleKeyUp(e: KeyboardEvent) {
  if (shortcutBusy.value) return
  const canonicalKey = keyboardEventToCanonicalKey(e.code, e.key)
  // A local Tab/Enter can move focus before keyup. Only release keys whose
  // keydown was actually forwarded; do release them after focus moves away.
  if (canonicalKey === undefined || !pressedKeys.value.includes(canonicalKey)) return
  const localShortcut = document.querySelector('[data-keyboard-shortcuts]')
    || (e.target instanceof Element && e.target.closest('[data-shortcut-surface]'))
  if (!localShortcut && shouldBlockKey(e)) {
    e.preventDefault()
    e.stopPropagation()
  }

  pressedKeys.value = pressedKeys.value.filter(k => k !== canonicalKey)

  const modifierMask = updateModifierMaskForKey(activeModifierMask.value, canonicalKey, false)
  activeModifierMask.value = modifierMask
  sendKeyboardEvent('up', canonicalKey, modifierMask)
}

function getActiveVideoElement(): HTMLImageElement | HTMLVideoElement | HTMLCanvasElement | null {
  if (videoMode.value === 'mjpeg') return videoRef.value
  // 直连 H.264 时画面在 canvas 上,坐标映射必须用 canvas,否则隐藏的 <video> 宽高为 0
  if (useDirectH264.value) return h264CanvasRef.value
  return webrtcVideoRef.value
}

function getActiveVideoAspectRatio(): number | null {
  if (videoMode.value !== 'mjpeg') {
    const video = webrtcVideoRef.value
    if (video?.videoWidth && video.videoHeight) {
      return video.videoWidth / video.videoHeight
    }
  } else {
    const image = videoRef.value
    if (image?.naturalWidth && image.naturalHeight) {
      return image.naturalWidth / image.naturalHeight
    }
  }

  const source = videoSourceSize.value
  return source ? source.width / source.height : null
}

function getRenderedVideoRect() {
  const videoElement = getActiveVideoElement()
  if (!videoElement) return null

  const rect = videoElement.getBoundingClientRect()
  if (rect.width <= 0 || rect.height <= 0) return null

  // For a quarter turn, the transformed element already describes the exact
  // visible portrait frame. Its original landscape aspect ratio must not be
  // used to add artificial letterboxing here.
  if (videoRotation.value === 90 || videoRotation.value === 270) {
    return rect
  }

  const contentAspectRatio = getActiveVideoAspectRatio()
  if (!contentAspectRatio) {
    return rect
  }

  const boxAspectRatio = rect.width / rect.height
  if (!Number.isFinite(boxAspectRatio) || boxAspectRatio <= 0) {
    return rect
  }

  if (boxAspectRatio > contentAspectRatio) {
    const width = rect.height * contentAspectRatio
    return {
      left: rect.left + (rect.width - width) / 2,
      top: rect.top,
      width,
      height: rect.height,
    }
  }

  const height = rect.width / contentAspectRatio
  return {
    left: rect.left,
    top: rect.top + (rect.height - height) / 2,
    width: rect.width,
    height,
  }
}

function rotateAbsolutePosition(x: number, y: number) {
  switch (videoRotation.value) {
    case 90:
      return { x: y, y: 1 - x }
    case 180:
      return { x: 1 - x, y: 1 - y }
    case 270:
      return { x: 1 - y, y: x }
    default:
      return { x, y }
  }
}

function rotateRelativeDelta(dx: number, dy: number) {
  switch (videoRotation.value) {
    case 90:
      return { dx: dy, dy: -dx }
    case 180:
      return { dx: -dx, dy: -dy }
    case 270:
      return { dx: -dy, dy: dx }
    default:
      return { dx, dy }
  }
}

function getAbsoluteMousePosition(e: MouseEvent) {
  const rect = getRenderedVideoRect()
  if (!rect) return null

  const normalizedX = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width))
  const normalizedY = Math.max(0, Math.min(1, (e.clientY - rect.top) / rect.height))

  const sourcePosition = rotateAbsolutePosition(normalizedX, normalizedY)
  return {
    x: Math.round(sourcePosition.x * 32767),
    y: Math.round(sourcePosition.y * 32767),
  }
}

function getLocalRenderedVideoBounds() {
  const container = videoContainerRef.value
  const renderedRect = getRenderedVideoRect()
  if (!container || !renderedRect) return null

  const containerRect = container.getBoundingClientRect()
  return {
    left: renderedRect.left - containerRect.left,
    top: renderedRect.top - containerRect.top,
    right: renderedRect.left - containerRect.left + renderedRect.width,
    bottom: renderedRect.top - containerRect.top + renderedRect.height,
  }
}

function updateLocalCrosshairFromEvent(e: MouseEvent) {
  if (!cursorVisible.value) {
    localCrosshairPos.value = null
    return
  }
  const container = videoContainerRef.value
  if (!container) return

  const rect = container.getBoundingClientRect()
  const bounds = getLocalRenderedVideoBounds()
  if (rect.width <= 0 || rect.height <= 0 || !bounds) return

  if (mouseMode.value === 'relative' && isPointerLocked.value) {
    updateLocalCrosshairByDelta(e.movementX, e.movementY)
    return
  }

  localCrosshairPos.value = {
    x: Math.max(bounds.left, Math.min(bounds.right, e.clientX - rect.left)),
    y: Math.max(bounds.top, Math.min(bounds.bottom, e.clientY - rect.top)),
  }
}

function updateLocalCrosshairByDelta(dx: number, dy: number) {
  if (!cursorVisible.value) {
    localCrosshairPos.value = null
    return
  }

  const container = videoContainerRef.value
  if (!container) return

  const bounds = getLocalRenderedVideoBounds()
  if (!bounds) return

  const current = localCrosshairPos.value ?? {
    x: (bounds.left + bounds.right) / 2,
    y: (bounds.top + bounds.bottom) / 2,
  }
  localCrosshairPos.value = {
    x: Math.max(bounds.left, Math.min(bounds.right, current.x + dx)),
    y: Math.max(bounds.top, Math.min(bounds.bottom, current.y + dy)),
  }
}

function handleMouseLeaveVideo() {
  if (!isPointerLocked.value) {
    localCrosshairPos.value = null
  }
}

function sendTouchClick(button: 'left' | 'right') {
  flushPendingMouseMovesImmediately()
  sendMouseEvent({ type: 'down', button })
  sendMouseEvent({ type: 'up', button })
}

function clearPendingTouchTap(commitRelativeClick = false) {
  const tap = pendingTouchTap
  pendingTouchTap = null

  if (!tap) return
  if (tap.timer !== null) {
    clearTimeout(tap.timer)
  }
  if (commitRelativeClick && tap.mode === 'relative') {
    sendTouchClick('left')
  }
}

function schedulePendingTouchTap(mode: 'absolute' | 'relative', x: number, y: number) {
  const tap: PendingTouchTap = {
    mode,
    x,
    y,
    timestamp: Date.now(),
    timer: null,
  }
  tap.timer = setTimeout(() => {
    if (pendingTouchTap === tap) {
      clearPendingTouchTap(true)
    }
  }, TOUCH_DOUBLE_TAP_MS)
  pendingTouchTap = tap
}

function clearTouchPointer() {
  const activePointer = touchPointer
  touchPointer = null

  if (!activePointer) return
  if (activePointer.longPressTimer !== null) {
    clearTimeout(activePointer.longPressTimer)
  }

  const container = videoContainerRef.value
  if (container) {
    try {
      if (container.hasPointerCapture(activePointer.pointerId)) {
        container.releasePointerCapture(activePointer.pointerId)
      }
    } catch {
      // Pointer capture may already have been released by the browser.
    }
  }

  if (activePointer.leftButtonDown) {
    flushPendingMouseMovesImmediately()
    sendMouseEvent({ type: 'up', button: 'left' })
  }
}

function resetTouchInput() {
  clearTouchPointer()
  clearPendingTouchTap(false)
}

function sendAbsoluteTouchPosition(e: PointerEvent, immediate = false) {
  const absolutePosition = getAbsoluteMousePosition(e)
  if (!absolutePosition) return

  mousePosition.value = absolutePosition
  updateLocalCrosshairFromEvent(e)

  if (immediate) {
    sendMouseEvent({ type: 'move_abs', ...absolutePosition })
    pendingMouseMove = null
    return
  }

  pendingMouseMove = { type: 'move_abs', ...absolutePosition }
  requestMouseMoveFlush()
}

function handleTouchPointerDown(e: PointerEvent) {
  if (e.pointerType !== 'touch') return

  e.preventDefault()

  const container = videoContainerRef.value
  if (!container || touchPointer !== null) return

  if (document.activeElement !== container) {
    container.focus()
  }

  const previousTap = pendingTouchTap
  const now = Date.now()
  const doubleTapDistanceX = previousTap ? e.clientX - previousTap.x : 0
  const doubleTapDistanceY = previousTap ? e.clientY - previousTap.y : 0
  const doubleTapCandidate = !!previousTap
    && previousTap.mode === mouseMode.value
    && now - previousTap.timestamp <= TOUCH_DOUBLE_TAP_MS
    && doubleTapDistanceX * doubleTapDistanceX + doubleTapDistanceY * doubleTapDistanceY
      <= TOUCH_DOUBLE_TAP_DISTANCE_PX ** 2

  clearPendingTouchTap(!doubleTapCandidate)

  const activePointer: TouchPointerState = {
    pointerId: e.pointerId,
    mode: mouseMode.value,
    startX: e.clientX,
    startY: e.clientY,
    lastX: e.clientX,
    lastY: e.clientY,
    maxDistanceSquared: 0,
    longPressTimer: null,
    leftButtonDown: false,
    doubleTapCandidate,
  }
  touchPointer = activePointer

  if (activePointer.mode === 'absolute') {
    sendAbsoluteTouchPosition(e, true)
  }

  activePointer.longPressTimer = setTimeout(() => {
    if (
      touchPointer !== activePointer
      || mouseMode.value !== activePointer.mode
      || activePointer.maxDistanceSquared > TOUCH_TAP_MOVE_THRESHOLD_PX ** 2
    ) return

    if (activePointer.doubleTapCandidate) {
      activePointer.doubleTapCandidate = false
      if (activePointer.mode === 'relative') {
        sendTouchClick('left')
      }
    }
    flushPendingMouseMovesImmediately()
    activePointer.leftButtonDown = true
    sendMouseEvent({ type: 'down', button: 'left' })
  }, TOUCH_LONG_PRESS_MS)

  try {
    container.setPointerCapture(e.pointerId)
  } catch {
    // The gesture can still be handled while it remains inside the video area.
  }
}

function handleTouchPointerMove(e: PointerEvent) {
  const activePointer = touchPointer
  if (
    e.pointerType !== 'touch'
    || !activePointer
    || activePointer.pointerId !== e.pointerId
    || mouseMode.value !== activePointer.mode
  ) return

  e.preventDefault()

  const distanceX = e.clientX - activePointer.startX
  const distanceY = e.clientY - activePointer.startY
  const previousMaxDistanceSquared = activePointer.maxDistanceSquared
  activePointer.maxDistanceSquared = Math.max(
    activePointer.maxDistanceSquared,
    distanceX * distanceX + distanceY * distanceY,
  )

  if (
    previousMaxDistanceSquared <= TOUCH_TAP_MOVE_THRESHOLD_PX ** 2
    && activePointer.maxDistanceSquared > TOUCH_TAP_MOVE_THRESHOLD_PX ** 2
  ) {
    if (activePointer.longPressTimer !== null) {
      clearTimeout(activePointer.longPressTimer)
      activePointer.longPressTimer = null
    }
    if (activePointer.doubleTapCandidate) {
      activePointer.doubleTapCandidate = false
      if (activePointer.mode === 'relative') {
        sendTouchClick('left')
      }
    }
  }

  if (activePointer.mode === 'absolute') {
    sendAbsoluteTouchPosition(e)
    return
  }

  // Keep sub-pixel movement as a remainder instead of losing it on every event.
  const dx = Math.trunc(e.clientX - activePointer.lastX)
  const dy = Math.trunc(e.clientY - activePointer.lastY)
  if (dx === 0 && dy === 0) return

  activePointer.lastX += dx
  activePointer.lastY += dy
  const rotatedDelta = rotateRelativeDelta(dx, dy)
  accumulatedDelta.x += rotatedDelta.dx
  accumulatedDelta.y += rotatedDelta.dy
  mousePosition.value = {
    x: mousePosition.value.x + rotatedDelta.dx,
    y: mousePosition.value.y + rotatedDelta.dy,
  }
  updateLocalCrosshairByDelta(dx, dy)
  requestMouseMoveFlush()
}

function registerTouchTap(activePointer: TouchPointerState) {
  if (activePointer.doubleTapCandidate) {
    sendTouchClick('right')
    return
  }

  schedulePendingTouchTap(activePointer.mode, activePointer.startX, activePointer.startY)
}

function finishTouchPointer(e: PointerEvent, allowTap: boolean) {
  const activePointer = touchPointer
  if (e.pointerType !== 'touch' || !activePointer || activePointer.pointerId !== e.pointerId) return

  e.preventDefault()

  if (allowTap && mouseMode.value === activePointer.mode) {
    handleTouchPointerMove(e)
  }

  const isTap = allowTap
    && mouseMode.value === activePointer.mode
    && !activePointer.leftButtonDown
    && activePointer.maxDistanceSquared <= TOUCH_TAP_MOVE_THRESHOLD_PX ** 2
  const wasDragging = activePointer.leftButtonDown

  if (!allowTap && activePointer.doubleTapCandidate && activePointer.mode === 'relative') {
    activePointer.doubleTapCandidate = false
    sendTouchClick('left')
  }

  clearTouchPointer()

  if (!wasDragging && isTap) {
    registerTouchTap(activePointer)
  }
}

function handleTouchPointerUp(e: PointerEvent) {
  finishTouchPointer(e, true)
}

function handleTouchPointerCancel(e: PointerEvent) {
  finishTouchPointer(e, false)
}

function handleMouseMove(e: MouseEvent) {
  updateLocalCrosshairFromEvent(e)

  const videoElement = getActiveVideoElement()
  if (!videoElement) return

  if (mouseMode.value === 'absolute') {
    const absolutePosition = getAbsoluteMousePosition(e)
    if (!absolutePosition) return
    const { x, y } = absolutePosition

    mousePosition.value = { x, y }
    pendingMouseMove = { type: 'move_abs', x, y }
    requestMouseMoveFlush()
  } else {
    if (isPointerLocked.value) {
      const dx = e.movementX
      const dy = e.movementY

      if (dx !== 0 || dy !== 0) {
        const rotatedDelta = rotateRelativeDelta(dx, dy)
        accumulatedDelta.x += rotatedDelta.dx
        accumulatedDelta.y += rotatedDelta.dy
        requestMouseMoveFlush()
      }

      const rotatedDelta = rotateRelativeDelta(dx, dy)
      mousePosition.value = {
        x: mousePosition.value.x + rotatedDelta.dx,
        y: mousePosition.value.y + rotatedDelta.dy,
      }
    }
  }
}

function hasPendingMouseMove(): boolean {
  if (mouseMode.value === 'absolute') return pendingMouseMove !== null
  return accumulatedDelta.x !== 0 || accumulatedDelta.y !== 0
}

function flushMouseMoveOnce(): boolean {
  if (mouseMode.value === 'absolute') {
    if (!pendingMouseMove) return false
    sendMouseEvent(pendingMouseMove)
    pendingMouseMove = null
    return true
  }

  if (accumulatedDelta.x === 0 && accumulatedDelta.y === 0) return false

  const clampedDx = Math.max(-127, Math.min(127, accumulatedDelta.x))
  const clampedDy = Math.max(-127, Math.min(127, accumulatedDelta.y))

  sendMouseEvent({ type: 'move', x: clampedDx, y: clampedDy })

  accumulatedDelta.x -= clampedDx
  accumulatedDelta.y -= clampedDy
  return true
}

function scheduleMouseMoveFlush() {
  if (mouseFlushTimer !== null) return

  const interval = mouseMoveSendIntervalMs
  const now = Date.now()
  const elapsed = now - lastMouseMoveSendTime
  const delay = interval <= 0 ? 0 : Math.max(0, interval - elapsed)

  mouseFlushTimer = setTimeout(() => {
    mouseFlushTimer = null

    const burstLimit = mouseMoveSendIntervalMs <= 0 ? 8 : 1
    let sent = false
    for (let i = 0; i < burstLimit; i++) {
      if (!flushMouseMoveOnce()) break
      sent = true
      if (!hasPendingMouseMove()) break
    }
    if (sent) lastMouseMoveSendTime = Date.now()

    if (hasPendingMouseMove()) {
      scheduleMouseMoveFlush()
    }
  }, delay)
}

function requestMouseMoveFlush() {
  const interval = mouseMoveSendIntervalMs
  const now = Date.now()

  if (interval <= 0 || now - lastMouseMoveSendTime >= interval) {
    const burstLimit = interval <= 0 ? 8 : 1
    let sent = false
    for (let i = 0; i < burstLimit; i++) {
      if (!flushMouseMoveOnce()) break
      sent = true
      if (!hasPendingMouseMove()) break
    }
    if (sent) lastMouseMoveSendTime = Date.now()

    if (hasPendingMouseMove()) {
      scheduleMouseMoveFlush()
    }
    return
  }

  scheduleMouseMoveFlush()
}

function flushPendingMouseMovesImmediately() {
  if (mouseFlushTimer !== null) {
    clearTimeout(mouseFlushTimer)
    mouseFlushTimer = null
  }

  let sent = false
  while (flushMouseMoveOnce()) {
    sent = true
  }
  if (sent) {
    lastMouseMoveSendTime = Date.now()
  }
}

const pressedMouseButton = ref<'left' | 'right' | 'middle' | null>(null)

function handleMouseDown(e: MouseEvent) {
  e.preventDefault()

  const container = videoContainerRef.value
  if (container && document.activeElement !== container) {
    if (typeof container.focus === 'function') {
      container.focus()
    }
  }

  if (mouseMode.value === 'relative' && !isPointerLocked.value) {
    requestPointerLock()
    return
  }

  if (mouseMode.value === 'absolute') {
    const absolutePosition = getAbsoluteMousePosition(e)
    if (absolutePosition) {
      mousePosition.value = absolutePosition
      sendMouseEvent({ type: 'move_abs', ...absolutePosition })
      pendingMouseMove = null
    }
  }

  const button = e.button === 0 ? 'left' : e.button === 2 ? 'right' : 'middle'
  pressedMouseButton.value = button
  sendMouseEvent({ type: 'down', button })
}

function handleMouseUp(e: MouseEvent) {
  e.preventDefault()
  handleMouseUpInternal(e.button)
}

function handleWindowMouseUp(e: MouseEvent) {
  if (pressedMouseButton.value !== null) {
    handleMouseUpInternal(e.button)
  }
}

function handleMouseUpInternal(rawButton: number) {
  if (mouseMode.value === 'relative' && !isPointerLocked.value) {
    pressedMouseButton.value = null
    return
  }

  const button = rawButton === 0 ? 'left' : rawButton === 2 ? 'right' : 'middle'

  if (pressedMouseButton.value !== button) {
    return
  }

  pressedMouseButton.value = null
  sendMouseEvent({ type: 'up', button })
}

function handleWheel(e: WheelEvent) {
  e.preventDefault()
  const scroll = e.deltaY > 0 ? -1 : 1
  sendMouseEvent({ type: 'scroll', scroll })
}

function handleContextMenu(e: MouseEvent) {
  e.preventDefault()
}

function requestPointerLock() {
  const container = videoContainerRef.value
  if (!container) return

  container.requestPointerLock().catch((err: Error) => {
    toast.error(t('console.pointerLockFailed'), {
      description: err.message,
    })
  })
}

function exitPointerLock() {
  if (document.pointerLockElement) {
    document.exitPointerLock()
  }
}

function handlePointerLockChange() {
  const container = videoContainerRef.value
  isPointerLocked.value = document.pointerLockElement === container

  if (isPointerLocked.value) {
    mousePosition.value = { x: 0, y: 0 }
    if (cursorVisible.value && container) {
      const bounds = getLocalRenderedVideoBounds()
      if (bounds) {
        localCrosshairPos.value = {
          x: (bounds.left + bounds.right) / 2,
          y: (bounds.top + bounds.bottom) / 2,
        }
      }
    }
  }
}

function handlePointerLockError() {
  isPointerLocked.value = false
}

function handleFullscreenChange() {
  isFullscreen.value = !!document.fullscreenElement
}

function handleBlur() {
  cancelShortcut()
  resetTouchInput()
  pressedKeys.value = []
  activeModifierMask.value = 0
  if (pressedMouseButton.value !== null) {
    const button = pressedMouseButton.value
    pressedMouseButton.value = null
    sendMouseEvent({ type: 'up', button })
  }
}

function handleCursorVisibilityChange(e: Event) {
  const customEvent = e as CustomEvent<{ visible: boolean }>
  cursorVisible.value = customEvent.detail.visible
  if (!cursorVisible.value) {
    localCrosshairPos.value = null
  }
}

function clampMouseMoveSendIntervalMs(ms: number): number {
  if (!Number.isFinite(ms)) return DEFAULT_MOUSE_MOVE_SEND_INTERVAL_MS
  return Math.max(0, Math.min(1000, Math.floor(ms)))
}

function loadMouseMoveSendIntervalFromStorage(): number {
  const raw = localStorage.getItem('hidMouseThrottle')
  const parsed = raw === null ? NaN : Number(raw)
  return clampMouseMoveSendIntervalMs(
    Number.isFinite(parsed) ? parsed : DEFAULT_MOUSE_MOVE_SEND_INTERVAL_MS
  )
}

function setMouseMoveSendInterval(ms: number) {
  mouseMoveSendIntervalMs = clampMouseMoveSendIntervalMs(ms)

  if (mouseFlushTimer !== null) {
    clearTimeout(mouseFlushTimer)
    mouseFlushTimer = null
  }
  if (hasPendingMouseMove()) {
    requestMouseMoveFlush()
  }
}

function handleMouseSendIntervalChange(e: Event) {
  const customEvent = e as CustomEvent<{ intervalMs: number }>
  setMouseMoveSendInterval(customEvent.detail?.intervalMs)
}

function handleMouseSendIntervalStorage(e: StorageEvent) {
  if (e.key !== 'hidMouseThrottle') return
  setMouseMoveSendInterval(loadMouseMoveSendIntervalFromStorage())
}

function registerInteractionListeners() {
  if (interactionListenersBound) return

  window.addEventListener('keydown', handleKeyDown)
  window.addEventListener('keyup', handleKeyUp)
  window.addEventListener('blur', handleBlur)
  window.addEventListener('mouseup', handleWindowMouseUp)
  window.addEventListener('hidCursorVisibilityChanged', handleCursorVisibilityChange as EventListener)
  window.addEventListener('hidMouseSendIntervalChanged', handleMouseSendIntervalChange as EventListener)
  window.addEventListener('storage', handleMouseSendIntervalStorage)

  document.addEventListener('pointerlockchange', handlePointerLockChange)
  document.addEventListener('pointerlockerror', handlePointerLockError)
  document.addEventListener('fullscreenchange', handleFullscreenChange)

  interactionListenersBound = true
}

function unregisterInteractionListeners() {
  if (!interactionListenersBound) return

  window.removeEventListener('keydown', handleKeyDown)
  window.removeEventListener('keyup', handleKeyUp)
  window.removeEventListener('blur', handleBlur)
  window.removeEventListener('mouseup', handleWindowMouseUp)
  window.removeEventListener('hidCursorVisibilityChanged', handleCursorVisibilityChange as EventListener)
  window.removeEventListener('hidMouseSendIntervalChanged', handleMouseSendIntervalChange as EventListener)
  window.removeEventListener('storage', handleMouseSendIntervalStorage)

  document.removeEventListener('pointerlockchange', handlePointerLockChange)
  document.removeEventListener('pointerlockerror', handlePointerLockError)
  document.removeEventListener('fullscreenchange', handleFullscreenChange)

  interactionListenersBound = false
}

async function activateConsoleView() {
  isConsoleActive.value = true
  registerInteractionListeners()

  void systemStore.fetchAllStates()
  void configStore.refreshHid().then(() => syncMouseModeFromConfig()).catch(() => {})

  if (!hidWs.connected.value) {
    hidWs.connect().catch(() => {})
  }

  // 首次进入控制台由 onMounted 先完成 /stream/start 和 WebSocket 订阅，
  // 再通过 restoreInitialMode 发起连接。若在 onActivated 里提前连接，
  // 会与 onMounted 的 restoreInitialMode 竞争，第二次 connectWebRTCOnly
  // 虽然复用同一 WebRTC 会话，但会重新设置 videoLoading 并重绑 video，
  // 表现为画面出来后“又重连了一次”。
  if (!initialModeRestoreDone && !initialModeRestoreInProgress) {
    return
  }

  if (videoMode.value !== 'mjpeg' && webrtc.videoTrack.value) {
    await nextTick()
    await rebindWebRTCVideo()
    return
  }

  if (
    videoMode.value !== 'mjpeg'
    && !webrtc.isConnected.value
    && !webrtc.isConnecting.value
    && !videoSession.localSwitching.value
    && !videoSession.backendSwitching.value
    && !initialModeRestoreInProgress
  ) {
    await connectWebRTCOnly(videoMode.value)
  }
}

function deactivateConsoleView() {
  isConsoleActive.value = false
  void microphone.stop()
  handleBlur()
  exitPointerLock()
  unregisterInteractionListeners()
}


function handleToggleVirtualKeyboard() {
  virtualKeyboardVisible.value = !virtualKeyboardVisible.value
}

function handleVirtualKeyDown(key: CanonicalKey) {
  if (!pressedKeys.value.includes(key)) {
    pressedKeys.value = [...pressedKeys.value, key]
  }
}

function handleVirtualKeyUp(key: CanonicalKey) {
  pressedKeys.value = pressedKeys.value.filter(k => k !== key)
}

function handleToggleMouseMode() {
  resetTouchInput()

  if (mouseMode.value === 'relative' && isPointerLocked.value) {
    exitPointerLock()
  }

  mouseMode.value = configStore.hid?.backend === 'bluetooth' ? 'relative' : (mouseMode.value === 'absolute' ? 'relative' : 'absolute')
  pendingMouseMove = null
  accumulatedDelta = { x: 0, y: 0 }
  lastMousePosition.value = { x: 0, y: 0 }
  mousePosition.value = { x: 0, y: 0 }
}

async function refreshUacAvailability() {
  try {
    if (!systemStore.platform) await systemStore.fetchSystemInfo()
    if (!systemStore.platform?.otg.available) {
      uacEnabled.value = false
      return
    }
    const uacConfig = await uacApi.get()
    uacEnabled.value = uacConfig.enabled
  } catch {
    uacEnabled.value = false
  }
}

watch(microphoneTransferEnabled, enabled => {
  if (!enabled) void microphone.stop()
})

onMounted(async () => {
  await refreshUacAvailability()

  // 先等 /stream/start 完成再订阅 WebSocket：订阅后服务端会立刻回放
  // system.device_info，触发 restoreInitialMode() 并发创建 WebRTC 会话；
  // 与 stream_start 的配置同步竞争时，新会话可能刚建立就被关闭重建，
  // 表现为刷新页面后视频出来 1~2 秒又自动重连。
  await systemStore.startStream().catch(() => {})

  consoleEvents.subscribe()

  watch([wsConnected, wsNetworkError], ([connected, netError], [_prevConnected, prevNetError]) => {
    systemStore.updateWsConnection(connected, netError)

    if (prevNetError === true && netError === false && connected === true) {
      refreshVideo()
    }
  }, { immediate: true })

  watch([() => hidWs.connected.value, () => hidWs.networkError.value], ([connected, netError]) => {
    systemStore.updateHidWsConnection(connected, netError)
  }, { immediate: true })
  void refreshServerFps()
  if (serverFpsTimer) clearInterval(serverFpsTimer)
  serverFpsTimer = setInterval(() => { void refreshServerFps() }, 1000)
  if (cleanFrameSnapshotTimer) clearInterval(cleanFrameSnapshotTimer)
  cleanFrameSnapshotTimer = window.setInterval(refreshCleanFrameSnapshot, CLEAN_FRAME_SNAPSHOT_INTERVAL_MS)
  const initialStreamStatus = await streamApi.status().catch(() => null)
  if (initialStreamStatus) {
    handleStreamStateChanged(initialStreamStatus)
  }
  await systemStore.fetchSystemInfo().catch(() => {})
  await systemStore.fetchAllStates()
  await configStore.refreshHid().then(() => {
    syncMouseModeFromConfig()
  }).catch(() => {})

  setMouseMoveSendInterval(loadMouseMoveSendIntervalFromStorage())

  watch(() => configStore.hid?.mouse_absolute, () => {
    syncMouseModeFromConfig()
  })

  try {
    const modeResp = await streamApi.getMode()
    const serverMode = normalizeServerMode(modeResp?.mode)
    if (serverMode && !initialModeRestoreDone && !initialModeRestoreInProgress) {
      await restoreInitialMode(serverMode)
    }
  } catch (err) {
    console.warn('[Console] Failed to fetch stream mode on enter, fallback to WS events:', err)
  }
})

onActivated(() => {
  void refreshUacAvailability()
  void activateConsoleView()
})

onDeactivated(() => {
  deactivateConsoleView()
})

onUnmounted(() => {
  deactivateConsoleView()

  if (serverFpsTimer) {
    clearInterval(serverFpsTimer)
    serverFpsTimer = undefined
  }
  if (cleanFrameSnapshotTimer) {
    clearInterval(cleanFrameSnapshotTimer)
    cleanFrameSnapshotTimer = null
  }

  initialDeviceInfoReceived = false
  initialModeRestoreDone = false
  initialModeRestoreInProgress = false

  if (mouseFlushTimer !== null) {
    clearTimeout(mouseFlushTimer)
    mouseFlushTimer = null
  }

  if (retryTimeoutId !== null) {
    clearTimeout(retryTimeoutId)
    retryTimeoutId = null
  }
  if (gracePeriodTimeoutId !== null) {
    clearTimeout(gracePeriodTimeoutId)
    gracePeriodTimeoutId = null
  }
  clearSourceSwitchFallbackTimer()
  if (frameOverlayFadeTimer !== null) {
    clearTimeout(frameOverlayFadeTimer)
    frameOverlayFadeTimer = null
  }
  cancelWebRTCRecovery()
  videoSession.clearWaiters()

  retryCount = 0

  consoleEvents.unsubscribe()
  consecutiveErrors = 0

  if (webrtc.isConnected.value || webrtc.sessionId.value) {
    void webrtc.disconnect()
  }

  exitPointerLock()
})
</script>

<template>
  <div class="console-page relative h-screen h-dvh flex flex-col bg-background">
    <header class="console-header shrink-0 border-b bg-background" :class="consoleLayout === 'floating' && 'console-header--floating'">
      <div class="px-2 sm:px-4">
        <div class="console-header__row h-10 sm:h-14 flex items-center justify-between">
          <div class="flex min-w-0 flex-1 items-center gap-2 sm:gap-6">
            <div class="flex shrink-0 items-center gap-1.5 whitespace-nowrap sm:gap-2">
              <BrandMark size="md" class="hidden sm:block" />
              <BrandMark size="sm" class="sm:hidden" />
              <span class="font-bold text-sm sm:text-lg">One-KVM</span>
            </div>
            <ConsoleStatusSummary
              v-if="consoleLayout !== 'current'"
              :items="consoleStatusItems"
              :show-video-info="consoleLayout === 'sidebar'"
            />
            <div v-else class="flex md:hidden items-center gap-1">
              <StatusCard
                :title="t('statusCard.video')"
                type="video"
                :status="videoStatus"
                :quick-info="videoQuickInfo"
                :error-message="videoErrorMessage"
                :details="videoDetails"
                compact
              />

              <StatusCard
                :title="t('statusCard.hid')"
                type="hid"
                :status="hidStatus"
                :quick-info="hidQuickInfo"
                :details="hidDetails"
                :hover-align="hidHoverAlign"
                compact
              />
            </div>
          </div>
          <div class="console-header__account flex shrink-0 items-center gap-1 sm:gap-2">
            <ConsoleHeaderActions
              v-if="consoleLayout === 'floating'"
              :show-stats="showConnectionStats"
              :show-terminal="showTerminal"
              :terminal-running="!!ttydStatus?.running"
              :stats-open="statsSheetOpen"
              :terminal-open="showTerminalDialog"

              @open-stats="openStatsSheet"
              @open-terminal="openTerminal"

            />
            <div v-if="consoleLayout === 'current'" class="hidden md:flex items-center gap-2">
              <StatusCard
                :title="t('statusCard.video')"
                type="video"
                :status="videoStatus"
                :quick-info="videoQuickInfo"
                :error-message="videoErrorMessage"
                :details="videoDetails"
              />
              <StatusCard
                :title="t('statusCard.audio')"
                type="audio"
                :status="audioStatus"
                :quick-info="audioQuickInfo"
                :error-message="audioErrorMessage"
                :details="audioDetails"
              />
              <StatusCard
                :title="t('statusCard.hid')"
                type="hid"
                :status="hidStatus"
                :quick-info="hidQuickInfo"
                :error-message="hidErrorMessage"
                :details="hidDetails"
                :hover-align="hidHoverAlign"
              />
              <StatusCard
                v-if="showMsdStatusCard"
                :title="t('statusCard.msd')"
                type="msd"
                :status="msdStatus"
                :quick-info="msdQuickInfo"
                :error-message="msdErrorMessage"
                :details="msdDetails"
                hover-align="end"
              />
            </div>
            <div class="mx-1 hidden h-6 w-px bg-border md:block" />
            <Button variant="ghost" size="icon-sm" class="hidden md:flex" :aria-label="t('common.toggleTheme')" @click="toggleTheme">
              <Sun v-if="isDark" class="size-4" />
              <Moon v-else class="size-4" />
            </Button>
            <LanguageToggleButton class="size-8 hidden md:flex" />
            <Button
              variant="ghost"
              size="icon-sm"
              class="console-settings-button"
              :aria-label="t('actionbar.settings')"
              :title="t('actionbar.settings')"
              @click="router.push('/settings')"
            >
              <Settings class="size-4" />
            </Button>
            <DropdownMenu>
              <DropdownMenuTrigger as-child>
                <Button variant="outline" size="sm" class="gap-1 sm:gap-1.5 px-2 sm:px-3">
                  <span class="text-xs max-w-[60px] sm:max-w-[100px] truncate">{{ authStore.user || 'admin' }}</span>
                  <ChevronDown class="size-3 sm:size-3.5" />
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end">
                <DropdownMenuItem class="md:hidden" @click="toggleTheme">
                  <Sun v-if="isDark" class="size-4 mr-2" />
                  <Moon v-else class="size-4 mr-2" />
                  {{ isDark ? t('settings.lightMode') : t('settings.darkMode') }}
                </DropdownMenuItem>
                <DropdownMenuItem as-child class="md:hidden p-0">
                  <LanguageToggleButton
                    label-mode="next"
                    size="sm"
                    variant="ghost"
                    class="w-full justify-start rounded-sm px-2 py-1.5 font-normal shadow-none"
                  />
                </DropdownMenuItem>
                <DropdownMenuSeparator class="md:hidden" />
                <DropdownMenuItem @click="changePasswordDialogOpen = true">
                  <KeyRound class="size-4 mr-2" />
                  {{ t('auth.changePassword') }}
                </DropdownMenuItem>
                <DropdownMenuSeparator />
                <DropdownMenuItem @click="logout">
                  <LogOut class="size-4 mr-2" />
                  {{ t('auth.logout') }}
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          </div>
        </div>
      </div>
    </header>
    <div
      class="console-actionbar-host"
      :class="`console-actionbar-host--${consoleLayout}`"
    >
      <ActionBar
        :layout="consoleLayout"
        :mouse-mode="mouseMode"
        :video-mode="videoMode"
        :transport="directTransport"
        :video-rotation="videoRotation"
        :ttyd-running="ttydStatus?.running"
        :show-power="showPower"
        :atx-enabled="systemStore.atx?.available === true"
        :show-terminal="showTerminal"

        :show-paste-text="showPasteText"
        :show-mic="microphoneTransferEnabled"
        :scale-mode="videoScaleMode"
        :source-size-available="sourceSizeAvailable"
        :keyboard-visible="virtualKeyboardVisible"
        :fullscreen="isFullscreen"
        :stats-open="statsSheetOpen"
        :terminal-open="showTerminalDialog"
        :shortcuts-open="shortcutsPanelOpen"
        :shortcuts-ready="isConsoleActive && hidStatus === 'connected' && hidWs.connected.value && !hidWs.networkError.value && !hidWs.hidUnavailable.value"
        :shortcut-input-busy="pressedKeys.length > 0 || activeModifierMask !== 0 || keyboardLockPending"
        :shortcut-busy="shortcutBusy"
        @execute-shortcut="executeShortcut"
        @cancel-shortcut="cancelShortcut"
        @toggle-fullscreen="toggleFullscreen"
        @update:scale-mode="setVideoScaleMode"
        @toggle-stats="openStatsSheet"
        @toggle-shortcuts="toggleShortcutsPanel"
        @toggle-virtual-keyboard="handleToggleVirtualKeyboard"
        @toggle-mouse-mode="handleToggleMouseMode"
        @update:video-mode="handleVideoModeChange"
        @update:transport="handleTransportChange"
        @update:video-rotation="setVideoRotation"
        @power-short="handlePowerShort"
        @power-long="handlePowerLong"
        @reset="handleReset"
        @wol="handleWol"
        @open-terminal="openTerminal"

      />
    </div>
    <div
      class="flex-1 overflow-hidden relative transition-[padding] duration-300"
      :class="consoleLayout === 'sidebar' && 'pl-14 sm:pl-16'"
    >
      <div class="absolute inset-0 dot-grid-bg" />
      <div ref="consoleRowRef" class="relative flex h-full w-full min-w-0 items-stretch gap-3">
        <div
          class="flex min-w-0 flex-1 items-center justify-center transition-all duration-300"
        >
        <div
          ref="videoWorkspaceRef"
          class="video-workspace relative h-full w-full min-h-[120px] fullscreen:bg-black"
          :class="videoScaleMode === 'actual' ? 'overflow-auto' : 'overflow-hidden'"
        >
          <div
            class="relative grid items-center justify-items-center"
            :class="videoStageClass"
          >
            <div
              ref="videoContainerRef"
              class="relative flex shrink-0 cursor-none items-center justify-center overflow-hidden bg-transparent touch-none"
              :style="videoContainerStyle"
              tabindex="0"
              @mouseleave="handleMouseLeaveVideo"
              @pointerdown="handleTouchPointerDown"
              @pointermove="handleTouchPointerMove"
              @pointerup="handleTouchPointerUp"
              @pointercancel="handleTouchPointerCancel"
              @mousemove="handleMouseMove"
              @mousedown="handleMouseDown"
              @mouseup="handleMouseUp"
              @wheel.prevent="handleWheel"
              @contextmenu="handleContextMenu"
            >
              <div class="relative shrink-0" :style="videoContentStyle">
                <img
                  v-show="videoMode === 'mjpeg' && mjpegFrameReceived"
                  ref="videoRef"
                  :src="mjpegUrl || undefined"
                  class="size-full object-contain pointer-events-none select-none transition-opacity ease-out"
                  :class="videoFrameReady ? 'opacity-100 duration-700' : 'opacity-0 duration-150'"
                  :alt="t('console.videoAlt')"
                  draggable="false"
                  @load="handleVideoLoad"
                  @error="handleVideoError"
                />
                <canvas
                  v-show="videoMode !== 'mjpeg' && useDirectH264"
                  ref="h264CanvasRef"
                  class="size-full object-contain pointer-events-none select-none transition-opacity ease-out"
                  :class="videoFrameReady ? 'opacity-100 duration-700' : 'opacity-0 duration-150'"
                ></canvas>
                <video
                  v-show="videoMode !== 'mjpeg' && !useDirectH264"
                  ref="webrtcVideoRef"
                  class="size-full object-contain pointer-events-none transition-opacity ease-out"
                  :class="videoFrameReady ? 'opacity-100 duration-700' : 'opacity-0 duration-150'"
                  autoplay
                  playsinline
                  @loadedmetadata="handleWebRTCVideoResize"
                  @loadeddata="handleWebRTCVideoResize"
                  @resize="handleWebRTCVideoResize"
                />
                <img
                  v-if="frameOverlayUrl"
                  :src="frameOverlayUrl"
                  class="absolute inset-0 size-full object-contain pointer-events-none transition-opacity duration-500 ease-out"
                  :class="frameOverlayFading ? 'opacity-0' : 'opacity-100'"
                  alt=""
                />
              </div>
          <div
            v-if="cursorVisible && localCrosshairPos"
            class="pointer-events-none absolute z-[15] -translate-x-1/2 -translate-y-1/2"
            :style="{
              left: `${localCrosshairPos.x}px`,
              top: `${localCrosshairPos.y}px`,
            }"
            aria-hidden="true"
          >
            <svg
              width="23"
              height="23"
              viewBox="-11.5 -11.5 23 23"
              class="overflow-visible"
            >
              <g stroke-linecap="square">
                <line
                  x1="0"
                  y1="-10"
                  x2="0"
                  y2="10"
                  stroke="rgba(0,0,0,0.88)"
                  stroke-width="3"
                />
                <line
                  x1="-10"
                  y1="0"
                  x2="10"
                  y2="0"
                  stroke="rgba(0,0,0,0.88)"
                  stroke-width="3"
                />
                <line
                  x1="0"
                  y1="-10"
                  x2="0"
                  y2="10"
                  stroke="rgba(255,255,255,0.95)"
                  stroke-width="1"
                />
                <line
                  x1="-10"
                  y1="0"
                  x2="10"
                  y2="0"
                  stroke="rgba(255,255,255,0.95)"
                  stroke-width="1"
                />
              </g>
            </svg>
          </div>
          <Transition name="kvm-fade">
            <div
              v-if="videoLoading && !showSignalOverlay && !videoError"
              class="kvm-connect absolute inset-0 flex flex-col items-center justify-center gap-y-1 px-4 text-center transition-opacity duration-300"
            >
              <div class="mb-1 flex size-12 items-center justify-center">
                <Spinner class="size-8 text-blue-800 dark:text-blue-200" />
              </div>
              <p class="text-sm text-slate-600 dark:text-slate-300">
                {{ webrtcLoadingMessage }}
                <span
                  v-if="connectProgress"
                  class="ml-1 tabular-nums text-slate-400 dark:text-slate-500"
                  :aria-label="t('console.stepProgress', { current: connectProgress.current, total: connectProgress.total })"
                >{{ connectProgress.current }}/{{ connectProgress.total }}</span>
              </p>
            </div>
          </Transition>
          <Transition name="kvm-fade">
            <div
              v-if="sourceSwitchOverlay && !videoError"
              class="kvm-switching absolute inset-0 z-[2] flex flex-col items-center justify-center gap-2 bg-slate-950/35 px-4 text-center backdrop-blur-[1px] pointer-events-none"
            >
              <Spinner class="size-8 text-white" />
              <p class="font-semibold text-sm sm:text-lg text-white">
                {{ t('console.switchingResolution') }}
              </p>
              <p class="text-xs sm:text-sm text-white/75">
                {{ t('console.switchingResolutionHint') }}
              </p>
            </div>
          </Transition>
          <Transition name="kvm-fade">
            <div
              v-if="showSignalOverlay && !videoError"
              class="kvm-signal absolute inset-0 flex flex-col items-center justify-center gap-3 px-4 text-center transition-opacity duration-300 pointer-events-none"
            >
              <MonitorOff
                class="size-10 sm:size-16"
                :class="{
                  'text-slate-400 dark:text-slate-500': signalOverlayInfo.tone === 'info',
                  'text-red-400 dark:text-red-300': signalOverlayInfo.tone === 'error',
                }"
              />
              <div class="text-center max-w-md">
                <p
                  class="font-semibold text-sm sm:text-lg text-slate-700 dark:text-slate-200"
                >{{ signalOverlayInfo.title }}</p>
                <p
                  class="text-xs sm:text-sm mt-1 sm:mt-2"
                  :class="{
                    'text-slate-500 dark:text-slate-400': signalOverlayInfo.tone === 'info',
                    'text-red-500/90 dark:text-red-300/90': signalOverlayInfo.tone === 'error',
                  }"
                >{{ signalOverlayInfo.detail }}</p>
                <p
                  v-if="signalOverlayInfo.hint"
                  class="text-[11px] sm:text-xs mt-2 text-slate-400 dark:text-slate-500"
                >{{ signalOverlayInfo.hint }}</p>
              </div>
            </div>
          </Transition>
          <Transition name="kvm-fade">
            <div
              v-if="videoError && !videoLoading"
              class="kvm-error absolute inset-0 flex flex-col items-center justify-center gap-3 px-4 text-center transition-opacity duration-300"
            >
              <MonitorOff class="size-10 sm:size-16 text-slate-400 dark:text-slate-500" />
              <div class="max-w-md px-2">
                <p class="font-medium text-sm sm:text-lg mb-1 sm:mb-2 text-slate-700 dark:text-slate-200">{{ t('console.connectionFailed') }}</p>
                <p class="text-xs sm:text-sm text-slate-500 dark:text-slate-400 mb-2 sm:mb-3">{{ t('console.connectionFailedDesc') }}</p>
                <div v-if="videoErrorMessage" class="rounded-lg border border-slate-900/10 bg-slate-900/5 p-3 text-left dark:border-white/10 dark:bg-white/10">
                  <p class="text-xs text-slate-500 dark:text-slate-400 mb-1">{{ t('console.errorDetails') }}:</p>
                  <p class="text-sm text-slate-600 dark:text-slate-300 font-mono break-all">{{ videoErrorMessage }}</p>
                </div>
              </div>
              <div class="flex gap-2">
                <Button variant="secondary" size="sm" @click="reloadPage">
                  <RefreshCw class="size-4 mr-2" />
                  {{ t('console.reconnect') }}
                </Button>
              </div>
            </div>
          </Transition>
            </div>
          </div>
        </div>
        </div>

        <Transition name="right-dock" :duration="260">
          <div
            v-if="rightDockPanel"
            class="console-right-dock-host"
            :style="{ width: rightDockWidth }"
          >
            <div
              class="console-right-dock__resize"
              title="拖拽调整宽度，双击恢复自动"
              @pointerdown.prevent="startDockResize"
              @dblclick="resetDockWidth"
            ></div>
            <aside
              class="console-right-dock"
              :style="{ width: rightDockWidth, minWidth: rightDockWidth }"
            >
              <Button
                class="console-right-dock__close md:hidden"
                variant="secondary"
                size="icon-sm"
                :aria-label="t('common.close')"
                @click="closeRightDock"
              >
                <X class="size-4" />
              </Button>
              <StatsSheet
                v-if="rightDockPanel === 'stats' && showConnectionStats"
                :open="true"
                :webrtc-stats="webrtc.stats.value"
                @update:open="closeRightDock"
              />
              <KeyboardShortcutsPanel
                v-else-if="rightDockPanel === 'shortcuts'"
                :ready="isConsoleActive && hidStatus === 'connected' && hidWs.connected.value && !hidWs.networkError.value && !hidWs.hidUnavailable.value"
                :input-busy="pressedKeys.length > 0 || activeModifierMask !== 0 || keyboardLockPending"
                :busy="shortcutBusy"
                @close="closeRightDock"
                @execute="executeShortcut"
                @cancel="cancelShortcut"
              />
            </aside>
          </div>
        </Transition>

      </div>
    </div>
    <Teleport :to="virtualKeyboardAttached ? '#keyboard-anchor' : 'body'" :disabled="virtualKeyboardAttached">
      <VirtualKeyboard
        v-if="virtualKeyboardVisible"
        v-model:visible="virtualKeyboardVisible"
        v-model:attached="virtualKeyboardAttached"
        :caps-lock="keyboardLed.capsLock"
        :pressed-keys="pressedKeys"
        :consumer-enabled="virtualKeyboardConsumerEnabled"
        :disabled="shortcutBusy"
        @key-down="handleVirtualKeyDown"
        @key-up="handleVirtualKeyUp"
      />
    </Teleport>
    <div id="keyboard-anchor"></div>
    <InfoBar
      class="console-info-bar"
      v-if="consoleLayout !== 'floating' || pressedKeys.length > 0 || isPointerLocked"
      :compact="consoleLayout !== 'current'"
      :captured="isPointerLocked"
      :minimal="consoleLayout === 'floating'"
      :class="consoleLayout === 'floating'
        ? 'pointer-events-none absolute bottom-2 left-1/2 z-30 max-w-[calc(100%-1rem)] -translate-x-1/2 rounded-lg border shadow-sm !w-auto'
        : 'shrink-0'"
      :pressed-keys="pressedKeys"
      :caps-lock="keyboardLed.capsLock"
      :num-lock="keyboardLed.numLock"
      :scroll-lock="keyboardLed.scrollLock"
      :keyboard-led-enabled="keyboardLedEnabled"
      :keyboard-lock-disabled="hidStatus !== 'connected' || keyboardLockPending || shortcutBusy"
      :mouse-position="mousePosition"
      :debug-mode="false"
      @toggle-lock="toggleKeyboardLock"
    />
    <TerminalDialog v-if="showTerminal" v-model:open="showTerminalDialog" />
    <Dialog v-model:open="changePasswordDialogOpen">
      <DialogContent class="w-[95vw] max-w-md">
        <DialogHeader>
          <DialogTitle>{{ t('auth.changePassword') }}</DialogTitle>
        </DialogHeader>
        <div class="space-y-3 sm:space-y-4 py-2 sm:py-4">
          <div class="space-y-2">
            <Label for="currentPassword">{{ t('auth.currentPassword') }}</Label>
            <Input
              id="currentPassword"
              v-model="currentPassword"
              type="password"
              autocomplete="current-password"
              :placeholder="t('auth.currentPasswordPlaceholder')"
            />
          </div>
          <div class="space-y-2">
            <Label for="newPassword">{{ t('auth.newPassword') }}</Label>
            <Input
              id="newPassword"
              v-model="newPassword"
              type="password"
              autocomplete="new-password"
              :placeholder="t('auth.newPasswordPlaceholder')"
            />
          </div>
          <div class="space-y-2">
            <Label for="confirmPassword">{{ t('auth.confirmPassword') }}</Label>
            <Input
              id="confirmPassword"
              v-model="confirmPassword"
              type="password"
              autocomplete="new-password"
              :placeholder="t('auth.confirmPasswordPlaceholder')"
            />
          </div>
        </div>
        <DialogFooter>
          <Button variant="outline" @click="changePasswordDialogOpen = false">
            {{ t('common.cancel') }}
          </Button>
          <Button @click="handleChangePassword" :disabled="changingPassword">
            <Loader2 v-if="changingPassword" class="size-4 mr-2 animate-spin" />
            {{ t('common.confirm') }}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>

  </div>
</template>

<style scoped>
/* Keep the action bar in one DOM location while changing only its placement.
   Moving a live Teleport target during a layout switch can leave stale portal
   nodes behind when the target is conditionally rendered. */
.console-actionbar-host {
  position: relative;
  z-index: 40;
}

.console-actionbar-host--floating {
  position: absolute;
  inset: 0 0 auto;
  height: 60px;
  display: flex;
  align-items: center;
  justify-content: center;
  pointer-events: none;
}

.console-actionbar-host--floating :deep(.console-action-bar) {
  pointer-events: auto;
}

.console-actionbar-host--sidebar :deep(.console-action-bar--sidebar) {
  position: relative;
  inset: auto;
  width: 100%;
  height: 100%;
}

.console-actionbar-host--sidebar {
  position: absolute;
  inset: 3.5rem auto 1.75rem 0;
  width: 4rem;
}

@media (max-width: 639px) {
  .console-actionbar-host--sidebar {
    inset: 2.5rem auto 1.75rem 0;
    width: 3.5rem;
  }
}

/* Expanded controls may overlap header actions, but stay outside the video stage. */
.console-header--floating .console-header__row {
  position: relative;
  height: 60px;
}
.console-header__toolbar {
  position: absolute;
  z-index: 40;
  top: 50%;
  left: 50%;
  width: 100%;
  max-width: 64rem;
  transform: translate(-50%, -50%);
  display: flex;
  justify-content: center;
  pointer-events: none;
}
.console-header__toolbar :deep(.console-action-bar) {
  pointer-events: auto;
}

.fade-enter-active,
.fade-leave-active {
  transition: opacity 0.3s ease;
}

.fade-enter-from,
.fade-leave-to {
  opacity: 0;
}

.video-workspace:fullscreen {
  width: 100vw;
  height: 100vh;
}

/* 右侧栏打开时，画布左边和工具栏图标起点对齐 */
.console-video-gutter {
  padding-left: 1rem;
}
@media (min-width: 640px) {
  .console-video-gutter {
    padding-left: 1.5rem;
  }
}

/* 右侧停靠栏：参与布局，把视频区域整体往左推 */
.console-right-dock-host {
  position: relative;
  flex: 0 0 auto;
  align-self: stretch;
  min-width: 0;
  overflow: hidden;
}
.console-right-dock {
  position: absolute;
  top: 0;
  bottom: 0;
  left: 0;
  display: flex;
  flex-direction: column;
  min-height: 0;
  border-left: 1px solid var(--border);
  background: var(--background);
}
.console-right-dock__resize {
  position: absolute;
  top: 0;
  bottom: 0;
  left: 0;
  z-index: 20;
  width: 6px;
  cursor: col-resize;
}
.console-right-dock__resize:hover {
  background: color-mix(in srgb, var(--primary) 35%, transparent);
}
.console-right-dock__close {
  position: absolute;
  top: 0.5rem;
  right: 0.5rem;
  z-index: 10;
  box-shadow: 0 1px 4px rgba(15, 23, 42, 0.25);
}
/* 宽度一次性到位，避免视频每帧重新等比缩放；
   只给面板内容做滑入/滑出。 */
.console-right-dock-host.right-dock-leave-active {
  position: absolute;
  top: 0;
  right: 0;
  bottom: 0;
  z-index: 30;
}
.right-dock-enter-active .console-right-dock,
.right-dock-leave-active .console-right-dock {
  transition: transform 240ms cubic-bezier(0.4, 0, 0.2, 1), opacity 180ms ease;
}
.right-dock-enter-from .console-right-dock,
.right-dock-leave-to .console-right-dock {
  transform: translateX(100%);
  opacity: 0;
}
@media (max-width: 767.98px) {
  .console-right-dock__resize {
    display: none;
  }
  .console-right-dock-host {
    position: absolute;
    inset: 0 0 0 auto;
    z-index: 45;
    width: 92vw !important;
    box-shadow: -12px 0 32px rgba(15, 23, 42, 0.28);
  }
  .console-right-dock {
    width: 92vw !important;
    min-width: 92vw !important;
  }
}
</style>
