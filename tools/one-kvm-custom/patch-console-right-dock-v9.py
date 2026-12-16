#!/usr/bin/env python3
"""停靠栏 v9：去掉右栏的宽度动画，彻底消除打开时的画布缩放。

问题：右栏宽度从 0 动画到目标值，视频工作区每帧都在变窄，
      视频会跟着每一帧重新等比缩放（先缩后放），看起来就是画布被缩放。
处理：宽度一次性到位，只让面板内容用 transform 滑入/滑出。
      只要最终宽度足够，画布大小完全不变，只是布局平移。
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
    if "right-dock-enter-active .console-right-dock" in (ROOT / rel).read_text(encoding="utf-8"):
        print("[SKIP] ConsoleView.vue 已去掉宽度动画")
        return

    patch(
        rel,
        [
            (
                "  overflow: hidden;\n"
                "  transition: width 240ms cubic-bezier(0.4, 0, 0.2, 1);\n"
                "}\n",
                "  overflow: hidden;\n"
                "}\n",
            ),
            (
                ".right-dock-enter-active,\n"
                ".right-dock-leave-active {\n"
                "  transition: width 240ms cubic-bezier(0.4, 0, 0.2, 1), opacity 180ms ease;\n"
                "}\n"
                ".right-dock-enter-from,\n"
                ".right-dock-leave-to {\n"
                "  width: 0 !important;\n"
                "  opacity: 0;\n"
                "}\n",
                "/* 宽度一次性到位，避免视频每帧重新等比缩放；\n"
                "   只给面板内容做滑入/滑出。 */\n"
                ".right-dock-enter-active .console-right-dock,\n"
                ".right-dock-leave-active .console-right-dock {\n"
                "  transition: transform 240ms cubic-bezier(0.4, 0, 0.2, 1), opacity 180ms ease;\n"
                "}\n"
                ".right-dock-enter-from .console-right-dock,\n"
                ".right-dock-leave-to .console-right-dock {\n"
                "  transform: translateX(100%);\n"
                "  opacity: 0;\n"
                "}\n",
            ),
        ],
    )

    print("停靠栏 v9 调整完成")


if __name__ == "__main__":
    main()
