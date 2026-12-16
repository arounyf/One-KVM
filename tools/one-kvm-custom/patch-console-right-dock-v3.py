#!/usr/bin/env python3
"""右侧停靠栏 v3（在 v2 之后执行）：

- 停靠栏宽度降到 26rem，常见 16:9 窗口下不再触发视频缩放
- 恢复画布垂直居中（横向仍靠左），避免"被挤上去"的观感
- 终端主题改为打开时快照：面板开着切主题不重载 iframe，下次打开再更新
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
    if "min(92vw, 26rem)" in console.read_text(encoding="utf-8"):
        print("[SKIP] ConsoleView.vue 已调整")
    else:
        patch(
            "web/src/views/ConsoleView.vue",
            [
                (
                    "const rightDockWidth = computed(() =>\n"
                    "  rightDockPanel.value ? 'min(92vw, 32rem)' : '0px',\n"
                    ")\n",
                    "const rightDockWidth = computed(() =>\n"
                    "  rightDockPanel.value ? 'min(92vw, 26rem)' : '0px',\n"
                    ")\n",
                ),
                (
                    '            class="relative grid"\n'
                    '            :class="[videoStageClass, rightDockPanel ? \'items-start justify-items-start\' : \'items-center justify-items-center\']"\n',
                    '            class="relative grid items-center"\n'
                    '            :class="[videoStageClass, rightDockPanel ? \'justify-items-start\' : \'justify-items-center\']"\n',
                ),
            ],
        )

    terminal = ROOT / "web/src/components/TerminalDialog.vue"
    if "termDark" in terminal.read_text(encoding="utf-8"):
        print("[SKIP] TerminalDialog.vue 已调整")
    else:
        patch(
            "web/src/components/TerminalDialog.vue",
            [
                (
                    "import { computed } from 'vue'\n",
                    "import { computed, ref, watch } from 'vue'\n",
                ),
                (
                    "const { isDark } = useTheme()\n"
                    "// 深浅色主题跟随应用设置；切换主题时 iframe 会重新加载\n"
                    "const terminalSrc = computed(() => terminalUrl(isDark.value))\n",
                    "const { isDark } = useTheme()\n"
                    "// 打开面板时快照一次主题：面板开着时切主题不重载终端，下次打开再更新\n"
                    "const termDark = ref(isDark.value)\n"
                    "watch(() => props.open, (open) => {\n"
                    "  if (open) termDark.value = isDark.value\n"
                    "})\n"
                    "const terminalSrc = computed(() => terminalUrl(termDark.value))\n",
                ),
                (
                    "    const pageBackground = terminalTheme(isDark.value).background\n",
                    "    const pageBackground = terminalTheme(termDark.value).background\n",
                ),
            ],
        )

    print("停靠栏 v3 调整完成")


if __name__ == "__main__":
    main()
