export function formatFpsValue(fps: number): string {
  if (!Number.isFinite(fps)) return '0'
  return String(Math.round(fps))
}

export function formatFpsLabel(fps: number): string {
  return `${formatFpsValue(fps)} FPS`
}

export function toConfigFps(fps: number): number {
  if (!Number.isFinite(fps)) return 30
  return Math.round(fps)
}
