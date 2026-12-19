import { computed, nextTick, ref, watch } from 'vue'
import type { CSSProperties, Ref } from 'vue'
import { useElementSize } from '@vueuse/core'

export type VideoScaleMode = 'fit' | 'actual'
export type VideoRotation = 0 | 90 | 180 | 270

export interface VideoSize {
  width: number
  height: number
}

// 记住上一帧的分辨率：刷新页面时先用它铺好画面尺寸，
// 避免等首帧期间先出现一整块撑满工作区的黑框再突然缩回。
const SIZE_STORAGE_KEY = 'kvmLastSourceSize'
// 无信号时部分管线会回报 1x1 等占位尺寸，过滤掉避免把 16:9 框算成方形
const MIN_SOURCE_WIDTH = 160
const MIN_SOURCE_HEIGHT = 90

function isUsableSourceSize(width: number, height: number): boolean {
  return Number.isFinite(width)
    && Number.isFinite(height)
    && width >= MIN_SOURCE_WIDTH
    && height >= MIN_SOURCE_HEIGHT
}

function readStoredSize(): VideoSize | null {
  try {
    const raw = sessionStorage.getItem(SIZE_STORAGE_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw) as Partial<VideoSize> | null
    if (!parsed) return null
    const width = Math.round(parsed.width as number)
    const height = Math.round(parsed.height as number)
    return isUsableSourceSize(width, height) ? { width, height } : null
  } catch {
    return null
  }
}

function storeSize(size: VideoSize) {
  try {
    sessionStorage.setItem(SIZE_STORAGE_KEY, JSON.stringify(size))
  } catch {
    // sessionStorage 不可用时忽略，仅影响刷新后的首屏尺寸
  }
}

export function useVideoScaling(options: { rotation?: Readonly<Ref<VideoRotation>> } = {}) {
  const workspaceRef = ref<HTMLDivElement | null>(null)
  const scaleMode = ref<VideoScaleMode>('fit')
  const sourceSize = ref<VideoSize | null>(readStoredSize())
  const rotation = options.rotation ?? ref<VideoRotation>(0)
  const { width: workspaceWidth, height: workspaceHeight } = useElementSize(workspaceRef)

  const sourceSizeAvailable = computed(() => sourceSize.value !== null)
  const effectiveScaleMode = computed<VideoScaleMode>(() => (
    scaleMode.value === 'actual' && sourceSizeAvailable.value ? 'actual' : 'fit'
  ))

  const hasQuarterTurn = computed(() => rotation.value === 90 || rotation.value === 270)
  const rotatedSourceSize = computed<VideoSize | null>(() => {
    const source = sourceSize.value
    if (!source) return null

    return hasQuarterTurn.value
      ? { width: source.height, height: source.width }
      : source
  })

  // 无视频信号/尚未收到首帧时按 16:9 占位，避免聚焦框被工作区拉伸成非 16:9
  const fallbackSourceSize = computed<VideoSize>(() => (
    hasQuarterTurn.value
      ? { width: 1080, height: 1920 }
      : { width: 1920, height: 1080 }
  ))

  const fittedSize = computed<VideoSize | null>(() => {
    const source = rotatedSourceSize.value ?? fallbackSourceSize.value
    if (workspaceWidth.value <= 0 || workspaceHeight.value <= 0) return null

    const scale = Math.min(
      workspaceWidth.value / source.width,
      workspaceHeight.value / source.height,
    )
    return {
      width: Math.max(1, Math.floor(source.width * scale)),
      height: Math.max(1, Math.floor(source.height * scale)),
    }
  })

  const stageClass = computed(() => effectiveScaleMode.value === 'actual'
    ? 'h-max w-max min-h-full min-w-full'
    : 'h-full w-full'
  )

  const containerStyle = computed<CSSProperties>(() => {
    const size = effectiveScaleMode.value === 'actual' ? rotatedSourceSize.value : fittedSize.value
    if (size) {
      return {
        width: `${size.width}px`,
        height: `${size.height}px`,
      }
    }

    return {
      width: '100%',
      height: '100%',
      minHeight: '120px',
    }
  })

  // A quarter turn swaps the displayed dimensions. Keep the video itself at
  // its unrotated dimensions, then rotate it inside the correctly sized frame.
  const contentStyle = computed<CSSProperties>(() => {
    const size = effectiveScaleMode.value === 'actual' ? rotatedSourceSize.value : fittedSize.value
    const quarterTurn = hasQuarterTurn.value

    return {
      width: size ? `${quarterTurn ? size.height : size.width}px` : '100%',
      height: size ? `${quarterTurn ? size.width : size.height}px` : '100%',
      transform: `rotate(${rotation.value}deg)`,
    }
  })

  function updateSourceSize(width: number, height: number) {
    if (!isUsableSourceSize(width, height)) return

    const nextSize = { width: Math.round(width), height: Math.round(height) }
    if (sourceSize.value?.width === nextSize.width && sourceSize.value.height === nextSize.height) return
    sourceSize.value = nextSize
    storeSize(nextSize)
  }

  function clearSourceSize() {
    sourceSize.value = null
    try {
      sessionStorage.removeItem(SIZE_STORAGE_KEY)
    } catch {
      // ignore
    }
  }

  function setScaleMode(mode: VideoScaleMode) {
    if (mode === 'actual' && !sourceSizeAvailable.value) return
    scaleMode.value = mode
  }

  watch(
    [effectiveScaleMode, () => sourceSize.value?.width, () => sourceSize.value?.height],
    async ([mode]) => {
      if (mode !== 'actual') return
      await nextTick()
      workspaceRef.value?.scrollTo({ left: 0, top: 0 })
    },
  )

  return {
    workspaceRef,
    scaleMode,
    sourceSize,
    sourceSizeAvailable,
    stageClass,
    containerStyle,
    contentStyle,
    updateSourceSize,
    clearSourceSize,
    setScaleMode,
  }
}
