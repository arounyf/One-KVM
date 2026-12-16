#!/usr/bin/env python3
"""ttyd 弹窗放大到视频区域大小；移除菜单双击开新标签的功能和提示。"""
import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/root/Repositories/opensource/One-KVM")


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


def main():
    # ------------------------------------------------------------- TerminalDialog
    patch(
        "web/src/components/TerminalDialog.vue",
        [
            (
                '      class="w-[92vw] max-w-[32rem] h-[80dvh] max-h-[720px] p-0 flex flex-col gap-0 overflow-hidden"\n',
                '      class="w-[92vw] h-[80dvh] max-h-[720px] p-0 flex flex-col gap-0 overflow-hidden"\n'
                '      style="max-width: min(92vw, 64rem)"\n',
            ),
        ],
    )

    # ------------------------------------------------------------------ ActionBar
    patch(
        "web/src/components/ActionBar.vue",
        [
            (
                "let terminalClickTimer: number | undefined\n"
                "function handleTerminalClick(event: MouseEvent) {\n"
                "  if (event.detail > 1) return\n"
                "  if (terminalClickTimer) window.clearTimeout(terminalClickTimer)\n"
                "  terminalClickTimer = window.setTimeout(() => {\n"
                "    terminalClickTimer = undefined\n"
                "    emit('openTerminal')\n"
                "  }, 220)\n"
                "}\n"
                "function handleTerminalDblClick() {\n"
                "  if (terminalClickTimer) {\n"
                "    window.clearTimeout(terminalClickTimer)\n"
                "    terminalClickTimer = undefined\n"
                "  }\n"
                "  emit('openTerminalTab')\n"
                "}\n"
                "\n",
                "",
            ),
            ("  (e: 'openTerminalTab'): void\n", ""),
            (
                "onUnmounted(() => {\n"
                "  if (terminalClickTimer) window.clearTimeout(terminalClickTimer)\n"
                "  layoutResizeObserver?.disconnect()\n",
                "onUnmounted(() => {\n"
                "  layoutResizeObserver?.disconnect()\n",
            ),
            (
                "                  :title=\"t('actionbar.webTerminalHint')\"\n"
                "                  :aria-pressed=\"!!props.terminalOpen\"\n"
                "                  @click=\"handleTerminalClick\"\n"
                "                  @dblclick.prevent=\"handleTerminalDblClick\"\n",
                "                  :title=\"t('extensions.ttyd.title')\"\n"
                "                  :aria-pressed=\"!!props.terminalOpen\"\n"
                "                  @click=\"emit('openTerminal')\"\n",
            ),
            (
                "                <p>{{ t('actionbar.webTerminalHint') }}</p>\n",
                "                <p>{{ t('extensions.ttyd.title') }}</p>\n",
            ),
        ],
    )

    # -------------------------------------------------------- ConsoleHeaderActions
    patch(
        "web/src/components/ConsoleHeaderActions.vue",
        [
            ("import { ref, onUnmounted } from 'vue'\n", "import { ref } from 'vue'\n"),
            ("  (e: 'openTerminalTab'): void\n", ""),
            (
                "let terminalClickTimer: number | undefined\n"
                "function handleTerminalClick(event: MouseEvent) {\n"
                "  if (event.detail > 1) return\n"
                "  if (terminalClickTimer) window.clearTimeout(terminalClickTimer)\n"
                "  terminalClickTimer = window.setTimeout(() => {\n"
                "    terminalClickTimer = undefined\n"
                "    emit('openTerminal')\n"
                "  }, 220)\n"
                "}\n"
                "function handleTerminalDblClick() {\n"
                "  if (terminalClickTimer) {\n"
                "    window.clearTimeout(terminalClickTimer)\n"
                "    terminalClickTimer = undefined\n"
                "  }\n"
                "  emit('openTerminalTab')\n"
                "}\n"
                "onUnmounted(() => {\n"
                "  if (terminalClickTimer) window.clearTimeout(terminalClickTimer)\n"
                "})\n",
                "",
            ),
            (
                ":title=\"t('actionbar.webTerminalHint')\" :disabled=\"!terminalRunning\" :aria-pressed=\"!!terminalOpen\" @click=\"handleTerminalClick\" @dblclick.prevent=\"handleTerminalDblClick\"",
                ":title=\"t('actionbar.webTerminal')\" :disabled=\"!terminalRunning\" :aria-pressed=\"!!terminalOpen\" @click=\"emit('openTerminal')\"",
            ),
        ],
    )

    # ---------------------------------------------------------------- ConsoleView
    patch(
        "web/src/views/ConsoleView.vue",
        [
            ("import { terminalUrl } from '@/lib/terminalTheme'\n", ""),
            (
                "function openTerminalTab() {\n"
                "  if (!showTerminal.value) return\n"
                "  if (!ttydStatus.value?.running) return\n"
                "  window.open(terminalUrl(), '_blank', 'noopener')\n"
                "}\n"
                "\n",
                "",
            ),
            ('              @open-terminal-tab="openTerminalTab"\n', ""),
            ('        @open-terminal-tab="openTerminalTab"\n', ""),
        ],
    )

    # -------------------------------------------------------------------- i18n
    patch(
        "web/src/i18n/zh-CN.ts",
        [("    webTerminalHint: '网页终端（双击在新标签页打开）',\n", "")],
    )
    patch(
        "web/src/i18n/en-US.ts",
        [("    webTerminalHint: 'Web Terminal (double-click to open in a new tab)',\n", "")],
    )

    print("ttyd 弹窗尺寸 + 移除双击提示完成")


if __name__ == "__main__":
    main()
