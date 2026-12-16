#!/usr/bin/env python3
"""恢复控制台底部 InfoBar（上次误删），tmux 状态栏另在设备上关闭。"""
import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/root/Repositories/opensource/One-KVM")
p = ROOT / "web/src/views/ConsoleView.vue"
s = p.read_text(encoding="utf-8")

INFO_BAR = '''    <InfoBar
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
'''

TOGGLE = '''async function toggleKeyboardLock(key: CanonicalKey.CapsLock | CanonicalKey.NumLock | CanonicalKey.ScrollLock) {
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

'''

pairs = [
    (
        "import VirtualKeyboard from '@/components/VirtualKeyboard.vue'\n",
        "import VirtualKeyboard from '@/components/VirtualKeyboard.vue'\n"
        "import InfoBar from '@/components/InfoBar.vue'\n",
    ),
    (
        "const keyboardLed = computed(() => ({\n"
        "  capsLock: systemStore.hid?.ledState.capsLock ?? false,\n"
        "  numLock: systemStore.hid?.ledState.numLock ?? false,\n"
        "  scrollLock: systemStore.hid?.ledState.scrollLock ?? false,\n"
        "}))\n",
        "const keyboardLed = computed(() => ({\n"
        "  capsLock: systemStore.hid?.ledState.capsLock ?? false,\n"
        "  numLock: systemStore.hid?.ledState.numLock ?? false,\n"
        "  scrollLock: systemStore.hid?.ledState.scrollLock ?? false,\n"
        "}))\n"
        "const keyboardLedEnabled = computed(() => systemStore.hid?.keyboardLedsEnabled ?? false)\n",
    ),
    (
        "function sendMouseEvent(data: {",
        TOGGLE + "function sendMouseEvent(data: {",
    ),
    (
        '    <TerminalDialog v-if="showTerminal" v-model:open="showTerminalDialog" />\n',
        INFO_BAR + '    <TerminalDialog v-if="showTerminal" v-model:open="showTerminalDialog" />\n',
    ),
]

for old, new in pairs:
    count = s.count(old)
    if count != 1:
        sys.exit(f"[FAIL] matched {count} for {old[:70]!r}")
    s = s.replace(old, new, 1)

p.write_text(s, encoding="utf-8", newline="\n")
print("InfoBar 已恢复")
