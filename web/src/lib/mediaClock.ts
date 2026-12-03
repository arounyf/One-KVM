/**
 * 共享媒体时钟：把服务端 PTS 映射到浏览器 performance.now() 时间轴。
 *
 * 视频和音频使用同一个服务端时钟，因此两者只要用同一个 offset，
 * 再叠加同一个抖动缓冲，就能保持音画同步。
 */

const WINDOW_MS = 15000
const MIN_SAMPLES = 5

/** 基础抖动缓冲（毫秒）；弱网时自动升高。可用 localStorage.h264BaseDelay 覆盖 */
function readBaseDelayMs(): number {
  try {
    const raw = localStorage.getItem('h264BaseDelay')
    if (raw !== null) {
      const value = Number.parseInt(raw, 10)
      if (Number.isFinite(value)) return Math.max(0, Math.min(150, value))
    }
  } catch {
    /* ignore */
  }
  return 0
}
export const DIRECT_AV_DELAY_MS = readBaseDelayMs()
const MAX_DYNAMIC_DELAY_MS = 150
let dynamicDelayMs = DIRECT_AV_DELAY_MS

/** 当前播放缓冲（视频和音频必须用同一个值） */
export function playbackDelayMs(): number {
  return dynamicDelayMs
}

/** 帧实际晚到时立即上调缓冲（只升不降，降由 updateDelay 慢慢做）。 */
export function bumpPlaybackDelay(targetMs: number) {
  const target = Math.max(DIRECT_AV_DELAY_MS, Math.min(MAX_DYNAMIC_DELAY_MS, targetMs))
  if (target > dynamicDelayMs) dynamicDelayMs = target
}

function updateDelay(now: number) {
  const cutoff = now - 3000
  let min = Number.POSITIVE_INFINITY
  let count = 0
  for (const sample of samples) {
    if (sample.at < cutoff) continue
    count += 1
    if (sample.delta < min) min = sample.delta
  }
  if (count < 10 || !Number.isFinite(min)) return

  const lateness: number[] = []
  for (const sample of samples) {
    if (sample.at >= cutoff) lateness.push(sample.delta - min)
  }
  lateness.sort((a, b) => a - b)
  const p90 = lateness[Math.floor(lateness.length * 0.9)] ?? 0
  const target = p90 > 50
    ? Math.max(DIRECT_AV_DELAY_MS, Math.min(MAX_DYNAMIC_DELAY_MS, p90 + 30))
    : DIRECT_AV_DELAY_MS
  if (target > dynamicDelayMs) {
    dynamicDelayMs = target
  } else {
    dynamicDelayMs = Math.max(DIRECT_AV_DELAY_MS, dynamicDelayMs - 1)
  }
}

type Sample = { at: number; delta: number }
let samples: Sample[] = []

export function noteTimestamp(ptsMs: number, at: number = performance.now()) {
  if (!Number.isFinite(ptsMs) || ptsMs <= 0) return
  samples.push({ at, delta: at - ptsMs })
  const cutoff = at - WINDOW_MS
  while (samples.length > 0 && samples[0]!.at < cutoff) samples.shift()
  updateDelay(at)
}

/** 最近窗口内的最小到达偏差 ≈ 真实时钟偏移（抵消网络/编码抖动）。 */
export function estimateOffsetMs(): number | null {
  if (samples.length < MIN_SAMPLES) return null
  let min = Number.POSITIVE_INFINITY
  for (const sample of samples) {
    if (sample.delta < min) min = sample.delta
  }
  return Number.isFinite(min) ? min : null
}

export function resetMediaClock() {
  samples = []
  dynamicDelayMs = DIRECT_AV_DELAY_MS
}
