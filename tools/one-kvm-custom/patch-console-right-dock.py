#!/usr/bin/env python3
"""把「快捷键 / 连接统计 / 网页终端」改成从右侧推出来的停靠面板。

- 三个面板互斥，同时只开一个
- 面板占据右侧一列，视频区域整体左移，画布左对齐
- 网页终端不再用超大 Dialog，而是全高的右栏
- 移动端（<768px）自动变成覆盖式抽屉，不挤压视频
"""
import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/root/Repositories/opensource/One-KVM")
WEB = ROOT / "web" / "src"


def patch(rel, pairs):
    p = ROOT / rel
    s = p.read_text(encoding="utf-8")
    for old, new in pairs:
        count = s.count(old)
        if count != 1:
            sys.exit(f"[FAIL] {rel}: matched {count} -> {old[:100]!r}")
        s = s.replace(old, new, 1)
    p.write_text(s, encoding="utf-8", newline="\n")
    print(f"[OK] {rel}")


def write(rel, content):
    p = ROOT / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8", newline="\n")
    print(f"[OK] {rel}")


SHORTCUTS_PANEL = r'''<script setup lang="ts">
import { computed, onBeforeUnmount } from 'vue'
import { useI18n } from 'vue-i18n'
import { CircleHelp, X } from 'lucide-vue-next'
import { Button } from '@/components/ui/button'
import { ScrollArea } from '@/components/ui/scroll-area'
import {
  keyboardShortcuts, sysrqDiagnostics, sysrqRecovery,
  type KeyboardShortcut,
} from '@/lib/keyboardShortcuts'

const props = defineProps<{
  ready: boolean
  inputBusy?: boolean
  busy?: boolean
}>()
const emit = defineEmits<{
  (e: 'execute', shortcut: KeyboardShortcut): void
  (e: 'cancel'): void
  (e: 'close'): void
}>()
const { t } = useI18n()
const disabled = computed(() => !props.ready || props.inputBusy || props.busy)
const groups = [keyboardShortcuts, sysrqDiagnostics, sysrqRecovery]

function label(shortcut: KeyboardShortcut) {
  return shortcut.id.startsWith('sysrq-') ? `Alt+SysRq+${shortcut.label}` : shortcut.label
}
function description(shortcut: KeyboardShortcut) {
  return `${t(`shortcuts.actions.${shortcut.description}`)} · ${label(shortcut)}`
}
function select(shortcut: KeyboardShortcut) {
  if (disabled.value) return
  emit('execute', shortcut)
}
onBeforeUnmount(() => {
  if (props.busy) emit('cancel')
})
</script>

<template>
  <div class="flex h-full min-h-0 w-full flex-col bg-background">
    <div class="flex h-11 shrink-0 items-center justify-between border-b px-4">
      <h3 class="text-sm font-semibold">{{ t('actionbar.shortcuts') }}</h3>
      <Button
        variant="ghost"
        size="icon-sm"
        :aria-label="t('common.close')"
        :title="t('common.close')"
        @click="emit('close')"
      >
        <X class="size-4" />
      </Button>
    </div>
    <ScrollArea class="min-h-0 flex-1">
      <div class="p-4">
        <template v-for="(group, index) in groups" :key="index">
          <div
            v-if="index === 1"
            class="mt-3 flex items-center justify-between border-t pt-3 text-[13px] text-muted-foreground"
          >
            <span>Alt + SysRq +</span>
            <a
              href="https://docs.kernel.org/admin-guide/sysrq.html" target="_blank" rel="noopener noreferrer"
              :title="t('shortcuts.sysrqHelp')" :aria-label="t('shortcuts.sysrqHelp')"
            ><CircleHelp class="size-3.5" /></a>
          </div>
          <div class="grid gap-1.5" :class="index === 0 ? 'grid-cols-2' : 'mt-2 grid-cols-3'">
            <button
              v-for="shortcut in group" :key="shortcut.id" type="button"
              class="shortcut-key" :class="{ 'shortcut-key--danger': shortcut.destructive }"
              :data-shortcut="shortcut.id" :disabled="disabled"
              :title="!ready ? t('shortcuts.unavailable') : inputBusy ? t('shortcuts.releaseKeys') : description(shortcut)"
              :aria-label="description(shortcut)" @click="select(shortcut)"
            >{{ shortcut.label }}</button>
          </div>
        </template>
      </div>
    </ScrollArea>
  </div>
</template>

<style scoped>
.shortcut-key {
  height: 38px;
  min-width: 0;
  border: 1px solid var(--border);
  border-radius: 6px;
  background: color-mix(in srgb, var(--muted) 45%, var(--background));
  font-size: 13px;
  white-space: nowrap;
  transition: background-color 120ms;
}
.shortcut-key:hover:not(:disabled) { background: var(--muted); }
.shortcut-key:active:not(:disabled) { background: var(--accent); }
.shortcut-key:disabled { cursor: not-allowed; opacity: 0.45; }
.shortcut-key--danger {
  color: var(--destructive);
  border-color: color-mix(in srgb, var(--destructive) 20%, var(--border));
  background: color-mix(in srgb, var(--destructive) 3%, var(--background));
}
</style>
'''

