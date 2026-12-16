#!/usr/bin/env python3
"""停靠栏 v13：

1. 网页终端改回弹窗（优化比例），不再走右侧停靠栏
2. 连接统计在默认顶栏布局下限制最大宽度 22rem，另两个布局保持原宽度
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
    patch(
        "web/src/views/ConsoleView.vue",
        [
            (
                "type RightDockPanel = 'terminal' | 'stats' | 'shortcuts'\n",
                "type RightDockPanel = 'stats' | 'shortcuts'\n",
            ),
            (
                "const CONSOLE_DOCK_MAX = 720\n",
                "const CONSOLE_DOCK_MAX = 720\n"
                "const STATS_DOCK_MAX = 352\n",
            ),
            (
                "  const width = Math.min(CONSOLE_DOCK_MAX, Math.max(CONSOLE_DOCK_MIN, available))\n"
                "  return `${Math.round(width)}px`\n",
                "  const width = Math.min(CONSOLE_DOCK_MAX, Math.max(CONSOLE_DOCK_MIN, available))\n"
                "  const capped = rightDockPanel.value === 'stats' ? Math.min(width, STATS_DOCK_MAX) : width\n"
                "  return `${Math.round(capped)}px`\n",
            ),
            (
                "const showTerminalDialog = computed(() => rightDockPanel.value === 'terminal')\n",
                "const showTerminalDialog = ref(false)\n",
            ),
            (
                "watch(showTerminal, (visible) => {\n"
                "  if (!visible && rightDockPanel.value === 'terminal') setRightDock(null)\n"
                "})\n",
                "watch(showTerminal, (visible) => {\n"
                "  if (!visible) showTerminalDialog.value = false\n"
                "})\n",
            ),
            (
                "function openTerminal() {\n"
                "  if (!showTerminal.value) return\n"
                "  if (!ttydStatus.value?.running) return\n"
                "  setRightDock(rightDockPanel.value === 'terminal' ? null : 'terminal')\n"
                "}\n",
                "function openTerminal() {\n"
                "  if (!showTerminal.value) return\n"
                "  if (!ttydStatus.value?.running) return\n"
                "  showTerminalDialog.value = true\n"
                "}\n",
            ),
            (
                '              <TerminalDialog\n'
                '                v-if="rightDockPanel === \'terminal\'"\n'
                '                docked\n'
                '                :open="true"\n'
                '                @update:open="closeRightDock"\n'
                '              />\n'
                '              <StatsSheet\n'
                '                v-else-if="rightDockPanel === \'stats\' && showConnectionStats"\n',
                '              <StatsSheet\n'
                '                v-if="rightDockPanel === \'stats\' && showConnectionStats"\n',
            ),
            (
                '    <Dialog v-model:open="changePasswordDialogOpen">\n',
                '    <TerminalDialog v-if="showTerminal" v-model:open="showTerminalDialog" />\n'
                '    <Dialog v-model:open="changePasswordDialogOpen">\n',
            ),
        ],
    )

    patch(
        "web/src/components/TerminalDialog.vue",
        [
            (
                '      class="w-[98vw] sm:w-[95vw] max-w-5xl h-[90dvh] sm:h-[85dvh] max-h-[720px] p-0 flex flex-col gap-0 overflow-hidden"\n',
                '      class="w-[92vw] max-w-[32rem] h-[80dvh] max-h-[720px] p-0 flex flex-col gap-0 overflow-hidden"\n',
            ),
        ],
    )

    print("网页终端回弹窗 + 统计宽度调整完成")


if __name__ == "__main__":
    main()
