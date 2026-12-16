#!/usr/bin/env python3
"""画面居中 + 右侧面板统一限制宽度。"""
import sys
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else "/root/Repositories/opensource/One-KVM")
p = ROOT / "web/src/views/ConsoleView.vue"
s = p.read_text(encoding="utf-8")

pairs = [
    (
        '            class="relative grid items-center"\n'
        "            :class=\"[videoStageClass, rightDockPanel ? 'justify-items-start' : 'justify-items-center']\"\n",
        '            class="relative grid items-center justify-items-center"\n'
        '            :class="videoStageClass"\n',
    ),
    (
        '          :class="[\n'
        "            rightDockPanel ? 'console-video-gutter' : '',\n"
        "            videoScaleMode === 'actual' ? 'overflow-auto' : 'overflow-hidden',\n"
        '          ]"\n',
        '          :class="videoScaleMode === \'actual\' ? \'overflow-auto\' : \'overflow-hidden\'"\n',
    ),
    ("const STATS_DOCK_MAX = 352\n", "const PANEL_DOCK_MAX = 352\n"),
    (
        "  const capped = rightDockPanel.value === 'stats' ? Math.min(width, STATS_DOCK_MAX) : width\n"
        "  return `${Math.round(capped)}px`\n",
        "  const capped = Math.min(width, PANEL_DOCK_MAX)\n"
        "  return `${Math.round(capped)}px`\n",
    ),
]

for old, new in pairs:
    count = s.count(old)
    if count != 1:
        sys.exit(f"[FAIL] matched {count} for {old[:70]!r}")
    s = s.replace(old, new, 1)

p.write_text(s, encoding="utf-8", newline="\n")
print("画面居中 + 面板宽度限制完成")
