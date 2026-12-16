#!/usr/bin/env python3
"""环出设置区的排版整理：采集参数行做成左对齐的块，环出开关加分隔线。"""
import os
import sys

ROOT = next((a for a in sys.argv[1:] if not a.startswith("--")), "/root/Repositories/opensource/One-KVM")


def patch(rel, pairs, marker):
    path = os.path.join(ROOT, rel)
    s = open(path, encoding="utf-8").read()
    if marker and marker in s:
        print(f"[SKIP] {rel}")
        return
    for old, new in pairs:
        n = s.count(old)
        if n != 1:
            sys.exit(f"[FAIL] {rel}: 匹配 {n} 次 -> {old[:90]!r}")
        s = s.replace(old, new, 1)
    open(path, "w", encoding="utf-8", newline="\n").write(s)
    print(f"[OK] {rel}")


patch("web/src/components/VideoInputFields.vue", [
    (
        '<dl class="grid grid-cols-3 gap-3 text-center"',
        '<dl class="grid grid-cols-3 gap-4 rounded-md border border-border/60 bg-muted/30 px-4 py-3 text-left"',
    ),
], marker="rounded-md border border-border/60 bg-muted/30 px-4 py-3 text-left")

patch("web/src/views/SettingsView.vue", [
    (
        '                <div class="flex items-center justify-between gap-4">\n                  <div class="space-y-0.5">\n                    <Label for="video-loop-out">',
        '                <div\n                  class="flex items-center justify-between gap-4 border-t border-border/60 pt-4"\n                >\n                  <div class="space-y-0.5">\n                    <Label for="video-loop-out">',
    ),
], marker="video-loop-out")

print("done")
