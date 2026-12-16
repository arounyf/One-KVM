#!/usr/bin/env python3
"""右侧停靠栏 v2 调整（在 right-dock + tune 之后执行）：

- 三个子面板统一宽度（32rem），切换面板时视频不再二次缩放
- 去掉三个面板的 header 标题栏，内容直接铺满
- 停靠栏改为绝对定位，彻底不影响视频区域高度
- 网页终端：双击空白处在新标签页打开；终端配色跟随明/暗主题
- 手机端保留一个浮动关闭按钮（否则抽屉会盖住工具栏按钮）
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


def write(rel, content):
    p = ROOT / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8", newline="\n")
    print(f"[OK] {rel}")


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

const LIGHT_THEME: TerminalTheme = {
  background: '#ffffff',
  foreground: '#24292f',
  cursor: '#24292f',
  cursorAccent: '#ffffff',
  selectionBackground: 'rgba(84, 174, 255, 0.35)',
  black: '#24292f',
  red: '#cf222e',
  green: '#116329',
  yellow: '#953800',
  blue: '#0969da',
  magenta: '#8250df',
  cyan: '#1b7c83',
  white: '#6e7781',
  brightBlack: '#57606a',
  brightRed: '#a40e26',
  brightGreen: '#1a7f37',
  brightYellow: '#633c01',
  brightBlue: '#218bff',
  brightMagenta: '#a475f9',
  brightCyan: '#3192aa',
  brightWhite: '#8c959f',
}

const DARK_THEME: TerminalTheme = {
  background: '#0f172a',
  foreground: '#e2e8f0',
  cursor: '#e2e8f0',
  cursorAccent: '#0f172a',
  selectionBackground: 'rgba(96, 165, 250, 0.35)',
  black: '#1e293b',
  red: '#f87171',
  green: '#4ade80',
  yellow: '#fbbf24',
  blue: '#60a5fa',
  magenta: '#c084fc',
  cyan: '#22d3ee',
  white: '#cbd5e1',
  brightBlack: '#64748b',
  brightRed: '#fca5a5',
  brightGreen: '#86efac',
  brightYellow: '#fde047',
  brightBlue: '#93c5fd',
  brightMagenta: '#d8b4fe',
  brightCyan: '#67e8f9',
  brightWhite: '#f8fafc',
}

export function terminalTheme(dark: boolean): TerminalTheme {
  return dark ? DARK_THEME : LIGHT_THEME
}

/** ttyd 支持通过 URL query 覆盖 xterm.js 的 client option。 */
export function terminalUrl(dark: boolean): string {
  return `/api/terminal/?theme=${encodeURIComponent(JSON.stringify(terminalTheme(dark)))}`
}
'''


def main():
    # ---------------------------------------------------------------- theme lib
    write("web/src/lib/terminalTheme.ts", TERMINAL_THEME)

    # ---------------------------------------------------------------- ConsoleView
    console = ROOT / "web/src/views/ConsoleView.vue"
    if "console-right-dock__close" in console.read_text(encoding="utf-8"):
        print("[SKIP] ConsoleView.vue 已调整")
    else:
        patch(
            "web/src/views/ConsoleView.vue",
            [
                (
                    "  KeyRound,\n"
                    "  Loader2,\n"
                    "  Settings,\n"
                    "} from 'lucide-vue-next'\n",
                    "  KeyRound,\n"
                    "  Loader2,\n"
                    "  Settings,\n"
                    "  X,\n"
                    "} from 'lucide-vue-next'\n",
                ),
                (
                    "const rightDockWidth = computed(() => {\n"
                    "  switch (rightDockPanel.value) {\n"
                    "    case 'terminal': return 'min(92vw, 34rem)'\n"
                    "    case 'stats': return 'min(92vw, 30rem)'\n"
                    "    case 'shortcuts': return 'min(92vw, 22rem)'\n"
                    "    default: return '0px'\n"
                    "  }\n"
                    "})\n",
                    "const rightDockWidth = computed(() =>\n"
                    "  rightDockPanel.value ? 'min(92vw, 32rem)' : '0px',\n"
                    ")\n",
                ),
                (
                    "            <aside\n"
                    "              class=\"console-right-dock\"\n"
                    "              :style=\"{ width: rightDockWidth, minWidth: rightDockWidth }\"\n"
                    "            >\n",
                    "            <aside\n"
                    "              class=\"console-right-dock\"\n"
                    "              :style=\"{ width: rightDockWidth, minWidth: rightDockWidth }\"\n"
                    "            >\n"
                    "              <Button\n"
                    "                class=\"console-right-dock__close md:hidden\"\n"
                    "                variant=\"secondary\"\n"
                    "                size=\"icon-sm\"\n"
                    "                :aria-label=\"t('common.close')\"\n"
                    "                @click=\"closeRightDock\"\n"
                    "              >\n"
                    "                <X class=\"size-4\" />\n"
                    "              </Button>\n",
                ),
                (
                    ".console-right-dock {\n"
                    "  display: flex;\n"
                    "  flex-direction: column;\n"
                    "  height: 100%;\n"
                    "  min-height: 0;\n"
                    "  border-left: 1px solid var(--border);\n"
                    "  background: var(--background);\n"
                    "}\n",
                    ".console-right-dock {\n"
                    "  position: absolute;\n"
                    "  top: 0;\n"
                    "  bottom: 0;\n"
                    "  left: 0;\n"
                    "  display: flex;\n"
                    "  flex-direction: column;\n"
                    "  min-height: 0;\n"
                    "  border-left: 1px solid var(--border);\n"
                    "  background: var(--background);\n"
                    "}\n"
                    ".console-right-dock__close {\n"
                    "  position: absolute;\n"
                    "  top: 0.5rem;\n"
                    "  right: 0.5rem;\n"
                    "  z-index: 10;\n"
                    "  box-shadow: 0 1px 4px rgba(15, 23, 42, 0.25);\n"
                    "}\n",
                ),
            ],
        )

    # ---------------------------------------------------------------- TerminalDialog
    terminal = ROOT / "web/src/components/TerminalDialog.vue"
    if "terminalUrl" in terminal.read_text(encoding="utf-8"):
        print("[SKIP] TerminalDialog.vue 已调整")
    else:
        patch(
            "web/src/components/TerminalDialog.vue",
            [
                (
                    "import { ExternalLink, Terminal, X } from 'lucide-vue-next'\n"
                    "import { Button } from '@/components/ui/button'\n",
                    "import { ExternalLink, Terminal, X } from 'lucide-vue-next'\n"
                    "import { Button } from '@/components/ui/button'\n"
                    "import { useTheme } from '@/composables/useTheme'\n"
                    "import { terminalTheme, terminalUrl } from '@/lib/terminalTheme'\n",
                ),
                (
                    "// ttyd 支持用 URL query 覆盖 xterm.js 的 client option。\n"
                    "// 这里传一整套浅色主题，避免只改背景导致 ANSI 白色字看不见。\n"
                    "const terminalTheme = {\n"
                    "  background: '#ffffff',\n"
                    "  foreground: '#24292f',\n"
                    "  cursor: '#24292f',\n"
                    "  cursorAccent: '#ffffff',\n"
                    "  selectionBackground: 'rgba(84, 174, 255, 0.35)',\n"
                    "  black: '#24292f',\n"
                    "  red: '#cf222e',\n"
                    "  green: '#116329',\n"
                    "  yellow: '#953800',\n"
                    "  blue: '#0969da',\n"
                    "  magenta: '#8250df',\n"
                    "  cyan: '#1b7c83',\n"
                    "  white: '#6e7781',\n"
                    "  brightBlack: '#57606a',\n"
                    "  brightRed: '#a40e26',\n"
                    "  brightGreen: '#1a7f37',\n"
                    "  brightYellow: '#633c01',\n"
                    "  brightBlue: '#218bff',\n"
                    "  brightMagenta: '#a475f9',\n"
                    "  brightCyan: '#3192aa',\n"
                    "  brightWhite: '#8c959f',\n"
                    "}\n"
                    "const terminalSrc = computed(\n"
                    "  () => `/api/terminal/?theme=${encodeURIComponent(JSON.stringify(terminalTheme))}`,\n"
                    ")\n",
                    "const { isDark } = useTheme()\n"
                    "// 深浅色主题跟随应用设置；切换主题时 iframe 会重新加载\n"
                    "const terminalSrc = computed(() => terminalUrl(isDark.value))\n",
                ),
                (
                    "    const doc = frame?.contentDocument\n"
                    "    if (!doc) return\n",
                    "    const doc = frame?.contentDocument\n"
                    "    if (!doc) return\n"
                    "    const pageBackground = terminalTheme(isDark.value).background\n",
                ),
                (
                    "      html,\n"
                    "      body {\n"
                    "        background: #ffffff !important;\n",
                    "      html,\n"
                    "      body {\n"
                    "        background: ${pageBackground} !important;\n",
                ),
                (
                    "      .xterm-viewport::-webkit-scrollbar {\n"
                    "        width: 0 !important;\n"
                    "        height: 0 !important;\n"
                    "        display: none !important;\n"
                    "      }\n"
                    "    `\n",
                    "      .xterm-viewport::-webkit-scrollbar {\n"
                    "        width: 0 !important;\n"
                    "        height: 0 !important;\n"
                    "        display: none !important;\n"
                    "      }\n"
                    "    `\n"
                    "\n"
                    "    // 双击终端空白处（没有选中文字）在新标签页打开\n"
                    "    const hookedDoc = doc as Document & { __oneKvmTerminalNewTab?: boolean }\n"
                    "    if (!hookedDoc.__oneKvmTerminalNewTab) {\n"
                    "      hookedDoc.__oneKvmTerminalNewTab = true\n"
                    "      doc.addEventListener('dblclick', () => {\n"
                    "        const selection = doc.getSelection?.()?.toString() ?? ''\n"
                    "        if (selection) return\n"
                    "        openTerminalInNewTab()\n"
                    "      })\n"
                    "    }\n",
                ),
                (
                    '<template>\n'
                    '  <div\n'
                    '    v-if="props.docked"\n'
                    '    class="flex h-full min-h-0 w-full flex-col overflow-hidden bg-background"\n'
                    '  >\n'
                    '    <div class="flex h-11 shrink-0 items-center justify-between gap-2 border-b px-3">\n'
                    '      <div class="flex min-w-0 items-center gap-2">\n'
                    '        <Terminal class="size-4 shrink-0" />\n'
                    '        <span class="truncate text-sm font-semibold">{{ t(\'extensions.ttyd.title\') }}</span>\n'
                    '      </div>\n'
                    '      <div class="flex shrink-0 items-center gap-1">\n'
                    '        <Button\n'
                    '          variant="ghost"\n'
                    '          size="icon-sm"\n'
                    '          @click="openTerminalInNewTab"\n'
                    '          :aria-label="t(\'extensions.ttyd.openInNewTab\')"\n'
                    '          :title="t(\'extensions.ttyd.openInNewTab\')"\n'
                    '        >\n'
                    '          <ExternalLink class="size-3.5" />\n'
                    '        </Button>\n'
                    '        <Button\n'
                    '          variant="ghost"\n'
                    '          size="icon-sm"\n'
                    '          :aria-label="t(\'common.close\')"\n'
                    '          :title="t(\'common.close\')"\n'
                    '          @click="emit(\'update:open\', false)"\n'
                    '        >\n'
                    '          <X class="size-3.5" />\n'
                    '        </Button>\n'
                    '      </div>\n'
                    '    </div>\n'
                    '    <div class="min-h-0 flex-1">\n'
                    '      <iframe\n'
                    '        v-if="props.open"\n'
                    '        :src="terminalSrc"\n'
                    '        class="block h-full w-full border-0"\n'
                    '        allow="clipboard-read; clipboard-write"\n'
                    '        scrolling="no"\n'
                    '        @load="hideFrameScrollbars"\n'
                    '      />\n'
                    '    </div>\n'
                    '  </div>\n',
                    '<template>\n'
                    '  <div\n'
                    '    v-if="props.docked"\n'
                    '    class="h-full min-h-0 w-full overflow-hidden bg-background"\n'
                    '  >\n'
                    '    <iframe\n'
                    '      v-if="props.open"\n'
                    '      :src="terminalSrc"\n'
                    '      class="block h-full w-full border-0"\n'
                    '      allow="clipboard-read; clipboard-write"\n'
                    '      scrolling="no"\n'
                    '      @load="hideFrameScrollbars"\n'
                    '    />\n'
                    '  </div>\n',
                ),
            ],
        )

    # ---------------------------------------------------------------- StatsSheet
    stats = ROOT / "web/src/components/StatsSheet.vue"
    if "shrink-0 items-center justify-between gap-2 border-b" in stats.read_text(encoding="utf-8"):
        patch(
            "web/src/components/StatsSheet.vue",
            [
                (
                    "import { Button } from '@/components/ui/button'\n"
                    "import { X } from 'lucide-vue-next'\n"
                    "import { Badge } from '@/components/ui/badge'\n",
                    "",
                ),
                (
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
                    '\n',
                    "",
                ),
            ],
        )
    else:
        print("[SKIP] StatsSheet.vue 已去掉标题栏")

    # ---------------------------------------------------- KeyboardShortcutsPanel
    shortcuts = ROOT / "web/src/components/KeyboardShortcutsPanel.vue"
    if "h-11 shrink-0" in shortcuts.read_text(encoding="utf-8"):
        patch(
            "web/src/components/KeyboardShortcutsPanel.vue",
            [
                (
                    "import { CircleHelp, X } from 'lucide-vue-next'\n"
                    "import { Button } from '@/components/ui/button'\n",
                    "import { CircleHelp } from 'lucide-vue-next'\n",
                ),
                (
                    '    <div class="flex h-11 shrink-0 items-center justify-between border-b px-4">\n'
                    '      <h3 class="text-sm font-semibold">{{ t(\'actionbar.shortcuts\') }}</h3>\n'
                    '      <Button\n'
                    '        variant="ghost"\n'
                    '        size="icon-sm"\n'
                    '        :aria-label="t(\'common.close\')"\n'
                    '        :title="t(\'common.close\')"\n'
                    '        @click="emit(\'close\')"\n'
                    '      >\n'
                    '        <X class="size-4" />\n'
                    '      </Button>\n'
                    '    </div>\n',
                    "",
                ),
                (
                    ':class="index === 0 ? \'grid-cols-2\' : \'mt-2 grid-cols-3\'"',
                    ':class="index === 0 ? \'grid-cols-3\' : \'mt-2 grid-cols-4\'"',
                ),
            ],
        )
    else:
        print("[SKIP] KeyboardShortcutsPanel.vue 已去掉标题栏")

    print("停靠栏 v2 调整完成")


if __name__ == "__main__":
    main()
