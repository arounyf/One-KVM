#!/usr/bin/env python3
"""快捷键面板增加“启动 / 装机”组：F2、Del、F7-F12。

覆盖主流 BIOS / 启动菜单：
  F2 / Del / F10   BIOS 设置
  F7 / F9 / F11 / F12  启动菜单 / 恢复
  F8              Windows 高级启动
"""
import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/root/Repositories/opensource/One-KVM")


def patch(rel, pairs):
    p = ROOT / rel
    s = p.read_text(encoding="utf-8")
    for old, new in pairs:
        count = s.count(old)
        if count != 1:
            sys.exit(f"[FAIL] {rel}: matched {count} -> {old[:120]!r}")
        s = s.replace(old, new, 1)
    p.write_text(s, encoding="utf-8", newline="\n")
    print(f"[OK] {rel}")


PANEL = r'''<script setup lang="ts">
import { computed, onBeforeUnmount } from 'vue'
import { useI18n } from 'vue-i18n'
import { CircleHelp } from 'lucide-vue-next'
import { ScrollArea } from '@/components/ui/scroll-area'
import {
  keyboardShortcuts, bootShortcuts, sysrqDiagnostics, sysrqRecovery,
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

const sections = computed(() => [
  { title: 'SYSTEM', items: keyboardShortcuts, cols: 'grid-cols-3', help: false },
  { title: 'BIOS', items: bootShortcuts, cols: 'grid-cols-5', help: false },
  {
    title: 'Alt + SysRq +',
    items: [...sysrqDiagnostics, ...sysrqRecovery],
    cols: 'grid-cols-4',
    help: true,
  },
])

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
    <ScrollArea class="min-h-0 flex-1">
      <div class="p-4">
        <div v-for="(section, index) in sections" :key="index">
          <div
            v-if="section.title"
            class="flex items-center justify-between text-[13px] text-muted-foreground"
            :class="index === 0 ? 'pb-2' : 'mt-3 border-t pt-3'"
          >
            <span>{{ section.title }}</span>
            <a
              v-if="section.help"
              href="https://docs.kernel.org/admin-guide/sysrq.html" target="_blank" rel="noopener noreferrer"
              :title="t('shortcuts.sysrqHelp')" :aria-label="t('shortcuts.sysrqHelp')"
            ><CircleHelp class="size-3.5" /></a>
          </div>
          <div class="grid gap-1.5" :class="[section.cols, { 'mt-2': !!section.title }]">
            <button
              v-for="shortcut in section.items" :key="shortcut.id" type="button"
              class="shortcut-key" :class="{ 'shortcut-key--danger': shortcut.destructive }"
              :data-shortcut="shortcut.id" :disabled="disabled"
              :title="!ready ? t('shortcuts.unavailable') : inputBusy ? t('shortcuts.releaseKeys') : description(shortcut)"
              :aria-label="description(shortcut)" @click="select(shortcut)"
            >{{ shortcut.label }}</button>
          </div>
        </div>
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


def main():
    lib = ROOT / "web/src/lib/keyboardShortcuts.ts"
    if "bootShortcuts" not in lib.read_text(encoding="utf-8"):
        patch(
            "web/src/lib/keyboardShortcuts.ts",
            [
                (
                    "  combination('force-quit', 'Cmd+Opt+Esc', [Key.MetaLeft, Key.AltLeft, Key.Escape]),\n"
                    "]\n",
                    "  combination('force-quit', 'Cmd+Opt+Esc', [Key.MetaLeft, Key.AltLeft, Key.Escape]),\n"
                    "]\n"
                    "\n"
                    "/** 开机 / 装机常用：BIOS 设置、启动菜单、恢复 */\n"
                    "export const bootShortcuts: KeyboardShortcut[] = [\n"
                    "  combination('boot-f2', 'F2', [Key.F2]),\n"
                    "  combination('boot-del', 'Del', [Key.Delete]),\n"
                    "  combination('boot-f7', 'F7', [Key.F7]),\n"
                    "  combination('boot-f8', 'F8', [Key.F8]),\n"
                    "  combination('boot-f9', 'F9', [Key.F9]),\n"
                    "  combination('boot-f10', 'F10', [Key.F10]),\n"
                    "  combination('boot-f11', 'F11', [Key.F11]),\n"
                    "  combination('boot-f12', 'F12', [Key.F12]),\n"
                    "]\n",
                ),
            ],
        )
    else:
        print("[SKIP] keyboardShortcuts.ts 已有 bootShortcuts")

    (ROOT / "web/src/components/KeyboardShortcutsPanel.vue").write_text(
        PANEL, encoding="utf-8", newline="\n"
    )
    print("[OK] web/src/components/KeyboardShortcutsPanel.vue")

    patch(
        "web/src/i18n/zh-CN.ts",
        [
            (
                '    releaseKeys: "请先释放已按下的键",\n',
                '    releaseKeys: "请先释放已按下的键",\n'
                '    bootGroup: "启动 / 装机",\n',
            ),
            (
                '      \'force-quit\': "强制退出应用",\n',
                '      \'force-quit\': "强制退出应用",\n'
                '      \'boot-f2\': "BIOS / UEFI 设置（F2）",\n'
                '      \'boot-del\': "BIOS 设置（Del）",\n'
                '      \'boot-f7\': "启动菜单（华硕等）",\n'
                '      \'boot-f8\': "Windows 高级启动 / 恢复",\n'
                '      \'boot-f9\': "启动设备菜单（惠普）",\n'
                '      \'boot-f10\': "BIOS 设置（惠普）",\n'
                '      \'boot-f11\': "启动菜单 / 恢复（部分品牌）",\n'
                '      \'boot-f12\': "启动菜单（戴尔 / 联想等）",\n',
            ),
        ],
    )
    patch(
        "web/src/i18n/en-US.ts",
        [
            (
                '    releaseKeys: "Release held keys first",\n',
                '    releaseKeys: "Release held keys first",\n'
                '    bootGroup: "Boot / OS install",\n',
            ),
            (
                '      \'force-quit\': "Force Quit Applications",\n',
                '      \'force-quit\': "Force Quit Applications",\n'
                '      \'boot-f2\': "BIOS / UEFI setup (F2)",\n'
                '      \'boot-del\': "BIOS setup (Del)",\n'
                '      \'boot-f7\': "Boot menu (ASUS, etc.)",\n'
                '      \'boot-f8\': "Windows advanced boot / recovery",\n'
                '      \'boot-f9\': "Boot device menu (HP)",\n'
                '      \'boot-f10\': "BIOS setup (HP)",\n'
                '      \'boot-f11\': "Boot menu / recovery (some vendors)",\n'
                '      \'boot-f12\': "Boot menu (Dell / Lenovo, etc.)",\n',
            ),
        ],
    )

    print("启动 / 装机快捷键补丁完成")


if __name__ == "__main__":
    main()
