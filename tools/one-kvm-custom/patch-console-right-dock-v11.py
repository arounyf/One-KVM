#!/usr/bin/env python3
"""停靠栏 v11：给视频画布的左右平移加动画。

布局宽度仍然一次性到位（避免逐帧缩放），但打开/关闭右栏时测量画布
前后位置差，用 transform 把画布先放回旧位置，再过渡回新位置，
看起来就是平滑地滑过去。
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
    if "dockShiftTimer" in (ROOT / rel).read_text(encoding="utf-8"):
        print("[SKIP] ConsoleView.vue 已有平移动画")
        return

    patch(
        rel,
        [
            (
                "function setRightDock(panel: RightDockPanel | null) {\n"
                "  if (rightDockPanel.value === 'shortcuts' && panel !== 'shortcuts' && shortcutBusy.value) {\n"
                "    cancelShortcut()\n"
                "  }\n"
                "  rightDockPanel.value = panel\n"
                "}\n",
                "let dockShiftTimer: number | undefined\n"
                "function clearDockShift() {\n"
                "  if (dockShiftTimer) {\n"
                "    window.clearTimeout(dockShiftTimer)\n"
                "    dockShiftTimer = undefined\n"
                "  }\n"
                "  const workspace = videoWorkspaceRef.value\n"
                "  if (workspace) {\n"
                "    workspace.style.transition = ''\n"
                "    workspace.style.transform = ''\n"
                "  }\n"
                "}\n"
                "\n"
                "function setRightDock(panel: RightDockPanel | null) {\n"
                "  const video = videoContainerRef.value\n"
                "  const beforeLeft = video?.getBoundingClientRect().left ?? 0\n"
                "  clearDockShift()\n"
                "  if (rightDockPanel.value === 'shortcuts' && panel !== 'shortcuts' && shortcutBusy.value) {\n"
                "    cancelShortcut()\n"
                "  }\n"
                "  rightDockPanel.value = panel\n"
                "\n"
                "  const workspace = videoWorkspaceRef.value\n"
                "  if (!workspace || !video) return\n"
                "  nextTick(() => {\n"
                "    const afterLeft = video.getBoundingClientRect().left\n"
                "    const delta = beforeLeft - afterLeft\n"
                "    if (Math.abs(delta) < 0.5) return\n"
                "    workspace.style.transition = 'none'\n"
                "    workspace.style.transform = `translateX(${delta}px)`\n"
                "    void workspace.offsetWidth\n"
                "    workspace.style.transition = 'transform 260ms cubic-bezier(0.4, 0, 0.2, 1)'\n"
                "    workspace.style.transform = 'translateX(0)'\n"
                "    dockShiftTimer = window.setTimeout(clearDockShift, 320)\n"
                "  })\n"
                "}\n",
            ),
            (
                "watch(showConnectionStats, (canShow) => {\n"
                "  if (!canShow && rightDockPanel.value === 'stats') {\n"
                "    rightDockPanel.value = null\n"
                "  }\n"
                "})\n",
                "watch(showConnectionStats, (canShow) => {\n"
                "  if (!canShow && rightDockPanel.value === 'stats') {\n"
                "    setRightDock(null)\n"
                "  }\n"
                "})\n",
            ),
            (
                "watch(showTerminal, (visible) => {\n"
                "  if (!visible && rightDockPanel.value === 'terminal') rightDockPanel.value = null\n"
                "})\n",
                "watch(showTerminal, (visible) => {\n"
                "  if (!visible && rightDockPanel.value === 'terminal') setRightDock(null)\n"
                "})\n",
            ),
        ],
    )

    print("停靠栏 v11 调整完成")


if __name__ == "__main__":
    main()
