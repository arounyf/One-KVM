import { useLocalStorage } from '@vueuse/core'
import type { RemovableRef } from '@vueuse/core'

export type FeatureVisibilityKey =
  | 'power'
  | 'pasteText'
  | 'gamepad'
  | 'webTerminal'
  | 'airferry'
  | 'windowFit'
  | 'msd'
  | 'stats'
export type FeatureVisibility = Record<FeatureVisibilityKey, boolean>

const DEFAULT_FEATURE_VISIBILITY: FeatureVisibility = {
  power: true,
  pasteText: true,
  gamepad: false,
  webTerminal: true,
  airferry: false,
  windowFit: false,
  msd: true,
  stats: true,
}

const featureVisibility = useLocalStorage<FeatureVisibility>(
  'featureVisibility',
  DEFAULT_FEATURE_VISIBILITY,
  { mergeDefaults: true },
)

export function useFeatureVisibility(): RemovableRef<FeatureVisibility> {
  return featureVisibility
}