TERMINAL_DIALOG = r'''<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { ExternalLink, Terminal, X } from 'lucide-vue-next'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'

const props = defineProps<{
  open: boolean
  /** 渲染成可停靠面板（控制台右侧栏），而不是弹窗 */
  docked?: boolean
}>()

const emit = defineEmits<{
  (e: 'update:open', value: boolean): void
}>()

const { t } = useI18n()

function openTerminalInNewTab() {
  window.open('/api/terminal/', '_blank')
}

function hideFrameScrollbars(event: Event) {
  const frame = event.currentTarget as HTMLIFrameElement | null
  try {
    const doc = frame?.contentDocument
    if (!doc) return

    const styleId = 'one-kvm-terminal-scrollbar-style'
    let style = doc.getElementById(styleId) as HTMLStyleElement | null
    if (!style) {
      style = doc.createElement('style')
      style.id = styleId
      const parent = doc.head || doc.documentElement
      parent.appendChild(style)
    }

    style.textContent = `
      html,
      body,
      .xterm-viewport {
        -ms-overflow-style: none !important;
        scrollbar-width: none !important;
      }

      html::-webkit-scrollbar,
      body::-webkit-scrollbar,
      .xterm-viewport::-webkit-scrollbar {
        width: 0 !important;
        height: 0 !important;
        display: none !important;
      }
    `
  } catch {
    // The terminal is served from the same origin; keep the dialog usable if a browser blocks access.
  }
}
</script>

<template>
  <div
    v-if="props.docked"
    class="flex h-full min-h-0 w-full flex-col overflow-hidden bg-background"
  >
    <div class="flex h-11 shrink-0 items-center justify-between gap-2 border-b px-3">
      <div class="flex min-w-0 items-center gap-2">
        <Terminal class="size-4 shrink-0" />
        <span class="truncate text-sm font-semibold">{{ t('extensions.ttyd.title') }}</span>
      </div>
      <div class="flex shrink-0 items-center gap-1">
        <Button
          variant="ghost"
          size="icon-sm"
          @click="openTerminalInNewTab"
          :aria-label="t('extensions.ttyd.openInNewTab')"
          :title="t('extensions.ttyd.openInNewTab')"
        >
          <ExternalLink class="size-3.5" />
        </Button>
        <Button
          variant="ghost"
          size="icon-sm"
          :aria-label="t('common.close')"
          :title="t('common.close')"
          @click="emit('update:open', false)"
        >
          <X class="size-3.5" />
        </Button>
      </div>
    </div>
    <div class="min-h-0 flex-1">
      <iframe
        v-if="props.open"
        src="/api/terminal/"
        class="block h-full w-full border-0"
        allow="clipboard-read; clipboard-write"
        scrolling="no"
        @load="hideFrameScrollbars"
      />
    </div>
  </div>
  <Dialog v-else :open="props.open" @update:open="emit('update:open', $event)">
    <DialogContent
      :show-close-button="false"
      class="w-[98vw] sm:w-[95vw] max-w-5xl h-[90dvh] sm:h-[85dvh] max-h-[720px] p-0 flex flex-col gap-0 overflow-hidden"
    >
      <DialogHeader class="px-3 sm:px-4 py-1 border-b shrink-0">
        <DialogTitle class="flex h-8 items-center justify-between w-full">
          <div class="flex items-center gap-2 min-w-0">
            <Terminal class="size-4 shrink-0" />
            <span class="truncate text-sm font-semibold">{{ t('extensions.ttyd.title') }}</span>
          </div>
          <div class="flex items-center gap-1 shrink-0">
            <Button
              variant="ghost"
              size="icon-sm"
              @click="openTerminalInNewTab"
              :aria-label="t('extensions.ttyd.openInNewTab')"
              :title="t('extensions.ttyd.openInNewTab')"
            >
              <ExternalLink class="size-3.5" />
            </Button>
            <DialogClose as-child>
              <Button variant="ghost" size="icon-sm">
                <X class="size-3.5" />
                <span class="sr-only">Close</span>
              </Button>
            </DialogClose>
          </div>
        </DialogTitle>
      </DialogHeader>
      <div class="flex-1 min-h-0">
        <iframe
          v-if="props.open"
          src="/api/terminal/"
          class="block w-full h-full border-0"
          allow="clipboard-read; clipboard-write"
          scrolling="no"
          @load="hideFrameScrollbars"
        />
      </div>
    </DialogContent>
  </Dialog>
</template>
'''


