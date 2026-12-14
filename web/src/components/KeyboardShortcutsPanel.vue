<script setup lang="ts">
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
