#!/usr/bin/env python3
"""右侧停靠栏 v4（在 v3 之后执行）：

按视频的等比缩放结果动态计算右栏宽度：
    dock = 行宽 - 视频理想宽度 - 左留白 - 右留白 - 列间距
视频保持原有高度（不缩放），把剩下的宽度全部让给右栏，
左右两侧的空隙都控制在 24px。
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
    if "CONSOLE_DOCK_GAP" in (ROOT / rel).read_text(encoding="utf-8"):
        print("[SKIP] ConsoleView.vue 已经是动态宽度")
        return

    patch(
        rel,
        [
            (
                "import { useI18n } from 'vue-i18n'\n",
                "import { useI18n } from 'vue-i18n'\n"
                "import { useElementSize } from '@vueuse/core'\n",
            ),
            (
                "const rightDockWidth = computed(() =>\n"
                "  rightDockPanel.value ? 'min(92vw, 26rem)' : '0px',\n"
                ")\n",
                "const consoleRowRef = ref<HTMLDivElement | null>(null)\n"
                "const { width: consoleRowWidth, height: consoleRowHeight } = useElementSize(consoleRowRef)\n"
                "\n"
                "const CONSOLE_VIDEO_GUTTER = 24\n"
                "const CONSOLE_VIDEO_RIGHT_GAP = 24\n"
                "const CONSOLE_DOCK_MIN = 360\n"
                "const CONSOLE_DOCK_MAX = 720\n"
                "\n"
                "// 视频先按行高做等比缩放，剩下的宽度全给右栏。\n"
                "// 这样打开面板时视频大小不变，左右留白都能保持在 24px。\n"
                "const rightDockWidth = computed(() => {\n"
                "  if (!rightDockPanel.value) return '0px'\n"
                "  const size = videoSourceSize.value\n"
                "  const rowWidth = consoleRowWidth.value\n"
                "  const rowHeight = consoleRowHeight.value\n"
                "  if (!size || rowWidth <= 0 || rowHeight <= 0) return '416px'\n"
                "\n"
                "  const quarterTurn = videoRotation.value === 90 || videoRotation.value === 270\n"
                "  const sourceWidth = quarterTurn ? size.height : size.width\n"
                "  const sourceHeight = quarterTurn ? size.width : size.height\n"
                "  const idealVideoWidth = rowHeight * (sourceWidth / sourceHeight)\n"
                "  const available = rowWidth - idealVideoWidth\n"
                "    - CONSOLE_VIDEO_GUTTER - CONSOLE_VIDEO_RIGHT_GAP\n"
                "  const width = Math.min(CONSOLE_DOCK_MAX, Math.max(CONSOLE_DOCK_MIN, available))\n"
                "  return `${Math.round(width)}px`\n"
                "})\n",
            ),
            (
                '      <div class="relative flex h-full w-full min-w-0 items-stretch gap-3">\n',
                '      <div ref="consoleRowRef" class="relative flex h-full w-full min-w-0 items-stretch gap-3">\n',
            ),
        ],
    )

    print("停靠栏 v4 调整完成")


if __name__ == "__main__":
    main()
