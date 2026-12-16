#!/usr/bin/env python3
"""ttyd 弹窗：缩小圆角 + 支持拖动标题栏移动窗口。"""
import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/root/Repositories/opensource/One-KVM")
p = ROOT / "web/src/components/TerminalDialog.vue"
s = p.read_text(encoding="utf-8")

pairs = [
    (
        "import { useI18n } from 'vue-i18n'\n",
        "import { onBeforeUnmount } from 'vue'\n"
        "import { useI18n } from 'vue-i18n'\n",
    ),
    (
        "function hideFrameScrollbars(event: Event) {\n",
        "let dragEl: HTMLElement | null = null\n"
        "let dragStartX = 0\n"
        "let dragStartY = 0\n"
        "let dragBaseX = 0\n"
        "let dragBaseY = 0\n"
        "\n"
        "function startDrag(event: PointerEvent) {\n"
        "  if (event.button !== 0) return\n"
        "  const target = event.target as HTMLElement | null\n"
        "  if (target?.closest('button, a, input, textarea, select')) return\n"
        "  const header = event.currentTarget as HTMLElement\n"
        "  const dialog = header.closest('[data-slot=\"dialog-content\"]') as HTMLElement | null\n"
        "  if (!dialog) return\n"
        "  const match = /translate\\(([-\\d.]+)px,\\s*([-\\d.]+)px\\)/.exec(dialog.style.transform)\n"
        "  dragBaseX = Number.parseFloat(match?.[1] ?? '') || 0\n"
        "  dragBaseY = Number.parseFloat(match?.[2] ?? '') || 0\n"
        "  dragStartX = event.clientX\n"
        "  dragStartY = event.clientY\n"
        "  dragEl = dialog\n"
        "  window.addEventListener('pointermove', onDragMove)\n"
        "  window.addEventListener('pointerup', stopDrag)\n"
        "  event.preventDefault()\n"
        "}\n"
        "\n"
        "function onDragMove(event: PointerEvent) {\n"
        "  if (!dragEl) return\n"
        "  const rect = dragEl.getBoundingClientRect()\n"
        "  const halfW = rect.width / 2\n"
        "  const halfH = rect.height / 2\n"
        "  const nextX = dragBaseX + (event.clientX - dragStartX)\n"
        "  const nextY = dragBaseY + (event.clientY - dragStartY)\n"
        "  const maxX = window.innerWidth / 2 + halfW - 80\n"
        "  const minX = 80 - window.innerWidth / 2 - halfW\n"
        "  const maxY = window.innerHeight / 2 + halfH - 60\n"
        "  const minY = 60 - window.innerHeight / 2 - halfH\n"
        "  dragEl.style.transform = `translate(${Math.min(maxX, Math.max(minX, nextX))}px, ${Math.min(maxY, Math.max(minY, nextY))}px)`\n"
        "}\n"
        "\n"
        "function stopDrag() {\n"
        "  dragEl = null\n"
        "  window.removeEventListener('pointermove', onDragMove)\n"
        "  window.removeEventListener('pointerup', stopDrag)\n"
        "}\n"
        "\n"
        "onBeforeUnmount(stopDrag)\n"
        "\n"
        "function hideFrameScrollbars(event: Event) {\n",
    ),
    (
        '      class="w-[92vw] h-[80dvh] max-h-[720px] p-0 flex flex-col gap-0 overflow-hidden"\n',
        '      class="w-[92vw] h-[80dvh] max-h-[720px] rounded-sm p-0 flex flex-col gap-0 overflow-hidden"\n',
    ),
    (
        '      <DialogHeader class="px-3 sm:px-4 py-1 border-b shrink-0">\n',
        '      <DialogHeader\n'
        '        class="px-3 sm:px-4 py-1 border-b shrink-0 cursor-move select-none touch-none"\n'
        '        @pointerdown="startDrag"\n'
        '      >\n',
    ),
]

for old, new in pairs:
    count = s.count(old)
    if count != 1:
        sys.exit(f"[FAIL] matched {count} for {old[:70]!r}")
    s = s.replace(old, new, 1)

p.write_text(s, encoding="utf-8", newline="\n")
print("圆角 + 拖动完成")
