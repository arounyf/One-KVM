#!/usr/bin/env python3
"""停靠栏 v8：撤销 76px 预留，视频恢复满高。

用户明确要求：不为了“开终端不缩视频”而永久缩小画布。
- 移除 CONSOLE_OVERLAY_RESERVE / videoFitHeight
- 右栏宽度重新按行高计算
- 去掉视频工作区的 max-height 和 fullscreen 的 max-height 覆盖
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
    if "CONSOLE_OVERLAY_RESERVE" not in (ROOT / rel).read_text(encoding="utf-8"):
        print("[SKIP] ConsoleView.vue 已恢复满高")
        return

    patch(
        rel,
        [
            (
                "// 浮动栏/侧边栏的操作栏、信息栏是浮层，不占视频高度；\n"
                "// 预留给它们，让视频在三种布局下大小基本一致，开右栏时不再缩放。\n"
                "const CONSOLE_OVERLAY_RESERVE = 76\n",
                "",
            ),
            (
                "const videoFitHeight = computed(() => {\n"
                "  if (consoleRowHeight.value <= 0) return 0\n"
                "  if (consoleLayout.value === 'current') return consoleRowHeight.value\n"
                "  return Math.max(240, consoleRowHeight.value - CONSOLE_OVERLAY_RESERVE)\n"
                "})\n"
                "\n"
                "// 视频先按可用高度做等比缩放，剩下的宽度全给右栏。\n"
                "// 这样打开面板时视频大小不变，左右留白都能保持在 24px。\n"
                "const rightDockWidth = computed(() => {\n"
                "  if (!rightDockPanel.value) return '0px'\n"
                "  if (manualDockWidth.value) return `${manualDockWidth.value}px`\n"
                "  const size = videoSourceSize.value\n"
                "  const rowWidth = consoleRowWidth.value\n"
                "  const fitHeight = videoFitHeight.value\n"
                "  if (!size || rowWidth <= 0 || fitHeight <= 0) return '416px'\n"
                "\n"
                "  const quarterTurn = videoRotation.value === 90 || videoRotation.value === 270\n"
                "  const sourceWidth = quarterTurn ? size.height : size.width\n"
                "  const sourceHeight = quarterTurn ? size.width : size.height\n"
                "  const idealVideoWidth = fitHeight * (sourceWidth / sourceHeight)\n",
                "// 视频先按行高做等比缩放，剩下的宽度全给右栏。\n"
                "// 打开右栏时视频保持满高，宽度不够时按比例缩小。\n"
                "const rightDockWidth = computed(() => {\n"
                "  if (!rightDockPanel.value) return '0px'\n"
                "  if (manualDockWidth.value) return `${manualDockWidth.value}px`\n"
                "  const size = videoSourceSize.value\n"
                "  const rowWidth = consoleRowWidth.value\n"
                "  const rowHeight = consoleRowHeight.value\n"
                "  if (!size || rowWidth <= 0 || rowHeight <= 0) return '416px'\n"
                "\n"
                "  const quarterTurn = videoRotation.value === 90 || videoRotation.value === 270\n"
                "  const sourceWidth = quarterTurn ? size.height : size.width\n"
                "  const sourceHeight = quarterTurn ? size.width : size.height\n"
                "  const idealVideoWidth = rowHeight * (sourceWidth / sourceHeight)\n",
            ),
            (
                '          :style="videoFitHeight > 0 ? { maxHeight: `${videoFitHeight}px` } : undefined"\n',
                "",
            ),
            (
                ".video-workspace:fullscreen {\n"
                "  width: 100vw;\n"
                "  height: 100vh;\n"
                "  max-height: none !important;\n"
                "}\n",
                ".video-workspace:fullscreen {\n"
                "  width: 100vw;\n"
                "  height: 100vh;\n"
                "}\n",
            ),
        ],
    )

    print("停靠栏 v8 调整完成")


if __name__ == "__main__":
    main()
