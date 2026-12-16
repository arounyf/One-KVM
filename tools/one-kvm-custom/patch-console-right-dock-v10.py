#!/usr/bin/env python3
"""停靠栏 v10：

1. 侧边栏/浮动栏下右栏最小宽度从 360 降到 240，按实际剩余空间让出宽度，
   打开终端时视频不再被缩放
2. 网页终端固定深色主题（One Dark），不再跟随应用明暗、不再出现白色
3. “网页终端”按钮：双击在新标签页打开（单击仍开右栏），tooltip 加提示
"""
import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/root/Repositories/opensource/One-KVM")

TERMINAL_THEME = r'''export interface TerminalTheme {
  background: string
  foreground: string
  cursor: string
  cursorAccent: string
  selectionBackground: string
  black: string
  red: string
  green: string
  yellow: string
  blue: string
  magenta: string
  cyan: string
  white: string
  brightBlack: string
  brightRed: string
  brightGreen: string
  brightYellow: string
  brightBlue: string
  brightMagenta: string
  brightCyan: string
  brightWhite: string
}

/** One Dark（Atom / VS Code 经典深色主题） */
const DARK_THEME: TerminalTheme = {
  background: '#282c34',
  foreground: '#abb2bf',
  cursor: '#528bff',
  cursorAccent: '#282c34',
  selectionBackground: '#3e4451',
  black: '#1e2127',
  red: '#e06c75',
  green: '#98c379',
  yellow: '#d19a66',
  blue: '#61afef',
  magenta: '#c678dd',
  cyan: '#56b6c2',
  white: '#abb2bf',
  brightBlack: '#5c6370',
  brightRed: '#e06c75',
  brightGreen: '#98c379',
  brightYellow: '#e5c07b',
  brightBlue: '#61afef',
  brightMagenta: '#c678dd',
  brightCyan: '#56b6c2',
  brightWhite: '#ffffff',
}

export function terminalTheme(): TerminalTheme {
  return DARK_THEME
}

/** 优先用本机编程字体，缺失时回落到系统等宽字体 */
const TERMINAL_FONT = [
  '"JetBrains Mono"',
  '"Cascadia Code"',
  '"Fira Code"',
  '"SFMono-Regular"',
  'Consolas',
  '"Liberation Mono"',
  'Menlo',
  'monospace',
].join(', ')

/** ttyd 支持通过 URL query 覆盖 xterm.js 的 client option。 */
export function terminalUrl(): string {
  const params = new URLSearchParams({
    theme: JSON.stringify(DARK_THEME),
    fontFamily: TERMINAL_FONT,
    fontSize: '14',
    cursorBlink: 'true',
    cursorStyle: 'bar',
    scrollback: '5000',
  })
  return `/api/terminal/?${params.toString()}`
}
'''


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
    # ------------------------------------------------------------ terminal theme
    (ROOT / "web/src/lib/terminalTheme.ts").write_text(
        TERMINAL_THEME, encoding="utf-8", newline="\n"
    )
    print("[OK] web/src/lib/terminalTheme.ts")

    # ------------------------------------------------------------ TerminalDialog
    terminal = (ROOT / "web/src/components/TerminalDialog.vue").read_text(encoding="utf-8")
    if "termDark" in terminal:
        patch(
            "web/src/components/TerminalDialog.vue",
            [
                (
                    "import { computed, ref, watch } from 'vue'\n"
                    "import { useI18n } from 'vue-i18n'\n",
                    "import { useI18n } from 'vue-i18n'\n",
                ),
                (
                    "import { useTheme } from '@/composables/useTheme'\n"
                    "import { terminalTheme, terminalUrl } from '@/lib/terminalTheme'\n",
                    "import { terminalTheme, terminalUrl } from '@/lib/terminalTheme'\n",
                ),
                (
                    "const { isDark } = useTheme()\n"
                    "// 打开面板时快照一次主题：面板开着时切主题不重载终端，下次打开再更新\n"
                    "const termDark = ref(isDark.value)\n"
                    "watch(() => props.open, (open) => {\n"
                    "  if (open) termDark.value = isDark.value\n"
                    "})\n"
                    "const terminalSrc = computed(() => terminalUrl(termDark.value))\n"
                    "const terminalBackground = computed(() => terminalTheme(termDark.value).background)\n"
                    "\n"
                    "function openTerminalInNewTab() {\n"
                    "  window.open(terminalSrc.value, '_blank')\n"
                    "}\n",
                    "// 终端固定使用深色主题，不跟随应用明暗切换\n"
                    "const terminalSrc = terminalUrl()\n"
                    "const terminalBackground = terminalTheme().background\n"
                    "\n"
                    "function openTerminalInNewTab() {\n"
                    "  window.open(terminalSrc, '_blank', 'noopener')\n"
                    "}\n",
                ),
                (
                    "    const pageBackground = terminalTheme(termDark.value).background\n",
                    "    const pageBackground = terminalBackground\n",
                ),
            ],
        )
    else:
        print("[SKIP] TerminalDialog.vue 已是固定主题")

    # ---------------------------------------------------------------- ConsoleView
    patch(
        "web/src/views/ConsoleView.vue",
        [
            (
                "import { useI18n } from 'vue-i18n'\n",
                "import { useI18n } from 'vue-i18n'\n"
                "import { terminalUrl } from '@/lib/terminalTheme'\n",
            ),
            (
                "const CONSOLE_DOCK_MIN = 360\n",
                "const CONSOLE_DOCK_MIN = 240\n",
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
                "  setRightDock(rightDockPanel.value === 'terminal' ? null : 'terminal')\n"
                "}\n"
                "\n"
                "function openTerminalTab() {\n"
                "  if (!showTerminal.value) return\n"
                "  if (!ttydStatus.value?.running) return\n"
                "  window.open(terminalUrl(), '_blank', 'noopener')\n"
                "}\n",
            ),
            (
                "              @open-stats=\"openStatsSheet\"\n"
                "              @open-terminal=\"openTerminal\"\n",
                "              @open-stats=\"openStatsSheet\"\n"
                "              @open-terminal=\"openTerminal\"\n"
                "              @open-terminal-tab=\"openTerminalTab\"\n",
            ),
            (
                "\n        @open-terminal=\"openTerminal\"\n",
                "\n        @open-terminal=\"openTerminal\"\n"
                "        @open-terminal-tab=\"openTerminalTab\"\n",
            ),
        ],
    )

    # ------------------------------------------------------------------ ActionBar
    patch(
        "web/src/components/ActionBar.vue",
        [
            (
                "  (e: 'openTerminal'): void\n"
                "  (e: 'toggleShortcuts'): void\n",
                "  (e: 'openTerminal'): void\n"
                "  (e: 'openTerminalTab'): void\n"
                "  (e: 'toggleShortcuts'): void\n",
            ),
            (
                "const overflowMenuOpen = ref(false)\n",
                "const overflowMenuOpen = ref(false)\n"
                "\n"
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
                "}\n",
            ),
            (
                "                  :aria-label=\"t('actionbar.webTerminal')\"\n"
                "                  :aria-pressed=\"!!props.terminalOpen\"\n"
                "                  @click=\"emit('openTerminal')\"\n",
                "                  :aria-label=\"t('actionbar.webTerminal')\"\n"
                "                  :title=\"t('actionbar.webTerminalHint')\"\n"
                "                  :aria-pressed=\"!!props.terminalOpen\"\n"
                "                  @click=\"handleTerminalClick\"\n"
                "                  @dblclick.prevent=\"handleTerminalDblClick\"\n",
            ),
            (
                "              <TooltipContent>\n"
                "                <p>{{ t('extensions.ttyd.title') }}</p>\n"
                "              </TooltipContent>\n",
                "              <TooltipContent>\n"
                "                <p>{{ t('actionbar.webTerminalHint') }}</p>\n"
                "              </TooltipContent>\n",
            ),
            (
                "onUnmounted(() => {\n",
                "onUnmounted(() => {\n"
                "  if (terminalClickTimer) window.clearTimeout(terminalClickTimer)\n",
            ),
        ],
    )

    # -------------------------------------------------------- ConsoleHeaderActions
    patch(
        "web/src/components/ConsoleHeaderActions.vue",
        [
            ("import { ref } from 'vue'\n", "import { ref, onUnmounted } from 'vue'\n"),
            (
                "  (e: 'openTerminal'): void\n"
                "}>()\n",
                "  (e: 'openTerminal'): void\n"
                "  (e: 'openTerminalTab'): void\n"
                "}>()\n",
            ),
            (
                "const menuOpen = ref(false)\n",
                "const menuOpen = ref(false)\n"
                "\n"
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
            ),
            (
                "<Button v-if=\"showTerminal\" variant=\"ghost\" size=\"sm\" class=\"gap-1.5 rounded-lg text-xs\" :aria-label=\"t('actionbar.webTerminal')\" :title=\"t('actionbar.webTerminal')\" :disabled=\"!terminalRunning\" :aria-pressed=\"!!terminalOpen\" @click=\"emit('openTerminal')\">\n",
                "<Button v-if=\"showTerminal\" variant=\"ghost\" size=\"sm\" class=\"gap-1.5 rounded-lg text-xs\" :aria-label=\"t('actionbar.webTerminal')\" :title=\"t('actionbar.webTerminalHint')\" :disabled=\"!terminalRunning\" :aria-pressed=\"!!terminalOpen\" @click=\"handleTerminalClick\" @dblclick.prevent=\"handleTerminalDblClick\">\n",
            ),
        ],
    )

    # -------------------------------------------------------------------- i18n
    patch(
        "web/src/i18n/zh-CN.ts",
        [("    webTerminal: '网页终端',\n", "    webTerminal: '网页终端',\n    webTerminalHint: '网页终端（双击在新标签页打开）',\n")],
    )
    patch(
        "web/src/i18n/en-US.ts",
        [("    webTerminal: 'Web Terminal',\n", "    webTerminal: 'Web Terminal',\n    webTerminalHint: 'Web Terminal (double-click to open in a new tab)',\n")],
    )

    print("停靠栏 v10 调整完成")


if __name__ == "__main__":
    main()
