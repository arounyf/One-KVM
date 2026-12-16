#!/usr/bin/env python3
"""右侧停靠栏细节调整（在 patch-console-right-dock.py 之后执行）：

1. 视频画布左侧留白，和工具栏「视频配置」图标起点对齐（sm+ 24px，手机 16px）
2. 右侧栏打开时画布靠上对齐，避免尺寸变小后视觉上「往下掉」
3. ttyd 网页终端改用白底主题（通过 ttyd 的 URL client option 传 theme，不需要重编后端）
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
    # ---------------------------------------------------------------- ConsoleView
    console = ROOT / "web/src/views/ConsoleView.vue"
    if "console-video-gutter" in console.read_text(encoding="utf-8"):
        print("[SKIP] ConsoleView.vue 已调整")
    else:
        patch(
            "web/src/views/ConsoleView.vue",
            [
                (
                    '        <div\n'
                    '          ref="videoWorkspaceRef"\n'
                    '          class="video-workspace relative h-full w-full min-h-[120px] overflow-auto fullscreen:bg-black"\n'
                    '        >\n',
                    '        <div\n'
                    '          ref="videoWorkspaceRef"\n'
                    '          class="video-workspace relative h-full w-full min-h-[120px] overflow-auto fullscreen:bg-black"\n'
                    '          :class="rightDockPanel ? \'console-video-gutter\' : \'\'"\n'
                    '        >\n',
                ),
                (
                    '            class="relative grid items-center"\n'
                    '            :class="[videoStageClass, rightDockPanel ? \'justify-items-start\' : \'justify-items-center\']"\n',
                    '            class="relative grid"\n'
                    '            :class="[videoStageClass, rightDockPanel ? \'items-start justify-items-start\' : \'items-center justify-items-center\']"\n',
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
                    '/* 右侧栏打开时，画布左边和工具栏图标起点对齐 */\n'
                    '.console-video-gutter {\n'
                    '  padding-left: 1rem;\n'
                    '}\n'
                    '@media (min-width: 640px) {\n'
                    '  .console-video-gutter {\n'
                    '    padding-left: 1.5rem;\n'
                    '  }\n'
                    '}\n',
                ),
            ],
        )

    # ---------------------------------------------------------------- TerminalDialog
    terminal = ROOT / "web/src/components/TerminalDialog.vue"
    if "terminalSrc" in terminal.read_text(encoding="utf-8"):
        print("[SKIP] TerminalDialog.vue 已调整")
    else:
        patch(
            "web/src/components/TerminalDialog.vue",
            [
                (
                    "import { useI18n } from 'vue-i18n'\n",
                    "import { computed } from 'vue'\n"
                    "import { useI18n } from 'vue-i18n'\n",
                ),
                (
                    "const { t } = useI18n()\n"
                    "\n"
                    "function openTerminalInNewTab() {\n"
                    "  window.open('/api/terminal/', '_blank')\n"
                    "}\n",
                    "const { t } = useI18n()\n"
                    "\n"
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
                    ")\n"
                    "\n"
                    "function openTerminalInNewTab() {\n"
                    "  window.open(terminalSrc.value, '_blank')\n"
                    "}\n",
                ),
                (
                    "      html,\n"
                    "      body,\n"
                    "      .xterm-viewport {\n"
                    "        -ms-overflow-style: none !important;\n"
                    "        scrollbar-width: none !important;\n"
                    "      }\n",
                    "      html,\n"
                    "      body {\n"
                    "        background: #ffffff !important;\n"
                    "        -ms-overflow-style: none !important;\n"
                    "        scrollbar-width: none !important;\n"
                    "      }\n"
                    "      .xterm-viewport {\n"
                    "        -ms-overflow-style: none !important;\n"
                    "        scrollbar-width: none !important;\n"
                    "      }\n",
                ),
                (
                    '        src="/api/terminal/"\n'
                    '        class="block h-full w-full border-0"\n',
                    '        :src="terminalSrc"\n'
                    '        class="block h-full w-full border-0"\n',
                ),
                (
                    '          src="/api/terminal/"\n'
                    '          class="block w-full h-full border-0"\n',
                    '          :src="terminalSrc"\n'
                    '          class="block w-full h-full border-0"\n',
                ),
            ],
        )

    print("停靠栏细节调整完成")


if __name__ == "__main__":
    main()
