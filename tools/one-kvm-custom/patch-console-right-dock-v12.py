#!/usr/bin/env python3
"""停靠栏 v12：修复关闭时的动画。

关闭时右栏还在 flex 布局里，画布要等它卸载后才展开，导致“回去”没有动画。
- 关闭期间右栏改为绝对定位，立即让出布局宽度
- 保留最后一帧宽度，面板内容正常滑出
- Transition 固定 260ms，画布同时滑回原位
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
    if "closingDockWidth" in (ROOT / rel).read_text(encoding="utf-8"):
        print("[SKIP] ConsoleView.vue 已修复关闭动画")
        return

    patch(
        rel,
        [
            (
                "const rightDockWidth = computed(() => {\n"
                "  if (!rightDockPanel.value) return '0px'\n",
                "const closingDockWidth = ref('0px')\n"
                "const rightDockWidth = computed(() => {\n"
                "  if (!rightDockPanel.value) return closingDockWidth.value\n",
            ),
            (
                "  clearDockShift()\n"
                "  if (rightDockPanel.value === 'shortcuts' && panel !== 'shortcuts' && shortcutBusy.value) {\n"
                "    cancelShortcut()\n"
                "  }\n"
                "  rightDockPanel.value = panel\n",
                "  clearDockShift()\n"
                "  if (rightDockPanel.value === 'shortcuts' && panel !== 'shortcuts' && shortcutBusy.value) {\n"
                "    cancelShortcut()\n"
                "  }\n"
                "  if (!panel && rightDockPanel.value) {\n"
                "    closingDockWidth.value = rightDockWidth.value\n"
                "  }\n"
                "  rightDockPanel.value = panel\n",
            ),
            (
                '<Transition name="right-dock">\n',
                '<Transition name="right-dock" :duration="260">\n',
            ),
            (
                ".right-dock-enter-active .console-right-dock,\n",
                ".console-right-dock-host.right-dock-leave-active {\n"
                "  position: absolute;\n"
                "  top: 0;\n"
                "  right: 0;\n"
                "  bottom: 0;\n"
                "  z-index: 30;\n"
                "}\n"
                ".right-dock-enter-active .console-right-dock,\n",
            ),
        ],
    )

    print("停靠栏 v12 调整完成")


if __name__ == "__main__":
    main()
