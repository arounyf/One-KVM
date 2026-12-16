#!/usr/bin/env python3
"""停靠栏 v5：消除打开面板时的底部闪烁。

1. 适配模式（fit）下视频工作区改为 overflow-hidden，避免宽度动画期间
   出现一帧水平滚动条（表现为底部闪一下）
2. 终端 iframe 预填主题背景，并给 .xterm 注入背景色，避免 ttyd 应用
   主题前先闪一下默认深色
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
    console = ROOT / "web/src/views/ConsoleView.vue"
    if "videoScaleMode === 'actual' ? 'overflow-auto'" in console.read_text(encoding="utf-8"):
        print("[SKIP] ConsoleView.vue 已调整")
    else:
        patch(
            "web/src/views/ConsoleView.vue",
            [
                (
                    '          class="video-workspace relative h-full w-full min-h-[120px] overflow-auto fullscreen:bg-black"\n'
                    '          :class="rightDockPanel ? \'console-video-gutter\' : \'\'"\n',
                    '          class="video-workspace relative h-full w-full min-h-[120px] fullscreen:bg-black"\n'
                    '          :class="[\n'
                    '            rightDockPanel ? \'console-video-gutter\' : \'\',\n'
                    '            videoScaleMode === \'actual\' ? \'overflow-auto\' : \'overflow-hidden\',\n'
                    '          ]"\n',
                ),
            ],
        )

    terminal = ROOT / "web/src/components/TerminalDialog.vue"
    if "terminalBackground" in terminal.read_text(encoding="utf-8"):
        print("[SKIP] TerminalDialog.vue 已调整")
    else:
        patch(
            "web/src/components/TerminalDialog.vue",
            [
                (
                    "const terminalSrc = computed(() => terminalUrl(termDark.value))\n",
                    "const terminalSrc = computed(() => terminalUrl(termDark.value))\n"
                    "const terminalBackground = computed(() => terminalTheme(termDark.value).background)\n",
                ),
                (
                    "      html,\n"
                    "      body {\n"
                    "        background: ${pageBackground} !important;\n",
                    "      html,\n"
                    "      body,\n"
                    "      .xterm,\n"
                    "      .xterm-viewport,\n"
                    "      .xterm-screen {\n"
                    "        background: ${pageBackground} !important;\n",
                ),
                (
                    '    <iframe\n'
                    '      v-if="props.open"\n'
                    '      :src="terminalSrc"\n'
                    '      class="block h-full w-full border-0"\n',
                    '    <iframe\n'
                    '      v-if="props.open"\n'
                    '      :src="terminalSrc"\n'
                    '      :style="{ backgroundColor: terminalBackground }"\n'
                    '      class="block h-full w-full border-0"\n',
                ),
                (
                    '        <iframe\n'
                    '          v-if="props.open"\n'
                    '          :src="terminalSrc"\n'
                    '          class="block w-full h-full border-0"\n',
                    '        <iframe\n'
                    '          v-if="props.open"\n'
                    '          :src="terminalSrc"\n'
                    '          :style="{ backgroundColor: terminalBackground }"\n'
                    '          class="block w-full h-full border-0"\n',
                ),
            ],
        )

    print("停靠栏 v5 调整完成")


if __name__ == "__main__":
    main()