def main():
    console = ROOT / "web/src/views/ConsoleView.vue"
    if "rightDockPanel" in console.read_text(encoding="utf-8"):
        print("[SKIP] ConsoleView.vue 已经是右栏布局")
        return

    # ---------------------------------------------------------------- new panel
    write("web/src/components/KeyboardShortcutsPanel.vue", SHORTCUTS_PANEL)

    # ------------------------------------------------------------ terminal dock
    old_terminal = (ROOT / "web/src/components/TerminalDialog.vue").read_text(encoding="utf-8")
    if "docked" not in old_terminal:
        write("web/src/components/TerminalDialog.vue", TERMINAL_DIALOG)
    else:
        print("[SKIP] TerminalDialog.vue 已支持 docked")

    # --------------------------------------------------------------- stats dock
    stats_rel = "web/src/components/StatsSheet.vue"
    stats = (ROOT / stats_rel).read_text(encoding="utf-8")
    if "SheetContent" in stats:
        patch(
            stats_rel,
            [
                (
                    "import {\n"
                    "  Sheet,\n"
                    "  SheetContent,\n"
                    "  SheetHeader,\n"
                    "  SheetTitle,\n"
                    "} from '@/components/ui/sheet'\n"
                    "import { ScrollArea } from '@/components/ui/scroll-area'\n",
                    "import { ScrollArea } from '@/components/ui/scroll-area'\n"
                    "import { Button } from '@/components/ui/button'\n"
                    "import { X } from 'lucide-vue-next'\n",
                ),
                (
                    '<template>\n'
                    '  <Sheet :open="props.open" @update:open="emit(\'update:open\', $event)">\n'
                    '    <SheetContent\n'
                    '      side="right"\n'
                    '      class="w-[90vw] max-w-[440px] gap-0 overflow-hidden border-l bg-background p-0"\n'
                    '    >\n'
                    '      <!-- Header -->\n'
                    '      <SheetHeader class="shrink-0 border-b px-6 py-3">\n'
                    '        <div class="flex items-center gap-2">\n'
                    '          <SheetTitle class="text-base">{{ t(\'stats.title\') }}</SheetTitle>\n'
                    '          <Badge variant="secondary">WebRTC</Badge>\n'
                    '        </div>\n'
                    '      </SheetHeader>\n'
                    '\n'
                    '      <ScrollArea class="min-h-0 flex-1">\n',
                    '<template>\n'
                    '  <div class="flex h-full min-h-0 w-full flex-col overflow-hidden bg-background">\n'
                    '    <div class="flex shrink-0 items-center justify-between gap-2 border-b px-4 py-2.5">\n'
                    '      <div class="flex items-center gap-2">\n'
                    '        <h3 class="text-sm font-semibold">{{ t(\'stats.title\') }}</h3>\n'
                    '        <Badge variant="secondary">WebRTC</Badge>\n'
                    '      </div>\n'
                    '      <Button\n'
                    '        variant="ghost"\n'
                    '        size="icon-sm"\n'
                    '        :aria-label="t(\'common.close\')"\n'
                    '        :title="t(\'common.close\')"\n'
                    '        @click="emit(\'update:open\', false)"\n'
                    '      >\n'
                    '        <X class="size-4" />\n'
                    '      </Button>\n'
                    '    </div>\n'
                    '\n'
                    '    <ScrollArea class="min-h-0 flex-1">\n',
                ),
                (
                    '      </ScrollArea>\n'
                    '    </SheetContent>\n'
                    '  </Sheet>\n'
                    '</template>\n',
                    '    </ScrollArea>\n'
                    '  </div>\n'
                    '</template>\n',
                ),
            ],
        )
    else:
        print("[SKIP] StatsSheet.vue 已是停靠面板")

    # ------------------------------------------------------------------ i18n
    patch(
        "web/src/i18n/zh-CN.ts",
        [("  common: {\n    loading: '加载中...',\n    save: '保存',\n    cancel: '取消',\n",
          "  common: {\n    loading: '加载中...',\n    save: '保存',\n    cancel: '取消',\n    close: '关闭',\n")],
    )
    patch(
        "web/src/i18n/en-US.ts",
        [("  common: {\n    loading: 'Loading...',\n    save: 'Save',\n    cancel: 'Cancel',\n",
          "  common: {\n    loading: 'Loading...',\n    save: 'Save',\n    cancel: 'Cancel',\n    close: 'Close',\n")],
    )

    # --------------------------------------------------------------- ActionBar
    patch(
        "web/src/components/ActionBar.vue",
        [
            ("import KeyboardShortcutsPopover from '@/components/KeyboardShortcutsPopover.vue'\n", ""),
            (
                "  Keyboard,\n"
                "  Scaling,\n"
                "} from 'lucide-vue-next'\n",
                "  Keyboard,\n"
                "  Scaling,\n"
                "  Command,\n"
                "  Loader2,\n"
                "} from 'lucide-vue-next'\n",
            ),
            (
                "  shortcutsReady?: boolean\n"
                "  shortcutInputBusy?: boolean\n"
                "  shortcutBusy?: boolean\n"
                "}>()\n",
                "  shortcutsReady?: boolean\n"
                "  shortcutInputBusy?: boolean\n"
                "  shortcutBusy?: boolean\n"
                "  shortcutsOpen?: boolean\n"
                "}>()\n",
            ),
            (
                "  (e: 'openTerminal'): void\n"
                "  (e: 'executeShortcut', shortcut: KeyboardShortcut): void\n",
                "  (e: 'openTerminal'): void\n"
                "  (e: 'toggleShortcuts'): void\n"
                "  (e: 'executeShortcut', shortcut: KeyboardShortcut): void\n",
            ),
            ("const shortcutsOpen = ref(false)\n", ""),
            ("  msdDialogOpen.value = false\n  shortcutsOpen.value = false\n", "  msdDialogOpen.value = false\n"),
            (
                '        <KeyboardShortcutsPopover\n'
                '          v-model:open="shortcutsOpen"\n'
                '          :ready="props.shortcutsReady === true"\n'
                '          :input-busy="props.shortcutInputBusy"\n'
                '          :busy="props.shortcutBusy"\n'
                '          :side="isSidebarLayout ? \'right\' : \'bottom\'"\n'
                '          @execute="emit(\'executeShortcut\', $event)"\n'
                '          @cancel="emit(\'cancelShortcut\')"\n'
                '        />\n',
                '        <Button\n'
                '          data-fixed-action\n'
                '          data-shortcut-surface\n'
                '          variant="ghost"\n'
                '          size="sm"\n'
                '          class="size-8 p-0 text-xs sm:w-auto sm:gap-1.5 sm:px-2"\n'
                '          :aria-label="t(\'actionbar.shortcuts\')"\n'
                '          :title="t(\'actionbar.shortcuts\')"\n'
                '          :aria-pressed="!!props.shortcutsOpen"\n'
                '          @click="emit(\'toggleShortcuts\')"\n'
                '        >\n'
                '          <Loader2 v-if="props.shortcutBusy" class="size-3.5 animate-spin sm:size-4" />\n'
                '          <Command v-else class="size-3.5 sm:size-4" />\n'
                '          <span class="hidden xl:inline">{{ t(\'actionbar.shortcuts\') }}</span>\n'
                '        </Button>\n',
            ),
        ],
    )

    # ------------------------------------------------------------- ConsoleView
    patch(
        "web/src/views/ConsoleView.vue",
        [
            (
                "import TerminalDialog from '@/components/TerminalDialog.vue'\n",
                "import TerminalDialog from '@/components/TerminalDialog.vue'\n"
                "import KeyboardShortcutsPanel from '@/components/KeyboardShortcutsPanel.vue'\n",
            ),
            (
                "const virtualKeyboardAttached = ref(true)\n"
                "const statsSheetOpen = ref(false)\n",
                "const virtualKeyboardAttached = ref(true)\n"
                "type RightDockPanel = 'terminal' | 'stats' | 'shortcuts'\n"
                "const rightDockPanel = ref<RightDockPanel | null>(null)\n"
                "const statsSheetOpen = computed(() => rightDockPanel.value === 'stats')\n"
                "const shortcutsPanelOpen = computed(() => rightDockPanel.value === 'shortcuts')\n"
                "const rightDockWidth = computed(() => {\n"
                "  switch (rightDockPanel.value) {\n"
                "    case 'terminal': return 'min(92vw, 34rem)'\n"
                "    case 'stats': return 'min(92vw, 30rem)'\n"
                "    case 'shortcuts': return 'min(92vw, 22rem)'\n"
                "    default: return '0px'\n"
                "  }\n"
                "})\n",
            ),
            ("const showTerminalDialog = ref(false)\n", "const showTerminalDialog = computed(() => rightDockPanel.value === 'terminal')\n"),
            (
                "function openStatsSheet() {\n"
                "  if (showConnectionStats.value) {\n"
                "    statsSheetOpen.value = true\n"
                "  }\n"
                "}\n"
                "\n"
                "watch(showConnectionStats, (canShow) => {\n"
                "  if (!canShow) {\n"
                "    statsSheetOpen.value = false\n"
                "  }\n"
                "})\n",
                "function setRightDock(panel: RightDockPanel | null) {\n"
                "  if (rightDockPanel.value === 'shortcuts' && panel !== 'shortcuts' && shortcutBusy.value) {\n"
                "    cancelShortcut()\n"
                "  }\n"
                "  rightDockPanel.value = panel\n"
                "}\n"
                "\n"
                "function openStatsSheet() {\n"
                "  if (!showConnectionStats.value) return\n"
                "  setRightDock(rightDockPanel.value === 'stats' ? null : 'stats')\n"
                "}\n"
                "\n"
                "function toggleShortcutsPanel() {\n"
                "  setRightDock(rightDockPanel.value === 'shortcuts' ? null : 'shortcuts')\n"
                "}\n"
                "\n"
                "function closeRightDock() {\n"
                "  setRightDock(null)\n"
                "}\n"
                "\n"
                "watch(showConnectionStats, (canShow) => {\n"
                "  if (!canShow && rightDockPanel.value === 'stats') {\n"
                "    rightDockPanel.value = null\n"
                "  }\n"
                "})\n",
            ),
            (
                "watch(showTerminal, (visible) => {\n"
                "  if (!visible) showTerminalDialog.value = false\n"
                "})\n",
                "watch(showTerminal, (visible) => {\n"
                "  if (!visible && rightDockPanel.value === 'terminal') rightDockPanel.value = null\n"
                "})\n",
            ),
            (
                "function openTerminal() {\n"
                "  if (!showTerminal.value) return\n"
                "  if (!ttydStatus.value?.running) return\n"
                "  showTerminalDialog.value = true\n"
                "}\n",
                "function openTerminal() {\n"
                "  if (!showTerminal.value) return\n"
                "  if (!ttydStatus.value?.running) return\n"
                "  setRightDock(rightDockPanel.value === 'terminal' ? null : 'terminal')\n"
                "}\n",
            ),
            (
                '        :stats-open="statsSheetOpen"\n'
                '        :terminal-open="showTerminalDialog"\n',
                '        :stats-open="statsSheetOpen"\n'
                '        :terminal-open="showTerminalDialog"\n'
                '        :shortcuts-open="shortcutsPanelOpen"\n',
            ),
            (
                '        @toggle-stats="openStatsSheet"\n'
                '        @toggle-virtual-keyboard="handleToggleVirtualKeyboard"\n',
                '        @toggle-stats="openStatsSheet"\n'
                '        @toggle-shortcuts="toggleShortcutsPanel"\n'
                '        @toggle-virtual-keyboard="handleToggleVirtualKeyboard"\n',
            ),
            (
                '          <div\n'
                '            class="relative grid place-items-center"\n'
                '            :class="videoStageClass"\n'
                '          >\n',
                '          <div\n'
                '            class="relative grid items-center"\n'
                '            :class="[videoStageClass, rightDockPanel ? \'justify-items-start\' : \'justify-items-center\']"\n'
                '          >\n',
            ),
            (
                '        </div>\n'
                '        </div>\n'
                '\n'
                '      </div>\n'
                '    </div>\n'
                '    <Teleport :to="virtualKeyboardAttached ? \'#keyboard-anchor\' : \'body\'" :disabled="virtualKeyboardAttached">\n',
                '        </div>\n'
                '        </div>\n'
                '\n'
                '        <Transition name="right-dock">\n'
                '          <div\n'
                '            v-if="rightDockPanel"\n'
                '            class="console-right-dock-host"\n'
                '            :style="{ width: rightDockWidth }"\n'
                '          >\n'
                '            <aside\n'
                '              class="console-right-dock"\n'
                '              :style="{ width: rightDockWidth, minWidth: rightDockWidth }"\n'
                '            >\n'
                '              <TerminalDialog\n'
                '                v-if="rightDockPanel === \'terminal\'"\n'
                '                docked\n'
                '                :open="true"\n'
                '                @update:open="closeRightDock"\n'
                '              />\n'
                '              <StatsSheet\n'
                '                v-else-if="rightDockPanel === \'stats\' && showConnectionStats"\n'
                '                :open="true"\n'
                '                :webrtc-stats="webrtc.stats.value"\n'
                '                @update:open="closeRightDock"\n'
                '              />\n'
                '              <KeyboardShortcutsPanel\n'
                '                v-else-if="rightDockPanel === \'shortcuts\'"\n'
                '                :ready="isConsoleActive && hidStatus === \'connected\' && hidWs.connected.value && !hidWs.networkError.value && !hidWs.hidUnavailable.value"\n'
                '                :input-busy="pressedKeys.length > 0 || activeModifierMask !== 0 || keyboardLockPending"\n'
                '                :busy="shortcutBusy"\n'
                '                @close="closeRightDock"\n'
                '                @execute="executeShortcut"\n'
                '                @cancel="cancelShortcut"\n'
                '              />\n'
                '            </aside>\n'
                '          </div>\n'
                '        </Transition>\n'
                '\n'
                '      </div>\n'
                '    </div>\n'
                '    <Teleport :to="virtualKeyboardAttached ? \'#keyboard-anchor\' : \'body\'" :disabled="virtualKeyboardAttached">\n',
            ),
            (
                '    <StatsSheet\n'
                '      v-if="showConnectionStats"\n'
                '      v-model:open="statsSheetOpen"\n'
                '      :webrtc-stats="webrtc.stats.value"\n'
                '    />\n'
                '    <TerminalDialog v-if="showTerminal" v-model:open="showTerminalDialog" />\n',
                '',
            ),
            (
                '.video-workspace:fullscreen {\n'
                '  width: 100vw;\n'
                '  height: 100vh;\n'
                '}\n',
                '.video-workspace:fullscreen {\n'
                '  width: 100vw;\n'
                '  height: 100vh;\n'
                '}\n'
                '\n'
                '/* 右侧停靠栏：参与布局，把视频区域整体往左推 */\n'
                '.console-right-dock-host {\n'
                '  position: relative;\n'
                '  flex: 0 0 auto;\n'
                '  align-self: stretch;\n'
                '  min-width: 0;\n'
                '  overflow: hidden;\n'
                '  transition: width 240ms cubic-bezier(0.4, 0, 0.2, 1);\n'
                '}\n'
                '.console-right-dock {\n'
                '  display: flex;\n'
                '  flex-direction: column;\n'
                '  height: 100%;\n'
                '  min-height: 0;\n'
                '  border-left: 1px solid var(--border);\n'
                '  background: var(--background);\n'
                '}\n'
                '.right-dock-enter-active,\n'
                '.right-dock-leave-active {\n'
                '  transition: width 240ms cubic-bezier(0.4, 0, 0.2, 1), opacity 180ms ease;\n'
                '}\n'
                '.right-dock-enter-from,\n'
                '.right-dock-leave-to {\n'
                '  width: 0 !important;\n'
                '  opacity: 0;\n'
                '}\n'
                '@media (max-width: 767.98px) {\n'
                '  .console-right-dock-host {\n'
                '    position: absolute;\n'
                '    inset: 0 0 0 auto;\n'
                '    z-index: 45;\n'
                '    width: 92vw !important;\n'
                '    box-shadow: -12px 0 32px rgba(15, 23, 42, 0.28);\n'
                '  }\n'
                '  .console-right-dock {\n'
                '    width: 92vw !important;\n'
                '    min-width: 92vw !important;\n'
                '  }\n'
                '}\n',
            ),
        ],
    )

    print("右侧停靠栏补丁完成")


if __name__ == "__main__":
    main()
