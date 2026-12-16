#!/usr/bin/env python3
"""停靠栏 v7：右栏支持拖拽调宽（默认仍是视频优先）。

- 左边缘 6px 拖拽条，向左拖变宽，向右拖变窄
- 双击拖拽条恢复自动宽度
- 手动宽度存 localStorage，刷新/重开保持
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


def main():
    rel = "web/src/views/ConsoleView.vue"
    if "manualDockWidth" in (ROOT / rel).read_text(encoding="utf-8"):
        print("[SKIP] ConsoleView.vue 已支持拖拽")
        return

    patch(
        rel,
        [
            (
                "const CONSOLE_DOCK_MIN = 360\n"
                "const CONSOLE_DOCK_MAX = 720\n",
                "const CONSOLE_DOCK_MIN = 360\n"
                "const CONSOLE_DOCK_MAX = 720\n"
                "const MANUAL_DOCK_MIN = 280\n"
                "const MANUAL_DOCK_MAX = 960\n"
                "const manualDockWidth = ref<number | null>(\n"
                "  Number(localStorage.getItem('consoleDockWidth')) || null,\n"
                ")\n"
                "function startDockResize(event: PointerEvent) {\n"
                "  const host = (event.currentTarget as HTMLElement).parentElement\n"
                "  if (!host) return\n"
                "  const target = event.currentTarget as HTMLElement\n"
                "  const startX = event.clientX\n"
                "  const startWidth = host.getBoundingClientRect().width\n"
                "  target.setPointerCapture(event.pointerId)\n"
                "  const move = (e: PointerEvent) => {\n"
                "    const raw = startWidth + (startX - e.clientX)\n"
                "    const max = Math.min(MANUAL_DOCK_MAX, Math.max(MANUAL_DOCK_MIN, consoleRowWidth.value * 0.75))\n"
                "    manualDockWidth.value = Math.round(Math.min(max, Math.max(MANUAL_DOCK_MIN, raw)))\n"
                "  }\n"
                "  const up = () => {\n"
                "    target.removeEventListener('pointermove', move)\n"
                "    target.removeEventListener('pointerup', up)\n"
                "    if (manualDockWidth.value) {\n"
                "      try { localStorage.setItem('consoleDockWidth', String(manualDockWidth.value)) } catch { /* ignore */ }\n"
                "    }\n"
                "  }\n"
                "  target.addEventListener('pointermove', move)\n"
                "  target.addEventListener('pointerup', up)\n"
                "}\n"
                "function resetDockWidth() {\n"
                "  manualDockWidth.value = null\n"
                "  try { localStorage.removeItem('consoleDockWidth') } catch { /* ignore */ }\n"
                "}\n",
            ),
            (
                "const rightDockWidth = computed(() => {\n"
                "  if (!rightDockPanel.value) return '0px'\n",
                "const rightDockWidth = computed(() => {\n"
                "  if (!rightDockPanel.value) return '0px'\n"
                "  if (manualDockWidth.value) return `${manualDockWidth.value}px`\n",
            ),
            (
                "            <aside\n"
                "              class=\"console-right-dock\"\n",
                "            <div\n"
                "              class=\"console-right-dock__resize\"\n"
                "              title=\"拖拽调整宽度，双击恢复自动\"\n"
                "              @pointerdown.prevent=\"startDockResize\"\n"
                "              @dblclick=\"resetDockWidth\"\n"
                "            ></div>\n"
                "            <aside\n"
                "              class=\"console-right-dock\"\n",
            ),
            (
                ".console-right-dock__close {\n",
                ".console-right-dock__resize {\n"
                "  position: absolute;\n"
                "  top: 0;\n"
                "  bottom: 0;\n"
                "  left: 0;\n"
                "  z-index: 20;\n"
                "  width: 6px;\n"
                "  cursor: col-resize;\n"
                "}\n"
                ".console-right-dock__resize:hover {\n"
                "  background: color-mix(in srgb, var(--primary) 35%, transparent);\n"
                "}\n"
                ".console-right-dock__close {\n",
            ),
            (
                "@media (max-width: 767.98px) {\n"
                "  .console-right-dock-host {\n",
                "@media (max-width: 767.98px) {\n"
                "  .console-right-dock__resize {\n"
                "    display: none;\n"
                "  }\n"
                "  .console-right-dock-host {\n",
            ),
        ],
    )

    print("停靠栏 v7 调整完成")


if __name__ == "__main__":
    main()
